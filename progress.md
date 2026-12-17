# Progress: step 1.2, close the `collect_fees` hole

Done
- Re-grepped the worktree and the r3 image apps (erpnext, frappe, hrms) for `collect_fees`: no caller.
- Test `education/education/test_collect_fees_removed.py`: calls `education.education.api.collect_fees`
  through `frappe.handler.execute_cmd` as a Student user, an Accounts User and Administrator; each call must
  be refused and the Fees amounts must not change.
- Red (function present): 3 errors + 1 failure. The call is NOT refused: it runs and fails with
  `Unknown column 'paid_amount'`.
- Green (function removed): 4 tests OK.
- Mutation proof (old api.py put back): 3 errors + 1 failure again; restored, 4 OK.
- Full `run-tests --app education`: Ran 32, OK (28 existing + 4 new), 0 failed, 0 errors, 0 skipped.
- Test method: `--skip-test-records` is deprecated and does nothing; the `payments` app (version-16, b51f7a9887e1) was
  installed on the edu test site only.

Finding
- On this schema `Fees` has no `paid_amount` or `total_amount` column, so the endpoint was already broken:
  it raised a DB error instead of marking a fee paid. It was still an open, unchecked write path.
- A `Fees` linked to a Fee Structure cannot be saved: `Fees.income_account` fetches `Fee Structure.income_account`, which does not exist.
  The test inserts Fees without the link. Not fixed here.

Next
- PR base question (fork has no `version-16-hotfix`) goes to the owner.

## Fix run (audit findings F1 to F4)

| Finding | Commit | What |
|---|---|---|
| F1 Medium | 9dd67e4 | Refusal must be exactly `frappe.ValidationError` ("Failed to get method") or `frappe.PermissionError` ("not whitelisted"); `type(exc) is ...`, no subclasses |
| F2 Low | 9dd67e4, f98bc07 | Setup adds temporary Custom Fields `paid_amount`, `total_amount` (Currency) on Fees and deletes them in cleanup (cache cleared). f98bc07 checks amounts before the refusal, so red shows the write |
| F4 Low | 9dd67e4 | Type hints on helpers and tests; comment on each `ignore_permissions=True` |
| F3 Low | this commit | Fresh timestamped logs, md5 below |

Deviation: F1, F2 and F4 are in one commit (same file, same hunks), F2 has a follow-up commit.

Runs (bench edu-r3-*, image new-corp-erpnext-ci:v16.54.0-r3, site edu-school.test, payments version-16 at b51f7a9887e1182d114598f0b8ab3ff06150ca0e):
- Red (old api.py from 4d1655d restored temporarily): Ran 4, FAILED (failures=4). Amounts check red: outstanding 1000 became -1000 and paid_amount 0 became 1000, for Student, Accounts User and Administrator.
- Green: Ran 4, OK.
- Full `run-tests --app education`: Ran 32, passed 32, failed 0, errors 0, skipped 0.
- ruff check on the test file: clean.

Log md5 (in ~/edu-logs):
- 8538f332c3ae74b60d813c7da98e2837  1.2-fix-setup-20261218-003615.log
- a73fc43bc722343f21075fedf240625b  1.2-fix-red-20261218-010432.log
- 1a4bf2641317cc6296e93c4e6717bafe  1.2-fix-green-20261218-010432.log
- 867616c24874abd0b3c12cf76e1cb582  1.2-fix-full-20261218-010637.log
- Earlier red/green pair `1.2-fix-red-20261218-003615.log` and `1.2-fix-green-20261218-003615.log` ran the test before the amounts-first change; kept, superseded.

Not verified: the DB columns `paid_amount`/`total_amount` stay on the test site's `tabFees` after the Custom Fields are deleted (Frappe does not drop columns); harmless on a throwaway site.
