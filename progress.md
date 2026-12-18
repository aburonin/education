# Step 1.3b: Sales Invoice isolation for Student and Guardian users

Scope: read isolation only. Removing Student write on Sales Invoice and the patch for existing sites is step 1.3b2 (audit finding N5).

## Done
- `education/education/sales_invoice_permissions.py`: `has_permission` and `get_permission_query_conditions` for Sales Invoice, wired in `hooks.py`.
  A portal-only user (every role granting read on Sales Invoice is Student or Guardian) sees an invoice only if its `customer` is the
  customer of a Student whose `user` is the caller, or of a Student linked to one of the caller's guardians. Fail closed: no student or guardian link
  gives `1=0`; an invoice with an empty customer is refused. Staff roles are unchanged.
- `_is_portal_only_user(user, doctype="Student")` in `student.py` now takes the doctype (default keeps the Student behaviour); no copy.
- Tests: `education/education/test_sales_invoice_permissions.py`, 8 tests (list, read, print view, guardian with patch, fail closed, staff control, has_permission, empty customer).

## Evidence (all in ~/edu-logs/1.3b-*)
- Red (fix removed): 8 ran, 7 fail, staff control passes (`1.3b-red.log`). Green: 8 ran, 8 pass (`1.3b-green.log`).
- Mutation M1, hook entries removed from hooks.py: 6 fail (list, read, print, guardian, fail-closed, has_permission). `1.3b-mutant-m1-hooks.log`.
  `test_invoice_without_customer...` stays green by design: it calls the function directly.
- Mutation M2, only the `if not customers: return "1=0"` branch removed: `test_portal_user_without_student_or_guardian_sees_no_invoices` goes red
  (an empty `in ()` is invalid SQL, so it errors instead of returning rows). `1.3b-mutant-m2-failclosed.log`.
- Full `run-tests --app education`: baseline on this branch 28 ran, 28 OK; with the change 36 ran, 36 OK, 0 failed, 0 errors, 0 skipped.
  (The 32 of step 1.2 includes four tests from 1.2's change, which this branch does not have.)
- Probe `1.3a-probe-v2.py` re-run in both states (`1.3b-probe-salesinvoice-summary.txt`, rows in `1.3b-results-*.json`):
  Sales Invoice other-family rows 48 per state, 0 leaked. Own-family reads are 200 for SA, SB in both states and for GA, GB in the patched state
  (GA, GB get 403 on all Sales Invoice calls in the fresh state: no Guardian permission before the patch, unchanged).
  Other doctypes still leak (Program Enrollment, Student Attendance, Course Schedule, Guardian, ...): out of scope here.

## Deviations and notes
- The brief says `frappe.get_doc("Sales Invoice", IB)` raises. In v16 `frappe.get_doc` does not check permission; the tests use
  `frappe.client.get` (the REST/desk path), which does, plus `get_html_and_style` and `frappe.get_print` for the print view.
- Probe environment tweaks (copy `1.3b-probe-v2-env.py`): create the company directly and skip the fiscal-year insert, because ERPNext test records
  already hold a fiscal year on this bench; mute emails (no SMTP account). The test site also needed `company` set as global default
  (it was missing after test-record preload), which the unchanged baseline needs too.
- Other apps hooking Sales Invoice (`1.3b-other-apps-hooks.txt`): egypt_accounting adds `permission_query_conditions` and `has_permission`
  (`treasury.visibility.sales_invoice_query_conditions` / `sales_invoice_has_permission`) and `has_website_permission`; erpnext only
  `has_website_permission`; erpnext_egypt_compliance and hrms none. Frappe ANDs query conditions and requires every has_permission hook to pass,
  so they combine with ours; tests ran with all of them installed. Not changed.

## Open
- 1.3b2: remove Student write on Sales Invoice (`install.get_permissions`, `create_invoice_permissions`) and the patch for existing sites.
- A user with Student role plus another role that grants read on Sales Invoice (for example Customer-type or custom roles) is treated as staff, as in the brief's definition.
