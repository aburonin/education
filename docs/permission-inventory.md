# Education permission inventory and leak proof (step 1.3a)

Base: `upstream/version-16-hotfix` @ 4d1655d. Nothing in the source was changed. Evidence (v2, redacted, replaces v1): `~/edu-logs/1.3a-leaks.md` (every attempt), `1.3a-probe-v2.py` (re-runnable, commands in its docstring), `1.3a-results-{fresh,patched}-v2.json`, `1.3a-writes-{fresh,patched}-v2.json`, `1.3a-live-checks-v2.txt`, `1.3a-docperm-dump-v2.log`, `1.3a-fix-setup-v2.log` (full bench setup). Bench: image `new-corp-erpnext-ci:v16.54.0-r3`, site `edu-school.test`, `payments` app on the test site only. All data synthetic; personal fields redacted in logs.

## Summary

- Root cause: Student and Guardian roles get **read on whole doctypes** (DocPerm, no row filter), and only `Student` has `permission_query_conditions` / `has_permission` hooks. Any portal user reads every other family's Sales Invoice (Student in a fresh install, Guardian after the patch), Guardian, Program Enrollment, Student Attendance, Assessment Result, Student Leave Application, through desk REST, `frappe.client.get/get_list/get_value`, `getdoc`, `reportview.get`, `search_link`, and the print view (`/printview`).
- **The test users are desk users, not Website Users (M2).** The Student and Guardian roles are created with `desk_access: 1` (`install.py:85-94`; patch `create_guardian_role` also uses 1). Users whose only roles are these get `user_type = System User` and can open `/app` and `/app/sales-invoice` (HTTP 200 for SA and GA, `1.3a-live-checks-v2.txt`). What this means for the fix design: the REST path **and** the desk path are both reachable by every portal user, so every isolation fix must be enforced server-side in `permission_query_conditions` / `has_permission` (which cover REST, `getdoc`, `reportview`, `search_link` and print view alike), and every red test must call REST/`frappe.client` and a desk surface, not only the portal frontend. Hiding the desk (`desk_access: 0`) is a separate hardening step (§6 step 1.3f), not an isolation control. The patch `student_role_desk_access` sets Student to 0 only on upgraded sites and Guardian is never changed, so fresh and upgraded sites differ; the two probe states do not cover that difference (the patched state applies only `guardian_invoice_permission`).
- **Write paths (M1, M3):** a leave application for another family's student can be created two ways: `apply_leave` and plain `POST /api/resource/Student Leave Application` (Student DocPerm create, no row filter). Both proven in both states by database rows. `enroll_in_program` is **not** a write leak (M1): it returns another student's enrollment id (read) and fails with HTTP 500 for an unenrolled program.
- **Payments (M4, suspected):** `handle_payment_success` does not tie the paid order to the invoice or its amount (Medium; High if a gateway is configured). Code read only.
- Second cause: 22 whitelisted endpoints are LEAK-confirmed. They take a student/program/group id (or none) and read with raw SQL, `get_all`, `db.get_value` or `ignore_permissions`, or reach a doctype with no row filter, with no ownership or role check. Most are catalog data (low harm).
- The `Student` doctype itself is protected (hooks work): neither SA nor GA could read Student B, by REST, `client.get`, `getdoc`.
- Probe v2: 904 attempts per state, two states (fresh install, and after `guardian_invoice_permission`). Leaked=YES against the other family, fresh: SA 47, GA 41, SB 47, GB 41; patched: SA 47, GA 51, SB 47, GB 51 (v1: 888 attempts, 40/38/41/38 and 41/47/41/47).
- Endpoints (67): 21 OK, 3 OK-low, 22 LEAK-confirmed, 7 LEAK-suspected, 13 needs-owner, 1 removed in 1.2 (`collect_fees`). One more LEAK-confirmed path is not a whitelisted function: the doctype-level create of Student Leave Application. No `allow_guest=True` anywhere in the app (grep). (v1: 32 OK, 18, 5, 11, 1; the differences are the corrections below, not new endpoints.)

## 1. Whitelisted endpoints (67)

Columns: file:line, function and arguments, bypass tokens found in the body (`sql`, `get_all`, `db.get_value`, `ignore_perm`; `perm-check` = body contains a permission/role/ownership check), probe HTTP codes as SA/GA against family B, verdict. Reach: every one requires a logged-in session (no guest); any logged-in portal user can call any of them, because `@frappe.whitelist()` has no role argument anywhere. Verdict notes use the probe.

| file:line | function(args) | bypass / check | probe HTTP | verdict | note |
|---|---|---|---|---|---|
| api.py:57 | `enroll_student(source_name)` | db.get_value, ignore_perm (no check in body) | 403 | needs-owner | **No role or ownership check in the body.** The 403 comes from `save()`: Student and Guardian have no create right on Student. The probe only passed `source_name="none"`. Safe today only because of the DocPerm; v1 of this row wrongly said "role check in body". |
| api.py:102 | `check_attendance_records_exist(course_schedule, student_group, date)` | get_list | 200 | needs-owner | Returns whether attendance exists for any course schedule/group/date (get_list, so permission-filtered, and Student role reads Student Attendance with no row filter). |
| api.py:124 | `mark_attendance(students_present, students_absent, course_schedule, student_group, date)` | db.get_value (no check in body) | 403 | needs-owner | **No check in the body.** The 403 comes from `save()` (portal roles have no create right on Student Attendance). Safe today only because of the DocPerm. |
| api.py:225 | `get_student_group_students(student_group, include_inactive)` | get_all, perm-check | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| api.py:253 | `get_fee_structure(program, academic_term)` | db.get_value | 200 | LEAK-confirmed | Fee structure id by program (shared catalog data; low harm). |
| api.py:269 | `get_fee_components(fee_structure)` | get_all | 200 | LEAK-confirmed | **v1 said OK; wrong.** `get_all` reads Fee Component rows of any Fee Structure although Student and Guardian cannot read Fee Structure. v2 probe: SA and GA got B's components (category and amount 900, A's own is 700). Low harm (fee catalog); same class as `get_fee_structure`. |
| api.py:285 | `get_fee_schedule(program, student_category)` | get_all | 200 | LEAK-confirmed | **v1 said OK on an empty answer.** `get_all` on Program Fee by program. v2 probe (Program Fee row added for each program, amount 800 / 1100): SA and GA got B's row. Low harm (catalog). `Program` has no Program Fee table field, so such rows only exist if written directly. |
| api.py:301 | `collect_fees(fees, amt)` | db.get_value | 500 | removed in 1.2 | Not counted (branch edu/1.2-collect-fees, unmerged). Probe: 500. |
| api.py:312 | `get_course_schedule_events(start, end, filters)` | qb.get_query(ignore_permissions=False) | 200 | LEAK-confirmed | **Reason corrected (v1: "raw SQL with ignore_permissions").** The code uses `frappe.qb.get_query(..., ignore_permissions=False)`, so the DocPerm read check applies. The leak is real because the Course Schedule DocPerm (Student, Guardian: read) has no row filter: every group's schedule, rooms and instructors are returned. It belongs with the doctype conditions (Course Schedule, §6 step 1.3h), not with the raw-SQL endpoint step. |
| api.py:348 | `get_assessment_criteria(course)` | get_all | 200 | LEAK-confirmed | **v1 said OK on an empty answer.** `get_all` on Course Assessment Criteria by course. v2 probe (criteria added to each course): SA and GA got B's course criteria and weightage. Low harm (catalog). |
| api.py:362 | `get_assessment_students(assessment_plan, student_group)` | perm-check | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| api.py:392 | `get_assessment_details(assessment_plan)` | get_all | 200 | LEAK-confirmed | Assessment criteria of any plan (catalog data; low harm). |
| api.py:426 | `get_grade(grading_scale, percentage)` | get_all | 200 | OK | Returns shared or own data only in probe. |
| api.py:453 | `mark_assessment_result(assessment_plan, scores)` | - | 500 | needs-owner | Probe 500 on test args (not reached). No role check in body; Frappe doc permission on Assessment Result applies when saving. |
| api.py:490 | `submit_assessment_results(assessment_plan, student_group)` | - | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| api.py:522 | `update_email_group(doctype, name)` | db.get_value (no check in body) | 403 | needs-owner | **No check in the body.** The 403 comes from `save()`. Safe today only because of the DocPerm. |
| api.py:540 | `get_current_enrollment(student, academic_year)` | sql | 200 | LEAK-confirmed | Raw SQL by student id; returns program enrollment, student name and program of any student. |
| api.py:570 | `get_instructors(student_group)` | get_all | 200 | LEAK-confirmed | get_all by student group id. |
| api.py:577 | `get_user_info()` | get_list | 200 | OK | get_list of own User (permission filtered). |
| api.py:591 | `get_user_role()` | perm-check | 200 | OK | Returns shared or own data only in probe. |
| api.py:650 | `get_student_profile(student)` | db.get_value, perm-check | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| api.py:673 | `get_program_context(student, program)` | perm-check | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| api.py:696 | `get_guardian_info()` | db.get_value | 200 | OK | Keyed to session user. |
| api.py:723 | `get_guardian_students()` | sql | 200 | OK | Raw SQL keyed to session user; GA saw own children only. |
| api.py:755 | `get_portal_context()` | - | 200 | OK | Built from caller identity only. |
| api.py:770 | `get_student_programs(student)` | get_list, perm-check | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| api.py:801 | `get_course_list_based_on_program(program_name)` | get_doc | 200 | LEAK-confirmed | Course list of any program (catalog data; low harm). |
| api.py:812 | `get_course_schedule_for_student(program_name, student_groups)` | get_list | 200 | LEAK-confirmed | Schedule rows for any program/student_groups. |
| api.py:836 | `apply_leave(leave_data, program_name)` | save() (no ownership check) | 200 (write), 403 (GA) | LEAK-confirmed | No ownership check on `leave_data["student"]`. SA created a leave application for student B in **both** states (v2 probe: HTTP 200, `apply_leave` returns null so the proof is the database row, listed in `1.3a-leaks.md` "write proof"). v1 saw 417 (duplicate check) in the patched state because the dates repeated; v2 uses unique dates. GA gets 403 (no create right). **Not the only path:** see the next row (M3). |
| (DocPerm, no endpoint) | `POST /api/resource/Student Leave Application` (doctype-level create) | Student DocPerm create | 200 (write) | LEAK-confirmed | **New (M3).** The Student role has `create` on Student Leave Application with no row filter and no `has_permission` hook. SA created a leave application for student B straight through REST (v2 probe, both states; DB rows in the write proof). Fixing `apply_leave` alone does not close it. Not a whitelisted function, so it is not one of the 67. |
| api.py:897 | `get_student_invoices(student)` | get_list, perm-check | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| api.py:990 | `get_school_abbr_logo()` | - | 200 | OK | Returns shared or own data only in probe. |
| api.py:999 | `get_student_attendance(student, student_group)` | get_list, perm-check | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| billing.py:48 | `get_payment_options(doctype, docname, phone, currency)` | db.get_value | 417 | LEAK-suspected | Reads the invoice by name with `db.get_value` (no ownership check) and creates a gateway order for its **full outstanding amount**, returning it. With a gateway configured this would expose another family's outstanding amount and create orders against it. Probe stopped at 417 (no gateway); code read only. |
| billing.py:101-131 | `handle_payment_success(response, against_invoice, billing_details)` | ignore_perm, flags.ignore_account_permission | 417 | LEAK-suspected | **Severity Medium; High if a gateway is configured (M4).** `verify_payment_signature(response)` only proves that the order id and payment id belong together. Nothing ties the paid order to `against_invoice` or its amount: `get_payment_entry("Sales Invoice", against_invoice)` is built for the invoice's **full outstanding amount** and saved/submitted with `ignore_permissions=True`. Suspected abuse: pay a small order, then post its valid signature against a large invoice (own or another family's). Fix is an order-to-invoice and amount binding, not only an ownership check. Code read only (no gateway); testable with a mocked `get_client()`. |
| billing.py:134 | `handle_payment_failure(response, against_invoice, billing_details)` | - | 417 | LEAK-suspected | No ownership check on against_invoice; probe stopped at 417. |
| doctype/article/article.py:15 | `get_topics_without_article(article)` | get_all, get_doc | 200 | LEAK-suspected | Probe answered empty (`article="none"`), which proves nothing. No role check in the body. Low harm (catalog). |
| doctype/course/course.py:36 | `add_course_to_programs(course, programs, mandatory)` | get_doc | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| doctype/course/course.py:55 | `get_programs_without_course(course)` | get_all, get_doc | 200 | LEAK-confirmed | Returns program names (catalog, `["Prog-A"]` for a course of B) to any portal user. Low harm. |
| doctype/course_scheduling_tool/course_scheduling_tool.py:17 | `schedule_course(days)` | db.get_value | not probed | needs-owner | Not probed (doc method, tool, or no non-staff reachable path); no ownership check in body. Frappe only allows doc methods with read permission on the doc. |
| doctype/fee_schedule/fee_schedule.py:141 | `create_fees()` | - | not probed | needs-owner | Not probed (doc method, tool, or no non-staff reachable path); no ownership check in body. Frappe only allows doc methods with read permission on the doc. |
| doctype/fee_schedule/fee_schedule.py:361 | `get_total_students(student_group, academic_year, academic_term, student_category)` | - | 200 | OK-low | Returns a count for any group/year; no names. |
| doctype/fee_schedule/fee_schedule.py:374 | `get_fee_structure(source_name, target_doc)` | ignore_perm, get_doc | 200 | LEAK-confirmed | get_mapped_doc with ignore_permissions copies a Fee Structure into a Fee Schedule dict for any name (HTTP 200 for SA and GA). |
| doctype/fee_structure/fee_structure.py:70 | `get_amount_distribution_based_on_fee_plan(components, total_amount, fee_plan, academic_year)` | get_list | not probed | needs-owner | Not probed (doc method, tool, or no non-staff reachable path); no ownership check in body. Frappe only allows doc methods with read permission on the doc. |
| doctype/fee_structure/fee_structure.py:171 | `make_fee_schedule(source_name, dialog_values, per_component_amount, total_amount, target_doc)` | get_doc | not probed | needs-owner | Not probed (doc method, tool, or no non-staff reachable path); no ownership check in body. Frappe only allows doc methods with read permission on the doc. |
| doctype/fee_structure/fee_structure.py:243 | `make_term_wise_fee_schedule(source_name, target_doc)` | get_doc | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| doctype/guardian/guardian.py:43 | `invite_guardian(guardian)` | ignore_perm, get_doc, perm-check | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| doctype/program_enrollment/program_enrollment.py:94 | `get_courses()` | sql | not probed | LEAK-suspected | Raw SQL, no role check; not probed. |
| doctype/program_enrollment/program_enrollment.py:133 | `get_program_courses(doctype, txt, searchfield, start, page_len, filters)` | sql, ignore_perm | 200 | LEAK-confirmed | Courses of any program (catalog). |
| doctype/program_enrollment/program_enrollment.py:166 | `get_students(doctype, txt, searchfield, start, page_len, filters)` | sql, get_list | 200 | LEAK-confirmed | Student link search (raw SQL + get_list). |
| doctype/program_enrollment_tool/program_enrollment_tool.py:21 | `get_students()` | sql | 200 | LEAK-confirmed | Student list by program/year (raw SQL, no role check). |
| doctype/program_enrollment_tool/program_enrollment_tool.py:94 | `enroll_students()` | - | not probed | needs-owner | Not probed (doc method, tool, or no non-staff reachable path); no ownership check in body. Frappe only allows doc methods with read permission on the doc. |
| doctype/quiz/quiz.py:81 | `get_topics_without_quiz(quiz)` | get_all, get_doc | 200 | LEAK-suspected | Probe answered empty (`quiz="none"`), which proves nothing. No role check in the body. Low harm (catalog). |
| doctype/student_attendance_tool/student_attendance_tool.py:14 | `get_student_attendance_records(based_on, date, student_group, course_schedule)` | sql, get_all, db.get_value | 200 | LEAK-confirmed | Student ids, names and attendance status of any student group and date (raw SQL, get_all). |
| doctype/student_group/student_group.py:105 | `get_students(academic_year, group_based_on, academic_term, program, batch, student_category, course)` | db.get_value | 200 | LEAK-confirmed | Student ids/names by program and year (db.get_value + sql). |
| doctype/student_group/student_group.py:173 | `fetch_students(doctype, txt, searchfield, start, page_len, filters)` | sql | 200 | LEAK-confirmed | Student ids and names for any program (link-search helper). |
| doctype/student_group_creation_tool/student_group_creation_tool.py:14 | `get_courses()` | sql | not probed | LEAK-suspected | Raw SQL, no role check; not probed. |
| doctype/student_group_creation_tool/student_group_creation_tool.py:67 | `create_student_groups()` | - | not probed | needs-owner | Not probed (doc method, tool, or no non-staff reachable path); no ownership check in body. Frappe only allows doc methods with read permission on the doc. |
| doctype/student_leave_application/student_leave_application.py:155 | `get_student_groups(student)` | get_all | 200 | LEAK-confirmed | Student groups of any student id (get_all). |
| doctype/student_report_generation_tool/student_report_generation_tool.py:24 | `preview_report_card(doc)` | - | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| doctype/topic/topic.py:27 | `get_courses_without_topic(topic)` | get_all, get_doc | 200 | LEAK-confirmed | All course names (catalog). |
| doctype/topic/topic.py:38 | `add_topic_to_courses(topic, courses, mandatory)` | get_doc | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| doctype/topic/topic.py:56 | `add_content_to_topics(content_type, content, topics)` | get_doc | not probed | needs-owner | Not probed (doc method, tool, or no non-staff reachable path); no ownership check in body. Frappe only allows doc methods with read permission on the doc. |
| report/student_monthly_attendance_sheet/student_monthly_attendance_sheet.py:204 | `get_year_list()` | get_list | 200 | OK-low | Years with attendance; get_list. No personal data. |
| utils.py:125 | `enroll_in_program(program_name, student)` | get_doc (no ownership check) | 200 | LEAK-confirmed | **Reclassified (M1): a read leak plus a latent write, not a write leak.** With `student` set, `frappe.get_doc("Student", student)` runs with no ownership check; the call returns that student's existing enrollment id (v1 saw `{"message": "EDU-ENR-..."}` for B, from the "already enrolled" branch). For a program B is **not** in, SA and GA both got HTTP 500 `AttributeError: 'Program' object has no attribute 'allow_self_enroll'` and no Program Enrollment row was created (rows 2 before and after, `1.3a-live-checks-v2.txt`). `allow_self_enroll` is only referenced at utils.py:144 and :158; no doctype has the field. The write path (`student.enroll_in_program`, utils.py:162) opens only if someone adds that custom field. |
| utils.py:187 | `add_activity(course, content_type, content, program)` | get_current_student() | 404,500 | OK-low | **Not a cross-family leak (L6).** It acts only on the session's own student (`get_current_student()`), so there is no foreign id to pass. It also crashes today (`get_or_create_course_enrollment` calls `program.name` on a string, utils.py:399). Bug, not a permission finding. |
| utils.py:206 | `evaluate_quiz(quiz_response, quiz_name, course, program, time_taken)` | get_doc | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| utils.py:232 | `get_quiz(quiz_name, course)` | get_doc | 404 | needs-owner | Probe 404 on test args; reads a quiz by name with get_doc. Quiz content may be catalog; owner to decide. |

## 2. Permission skips (recount at 4d1655d)

### `ignore_permissions=True`: 15

- api.py:76 `ignore_permissions=True,`
- billing.py:96 `payment_record.save(ignore_permissions=True)`
- billing.py:126 `pe.save(ignore_permissions=True)`
- doctype/course_enrollment/course_enrollment.py:88 `).insert(ignore_permissions=True)`
- doctype/course_enrollment/course_enrollment.py:105 `activity.insert(ignore_permissions=True)`
- doctype/fee_schedule/fee_schedule.py:320 `ignore_permissions=True,`
- doctype/fee_schedule/fee_schedule.py:381 `ignore_permissions=True,`
- doctype/guardian/guardian.py:68 `user.save(ignore_permissions=True)`
- doctype/student/student.py:91 `student_user.save(ignore_permissions=True)`
- doctype/student/student.py:222 `enrollment.save(ignore_permissions=True)`
- doctype/student/student.py:246 `enrollment.save(ignore_permissions=True)`
- doctype/student_leave_application/student_leave_application.py:107 `doc.insert(ignore_permissions=True, ignore_mandatory=True)`
- utils.py:391 `student.save(ignore_permissions=True)`
- education/install.py:59 `.insert(ignore_permissions=True, ignore_mandatory=True)`
- education/install.py:69 `).insert(ignore_permissions=True)`

### `ignore_permissions=False` (explicit checks, fine): 3

- api.py:325 `# ignore_permissions=False applies the read check and match conditions`
- api.py:331 `ignore_permissions=False,`
- doctype/program_enrollment/program_enrollment.py:148 `ignore_permissions=False,`

### other flags: 7

- billing.py:121 `frappe.flags.ignore_account_permission = True`
- doctype/course/course.py:43 `program.flags.ignore_mandatory = True`
- doctype/student_leave_application/student_leave_application.py:107 `doc.insert(ignore_permissions=True, ignore_mandatory=True)`
- doctype/topic/topic.py:43 `course.flags.ignore_mandatory = True`
- doctype/topic/topic.py:67 `topic.flags.ignore_mandatory = True`
- education/install.py:59 `.insert(ignore_permissions=True, ignore_mandatory=True)`
- education/install.py:80 `).insert(ignore_mandatory=True)`

Other counts (`git grep` at 4d1655d, non-test, non-patch `.py`): `frappe.get_all` / `frappe.db.get_all`: 45 calls (6 in reports); `frappe.db.sql`: 34 calls (13 in reports; v1 said 0). Brief's 15 skips: confirmed 15 `ignore_permissions=True`.

User-facing skips that matter (reachable by a portal user): `api.py:76` (`enroll_student`; **no role check in the body**, the probe 403 comes from `save()` because portal roles cannot create Student, and the probe only passed `source_name="none"`), `utils.py:391` (student save in enrol path), `course_enrollment.py:88,105` (activity/enrollment inserts from `enroll_in_program` (latent: needs `allow_self_enroll`) and `add_activity` (own student only)), `fee_schedule.py:320,381` (`get_fee_structure` map, LEAK-confirmed), `student_leave_application.py:107` (attendance insert on submit, staff path), `billing.py:96,126` (payment record/entry after gateway success; the paid order is not tied to the invoice or its amount, suspected, M4). The others run in staff, install or user-creation paths.

User-facing `get_all`/raw-SQL endpoints with the leak confirmed: see section 1 (`get_current_enrollment`, `get_instructors`, `get_student_groups`, `fetch_students`, `get_fee_components`, `get_fee_schedule`, `get_assessment_criteria`, student group/attendance tool helpers). `get_course_schedule_events` is **not** a raw-SQL case: it uses `qb.get_query(ignore_permissions=False)` and leaks because the Course Schedule DocPerm has no row filter. Report `.py` files use raw SQL but are role-gated by the report JSON (Academics User, Instructor, Education Manager, Accounts roles; Student/Guardian are not in any report's roles), so OK for the portal.

## 3. Permission hooks

| hook | file:line | verdict |
|---|---|---|
| `permission_query_conditions["Student"]` | hooks.py:175, student.py:321 | OK: portal-only users see their own record or the records of their guardian; probe: no leak on Student for SA, GA, SB, GB. |
| `has_permission["Student"]` | hooks.py:179 | OK, same. |
| `add_to_apps_screen.has_permission` = `education.api.permissions.has_app_permission` | hooks.py:22, api/permissions.py:4 | OK: app visible only to Administrator and Education Manager. It only controls the app screen, not data. |
| `has_website_permission` | none | none exist. |
| any other doctype hook | none | **Gap:** no `permission_query_conditions` or `has_permission` for Sales Invoice, Guardian, Program Enrollment, Student Attendance, Assessment Result, Student Leave Application (read **and** create, M3), Course Schedule, Fees. |

## 4. Install-time and patch-time permissions

Fresh state = state after `after_install`; patched = after `patches.v15_0.guardian_invoice_permission`. DocPerm dump (`1.3a-docperm-dump-v2.log`, taken in the patched state: 15 DocPerm + 2 Custom DocPerm, i.e. the Guardian Sales Invoice row is the patch's; fresh state has only the Student one; 0 User Permissions, `if_owner=0` everywhere):

| role | doctype | rights | source |
|---|---|---|---|
| Student | Sales Invoice | read, write, print (Custom DocPerm) | `install.py:98-107` `create_invoice_permissions`, patch `student_role_permission_sales_invoice` |
| Guardian | Sales Invoice | read, print | patch `guardian_invoice_permission` only (state: patched) |
| Student | Assessment Result, Course Schedule, Program, Program Enrollment, Student, Student Attendance, Student Leave Application (+create) | read, share, print, email, report, export | doctype JSON |
| Guardian | Assessment Result, Course Schedule, Guardian, Program, Program Enrollment, Student, Student Attendance, Student Leave Application | read, share, print, email, report, export | doctype JSON |

- `install.py:get_permissions()` also grants `Academics User` read/write/create on User and Customer. Not probed (staff role), note for the owner: it allows a staff user to create or edit any User.
- The app creates no User Permission rows; links between a portal user, student, guardian and customer exist only as fields (`Student.user`, `Guardian.user`, `Student Guardian`, `Student.customer`), and no query condition enforces them except for Student.
- Fresh install has **no** Guardian invoice permission, so on a new site the Guardian cannot read invoices at all; the patch adds it. Both states leak: fresh via the Student role, patched via both roles.
- `after_install` assumes the Guardian role; the patch is a no-op when the role is absent.
- **Role desk access (M2, L4).** `install.py:84-94` `create_student_role` / `create_guardian_role` create Student and Guardian with `desk_access: 1` (`1.3a-docperm-dump-v2.log` shows 1 for both). Patch `v15_0.create_guardian_role` also creates Guardian with 1. Patch `v15_0.student_role_desk_access` sets **Student** to 0, but only runs on upgraded sites; **Guardian** is never changed. So: fresh site = Student 1, Guardian 1; upgraded site = Student 0, Guardian 1. Users whose only roles have desk access become `System User`; v2 live check: SA, GA, SB, GB are all `System User` and reach `/app` and `/app/sales-invoice` (HTTP 200).
- **Patch `v15_0.create_custom_permissions` (L4).** Re-applies `install.get_permissions()` on every site that runs it: Student read/write/print on Sales Invoice, and Academics User read/write/create on User and Customer. Together with `student_role_permission_sales_invoice` it is how upgraded sites got the Student Sales Invoice rights. Any fix that removes Student **write** on Sales Invoice must also change `get_permissions()` and `create_invoice_permissions()` (install.py), otherwise a fresh install or a re-run grants it again.
- Patch order in `patches.txt` (post_model_sync): `student_role_desk_access`, `student_role_permission_sales_invoice`, `create_custom_permissions`, `create_guardian_role`, `guardian_invoice_permission`.
- **Student write on Sales Invoice.** Writing to a submitted invoice returned 403 in the probe, and the audit's draft-invoice write also returned 403, so no exploit is proven; the right is still excess privilege (a Student should not hold write on invoices).

## 5. Leak proof, condensed

| surface | state fresh | state patched |
|---|---|---|
| Student, other family | no leak | no leak |
| Sales Invoice (list, get, getdoc, reportview, search_link, get_value) | SA, SB leak; GA, GB do not | all four leak |
| Sales Invoice print view (`/printview?doctype=Sales Invoice&name=<B's invoice>`) (L8) | SA, SB: 200 with the other family's invoice; GA, GB: no | all four: 200 with the other family's invoice |
| Guardian, Program Enrollment, Student Attendance, Assessment Result, Student Leave Application (read) | leak (all four users, except Student users on Guardian) | same |
| Student Leave Application **create** for the other family's student (M3): `apply_leave` and `POST /api/resource/Student Leave Application` | SA, SB create rows (DB-proven); GA, GB 403 | same (v2 uses unique dates, so the write is proven in this state too) |
| Course Schedule | leak (low harm, group schedule) | same |
| `User` list (`fields=["*"]`) | leak: every user's name/email | same (frappe core read for All, outside the education app) |
| Write (`client.set_value` on Sales Invoice, Guardian, Student) | 403 | 403 |
| endpoints | see section 1 | same, plus Guardian |

Attempts with leaked=YES against the other family (v2, includes the post-processed write rows): fresh SA 47, GA 41, SB 47, GB 41; patched SA 47, GA 51, SB 47, GB 51. 904 attempts per state. In v2 only the **fresh** and **patched** states of the same bench were run; the third real-world state (upgraded site with Student `desk_access` 0) is not covered.
Controls (own family): reads that the roles are meant to have work (own Student, own Sales Invoice where granted, `get_student_profile`, `get_student_invoices`, `get_guardian_students`, own enrollment/attendance). Own-family reads that return 403 are roles without permission by design (Customer, Fees, Fee Structure, Student Group, Student reading Guardian); `get_student_group_students` returns 403 for portal users.

## 6. Proposed fix steps (proposal, the Director decides)

Order after the audit (M1-M4, L3, L6): money data first, then the student-linked doctypes, then the write paths, then payments (moved up ahead of the catalog-data steps), desk access, and the catalog reads last. Each step is one change and one test; every red test is a test that **fails on today's code** (the line after each test says what it returns today). Isolation tests run as a portal user against a second family, hit REST/`frappe.client` and at least one desk surface (the portal and the desk are both reachable, see M2), and run in **both** states (fresh install, and after `guardian_invoice_permission`).

1. **1.3b Sales Invoice isolation** (money data, names, amounts, GST ids). `permission_query_conditions` and `has_permission` for Sales Invoice for portal-only users, limited to the invoices of the own student's customer (Student role) or the children's customer (Guardian role). Also remove Student **write** on Sales Invoice (`install.get_permissions()`, `create_invoice_permissions()`). Red tests (each fails today): `frappe.get_list("Sales Invoice")` as SA returns only IA (today: IA and IB); `frappe.get_doc("Sales Invoice", IB)` as SA raises PermissionError (today: returns); `/printview?doctype=Sales Invoice&name=IB` as SA returns 403 (today: 200 with B's amount, L8); same three as GA in the patched state; `frappe.has_permission("Sales Invoice", "write", user=SA)` is False (today: True).
2. **1.3c Student-linked read isolation**, five small steps sharing one helper "students of the session user" (introduced in 1.3c1) and one test per doctype, each as SA and GA against B, get_list and get_doc: **1.3c1 Guardian**, **1.3c2 Program Enrollment**, **1.3c3 Student Attendance**, **1.3c4 Assessment Result**, **1.3c5 Student Leave Application (read only; the create path is step 3)**. Each test fails today because the doctype returns B's rows.
3. **1.3d Write paths**, two small steps:
   - **1.3d1 Leave applications (M3).** An ownership check for `apply_leave` **and** for the doctype-level create path (`has_permission` for create, or a check in `Student Leave Application.validate`), so one helper closes both. Red tests (both fail today): SA calls `apply_leave` with B's student and gets PermissionError (today: 200 and a row for B); `POST /api/resource/Student Leave Application` as SA with B's student returns 403 and no row (today: 200, row created). Run in both states; use unique dates so the 417 duplicate check cannot mask the write.
   - **1.3d2 `enroll_in_program` (M1).** An ownership check on `student` before the `get_doc`. Red test: SA calls `enroll_in_program("Prog-B", B)` (B already enrolled) and gets PermissionError (today: HTTP 200 with B's enrollment id, a read leak). Do **not** use "no Program Enrollment row is created": that already passes today because the call fails with 500 for an unenrolled program (no `allow_self_enroll` field). `add_activity` is dropped from this step: it only acts on the session's own student (L6).
4. **1.3e Payments (M4, moved up).** Bind the gateway order to the invoice and the amount: store the invoice and amount when the order is created in `get_payment_options` (and check the caller may read the invoice there), and in `handle_payment_success` reject a payment whose order was not created for `against_invoice` or whose paid amount differs from the invoice's outstanding amount. Red tests with a mocked `get_client()` (no gateway needed): (a) a validly signed payment for an order created for invoice I1, posted against I2, raises and creates no Payment Entry (today: a Payment Entry is saved for I2's full outstanding amount); (b) an order amount smaller than the outstanding amount is rejected (today: accepted); (c) `get_payment_options` for another family's invoice raises (today: reads it by name). Severity Medium; High if a gateway is configured; suspected until the mocked test is run.
5. **1.3f Desk access (M2).** Create the Student and Guardian roles with `desk_access: 0` (`install.py:84-94`) and add a patch that sets both to 0 on existing sites (Guardian is not touched by `student_role_desk_access`). Red test: a new user whose only role is Student, or only Guardian, has `user_type == "Website User"` (today: `System User`). Open before building: whether existing users keep `System User` until re-saved, and whether the portal frontend needs desk access (check with the owner). This is hardening; it does not replace steps 1-4, because a Website User can still call REST (not tested here).
6. **1.3g Read endpoints**, split in two plus an owner decision:
   - **1.3g1 Staff-only role gate for the tool helpers**: `student_attendance_tool.get_student_attendance_records`, `student_group.get_students`, `student_group.fetch_students`, `program_enrollment.get_students` / `get_program_courses`, `program_enrollment_tool.get_students`, `get_instructors`, and the unchecked doc methods (`get_courses`, `enroll_students`, `create_student_groups`); optionally the three DocPerm-only endpoints `enroll_student`, `mark_attendance`, `update_email_group` (no check in the body today). Red test: SA and GA calling each helper get PermissionError (today: 200 with B's student ids and names, or for the doc methods the call is reachable with read permission).
   - **1.3g2 Ownership checks** for `get_current_enrollment` and `get_student_groups` (take a student id). Red test: SA passes B's student id and gets PermissionError (today: B's enrollment, program and groups).
   - **1.3g3 (owner decision)** the catalog endpoints, low harm, same pattern with `get_all`: `get_fee_structure` (both), `get_fee_components`, `get_fee_schedule`, `get_assessment_criteria`, `get_assessment_details`, `get_course_list_based_on_program`, `get_programs_without_course`, `get_courses_without_topic`, `get_course_schedule_for_student`, `get_topics_without_article`, `get_topics_without_quiz`. Red test per endpoint: SA passes B's program/structure/course id and gets PermissionError or an empty result (today: B's rows; for `get_fee_components` B's 900 amount).
7. **1.3h (owner decision) Doctype-level conditions without a student link**: Course Schedule (read for Student and Guardian with no row filter; this is also why `get_course_schedule_events` leaks) and the core `User` list readable by portal users (a `User` query condition for portal-only users). Red tests: SA `frappe.get_list("Course Schedule")` returns only the schedules of own groups (today: all); SA `frappe.get_list("User")` returns only the session user (today: every user).

## 7. Not verified

- Payment endpoints beyond HTTP 417 (no gateway configured); M4 is from reading the code (billing.py:101-131). The mocked-client test in step 1.3e is what will prove or clear it.
- `mark_assessment_result`, `get_quiz` success paths (probe args rejected); instance methods (`create_fees`, `enroll_students`, tool methods) not reached from portal users. `add_activity` crashes before any success path (L6).
- `Customer` and `Fees`: Student/Guardian have no DocPerm, so both own and other family returned 403 (no leak, but a customer-linked invoice view for the owner is not provided either).
- Upgraded sites with Student `desk_access` 0: not probed (only fresh and the guardian patch). Whether Website Users can still call REST: not tested.
- Whether `setup` fails on a fresh site before `migrate` (L7): not re-tested; the probe docstring and `1.3a-leaks.md` header now say to run `migrate` and `bench use` first, and `setup` worked on the v2 bench after them.
- Production data; only synthetic families.
