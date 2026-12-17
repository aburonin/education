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
