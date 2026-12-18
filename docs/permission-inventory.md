# Education permission inventory and leak proof (step 1.3a)

Base: `upstream/version-16-hotfix` @ 4d1655d. Nothing in the source was changed. Evidence: `~/edu-logs/1.3a-leaks.md` (every attempt), `1.3a-probe.py` (re-runnable), `1.3a-results-{fresh,patched}.json`, `1.3a-docperm-dump.log`. Bench: image `new-corp-erpnext-ci:v16.54.0-r3`, site `edu-school.test`, `payments` app on the test site only. All data synthetic; personal fields redacted in logs.

## Summary

- Root cause: Student and Guardian roles get **read on whole doctypes** (DocPerm, no row filter), and only `Student` has `permission_query_conditions` / `has_permission` hooks. Any portal user reads every other family's Sales Invoice (Student in a fresh install, Guardian after the patch), Guardian, Program Enrollment, Student Attendance, Assessment Result, Student Leave Application, through desk REST, `frappe.client.get/get_list/get_value`, `getdoc`, `reportview.get`, `search_link`.
- Second cause: 18 whitelisted education endpoints take a student/program/group id (or none) and read with raw SQL, `get_all` or `ignore_permissions`, with no ownership or role check.
- The `Student` doctype itself is protected (hooks work): neither SA nor GA could read Student B, by REST, `client.get`, `getdoc`.
- Probe: 888 attempts per state, two states (fresh install, and after `guardian_invoice_permission`).
- Endpoints (67): 32 OK, 18 LEAK-confirmed, 5 LEAK-suspected, 11 needs-owner, 1 removed in 1.2 (`collect_fees`). No `allow_guest=True` anywhere in the app (grep).

## 1. Whitelisted endpoints (67)

Columns: file:line, function and arguments, bypass tokens found in the body (`sql`, `get_all`, `db.get_value`, `ignore_perm`; `perm-check` = body contains a permission/role/ownership check), probe HTTP codes as SA/GA against family B, verdict. Reach: every one requires a logged-in session (no guest); any logged-in portal user can call any of them, because `@frappe.whitelist()` has no role argument anywhere. Verdict notes use the probe.

| file:line | function(args) | bypass / check | probe HTTP | verdict | note |
|---|---|---|---|---|---|
| api.py:57 | `enroll_student(source_name)` | db.get_value, ignore_perm | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| api.py:102 | `check_attendance_records_exist(course_schedule, student_group, date)` | get_list | 200 | needs-owner | Returns whether attendance exists for any course schedule/group/date (get_list, so permission-filtered, and Student role reads Student Attendance with no row filter). |
| api.py:124 | `mark_attendance(students_present, students_absent, course_schedule, student_group, date)` | db.get_value | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| api.py:225 | `get_student_group_students(student_group, include_inactive)` | get_all, perm-check | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| api.py:253 | `get_fee_structure(program, academic_term)` | db.get_value | 200 | LEAK-confirmed | Fee structure id by program (shared catalog data; low harm). |
| api.py:269 | `get_fee_components(fee_structure)` | get_all | 200 | OK | Returns shared or own data only in probe. |
| api.py:285 | `get_fee_schedule(program, student_category)` | get_all | 200 | OK | Returns shared or own data only in probe. |
| api.py:301 | `collect_fees(fees, amt)` | db.get_value | 500 | removed in 1.2 | Not counted (branch edu/1.2-collect-fees, unmerged). Probe: 500. |
| api.py:312 | `get_course_schedule_events(start, end, filters)` | sql, ignore_perm | 200 | LEAK-confirmed | Raw SQL with ignore_permissions; returns every course schedule (all families' groups/rooms/instructors). |
| api.py:348 | `get_assessment_criteria(course)` | get_all | 200 | OK | Returns shared or own data only in probe. |
| api.py:362 | `get_assessment_students(assessment_plan, student_group)` | perm-check | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| api.py:392 | `get_assessment_details(assessment_plan)` | get_all | 200 | LEAK-confirmed | Assessment criteria of any plan (catalog data; low harm). |
| api.py:426 | `get_grade(grading_scale, percentage)` | get_all | 200 | OK | Returns shared or own data only in probe. |
| api.py:453 | `mark_assessment_result(assessment_plan, scores)` | - | 500 | needs-owner | Probe 500 on test args (not reached). No role check in body; Frappe doc permission on Assessment Result applies when saving. |
| api.py:490 | `submit_assessment_results(assessment_plan, student_group)` | - | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| api.py:522 | `update_email_group(doctype, name)` | db.get_value | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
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
| api.py:836 | `apply_leave(leave_data, program_name)` | - | 200,403,417 | LEAK-confirmed | No ownership check on the student argument; as SA (fresh) a leave application for student B was created (HTTP 200, row EDU-SLA-…-00003 appears in the Student Leave Application list); the patched-state repeat hit the duplicate check (417) for SA and 403 for GA. Write path. |
| api.py:897 | `get_student_invoices(student)` | get_list, perm-check | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| api.py:990 | `get_school_abbr_logo()` | - | 200 | OK | Returns shared or own data only in probe. |
| api.py:999 | `get_student_attendance(student, student_group)` | get_list, perm-check | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| billing.py:48 | `get_payment_options(doctype, docname, phone, currency)` | db.get_value | 417 | needs-owner | Reads the invoice with db.get_value, no ownership check; probe stopped at 417 (no gateway). Invoice amounts may leak with a gateway. |
| billing.py:101 | `handle_payment_success(response, against_invoice, billing_details)` | ignore_perm | 417 | LEAK-suspected | No ownership check on against_invoice; saves Payment Entry with ignore_permissions after payment-gateway checks. Probe stopped at 417 (no gateway configured). |
| billing.py:134 | `handle_payment_failure(response, against_invoice, billing_details)` | - | 417 | LEAK-suspected | No ownership check on against_invoice; probe stopped at 417. |
| doctype/article/article.py:15 | `get_topics_without_article(article)` | get_all, get_doc | 200 | OK | Returns shared or own data only in probe. |
| doctype/course/course.py:36 | `add_course_to_programs(course, programs, mandatory)` | get_doc | 403 | OK | Rejected cross-family call with 403 (explicit check or role gate). |
| doctype/course/course.py:55 | `get_programs_without_course(course)` | get_all, get_doc | 200 | OK | Returns shared or own data only in probe. |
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
| doctype/quiz/quiz.py:81 | `get_topics_without_quiz(quiz)` | get_all, get_doc | 200 | OK | Returns shared or own data only in probe. |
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
| utils.py:125 | `enroll_in_program(program_name, student)` | get_doc | 200 | LEAK-confirmed | Any logged-in user passes any student and program; SA, GA both got B's enrollment id back (HTTP 200). Write path (creates Program Enrollment through ignore-permission doc API). |
| utils.py:187 | `add_activity(course, content_type, content, program)` | - | 404,500 | LEAK-suspected | No ownership check; probe could not exercise the success path (500/404 on the test args). Writes a Course Activity for the named course. |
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

Other counts: `frappe.get_all`/`db.get_all`  calls (non-test, non-patch), `frappe.db.sql*` 0 calls, `frappe.qb` raw queries in tools/reports. Brief's 15 skips: confirmed 15 `ignore_permissions=True`.

User-facing skips that matter (reachable by a portal user): `api.py:76` (`enroll_student`, gated by Education/Academics role check in body, probe 403), `utils.py:391` (student save in enrol path), `course_enrollment.py:88,105` (activity/enrollment inserts from `enroll_in_program`/`add_activity`), `fee_schedule.py:320,381` (`get_fee_structure` map, LEAK-confirmed), `student_leave_application.py:107` (attendance insert on submit, staff path), `billing.py:96,126` (payment record/entry after gateway success; ownership of the invoice not checked, suspected). The others run in staff, install or user-creation paths.

User-facing `get_all`/raw-SQL endpoints with the leak confirmed: see section 1 (`get_current_enrollment`, `get_course_schedule_events`, `get_instructors`, `get_student_groups`, `fetch_students`, student group/attendance tool helpers). Report `.py` files use raw SQL but are role-gated by the report JSON (Academics User, Instructor, Education Manager, Accounts roles; Student/Guardian are not in any report's roles), so OK for the portal.

## 3. Permission hooks

| hook | file:line | verdict |
|---|---|---|
| `permission_query_conditions["Student"]` | hooks.py:175, student.py:321 | OK: portal-only users see their own record or the records of their guardian; probe: no leak on Student for SA, GA, SB, GB. |
| `has_permission["Student"]` | hooks.py:179 | OK, same. |
| `add_to_apps_screen.has_permission` = `education.api.permissions.has_app_permission` | hooks.py:22, api/permissions.py:4 | OK: app visible only to Administrator and Education Manager. It only controls the app screen, not data. |
| `has_website_permission` | none | none exist. |
| any other doctype hook | none | **Gap:** no `permission_query_conditions` or `has_permission` for Sales Invoice, Guardian, Program Enrollment, Student Attendance, Assessment Result, Student Leave Application, Course Schedule, Fees. |

## 4. Install-time and patch-time permissions

Fresh state = state after `after_install`; patched = after `patches.v15_0.guardian_invoice_permission`. DocPerm dump (`1.3a-docperm-dump.log`, 15 DocPerm + 1 Custom DocPerm, 0 User Permissions, `if_owner=0` everywhere):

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

## 5. Leak proof, condensed

| surface | state fresh | state patched |
|---|---|---|
| Student, other family | no leak | no leak |
| Sales Invoice (list, get, getdoc, reportview, search_link, get_value) | SA, SB leak; GA, GB do not | all four leak |
| Guardian, Program Enrollment, Student Attendance, Assessment Result, Student Leave Application | leak (all four users, except Student users on Guardian) | same |
| Course Schedule | leak (low harm, group schedule) | same |
| `User` list (`fields=["*"]`) | leak: every user's name/email | same (frappe core read for All, outside the education app) |
| Write (`client.set_value` on Sales Invoice, Guardian, Student) | 403 | 403 |
| endpoints | see section 1 | same, plus Guardian |

Attempts with leaked=YES against the other family: fresh SA 40, GA 38, SB 41, GB 38; patched 41, 47, 41, 47.
Controls (own family): reads that the roles are meant to have work (own Student, own Sales Invoice where granted, `get_student_profile`, `get_student_invoices`, `get_guardian_students`, own enrollment/attendance). Own-family reads that return 403 are roles without permission by design (Customer, Fees, Fee Structure, Student Group, Student reading Guardian); 30 distinct own-family paths returned non-200, listed in `1.3a-leaks.md`; `get_student_group_students` returns 403 for portal users.

## 6. Proposed fix steps (proposal, the Director decides)

Order by harm. One change and one test each. The red test is run as a portal user against a second family and asserts 0 foreign rows or PermissionError.

1. **1.3b Sales Invoice isolation** (worst: money data, names, amounts, GST ids). Add `permission_query_conditions` and `has_permission` for Sales Invoice for portal-only users limited to the invoices of own students' customer (Student role) or children's customer (Guardian role). Red test: `test_sales_invoice_isolation` — SA `frappe.get_list("Sales Invoice")` returns only IA; `frappe.get_doc` on IB raises; same for GA after the guardian patch.
2. **1.3c Student-linked doctypes**: Guardian, Program Enrollment, Student Attendance, Assessment Result, Student Leave Application. One generic condition keyed to the portal user's students. Red tests per doctype: list and get as SA against B.
3. **1.3d Write endpoints**: `apply_leave` and `utils.enroll_in_program` (and `add_activity`) must check that the student belongs to the caller. Red test: SA posts B's student id and gets PermissionError, no row created.
4. **1.3e Read endpoints with raw SQL / get_all / ignore_permissions**: `get_current_enrollment`, `get_course_schedule_events`, `get_course_schedule_for_student`, `get_instructors`, `get_student_groups`, `fetch_students`, student attendance tool helpers, `get_students` helpers, `fee_schedule.get_fee_structure`. Add a role check (staff only) or an ownership check. Red test: SA/GA call with B ids and get 403/empty.
5. **1.3f Payment endpoints** (`billing.get_payment_options`, `handle_payment_success/failure`): check the invoice belongs to the caller before reading or saving. Needs a gateway fixture to test; not provable on the current bench (suspected).
6. **1.3g (owner decision)**: `User` list readable by portal users (core behaviour; a `User` query condition for portal-only users) and Course Schedule/catalog endpoints (low harm).

## 7. Not verified

- Payment endpoints beyond HTTP 417 (no gateway configured).
- `add_activity`, `mark_assessment_result`, `get_quiz` success paths (probe args rejected); instance methods (`create_fees`, `enroll_students`, tool methods) not reached from portal users.
- `Customer` and `Fees`: Student/Guardian have no DocPerm, so both own and other family returned 403 (no leak, but a customer-linked invoice view for the owner is not provided either).
- Production data; only synthetic families.
