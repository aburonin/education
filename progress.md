# Step 1.1 progress (measurement only)

Done
- Installed education on new-corp-erpnext-ci:v16.54.0-r3 (site edu-school.test): install-app OK.
- `run-tests --app education`: 0 tests ran; run aborts in frappe test-record preload with "DocType Payment Gateway not found" (`payments` app not in image). Same for each of the 13 test modules with test methods.
- Portal `yarn build` (Vite 2, frappe-ui 0.1.17) succeeds on node 24.
- Evidence: ~/edu-logs/1.1-install.md (+ raw logs).

Deviations
- listing_tracker (in the sdc recipe) is not in the image; skipped.
- yarn install was "up to date" (get-app had populated node_modules), so cold install not re-tested.

Open questions
- Install the `payments` app so tests can run? (Director decision.)
- billing.py imports `razorpay` (not installed/declared) and erpnext's test module.
- Fees ledger v16 behaviour change not verified.
