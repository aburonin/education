# progress

- 1.3a: inventory docs/permission-inventory.md written; probe evidence in ~/edu-logs/1.3a-*. No source change.
- 1.3a fix run (audit ~/edu-logs/audit-1.3a.md, REQUEST CHANGES): doc corrected, probe v2 re-run on a fresh `edu-r3-*` bench in both states, evidence replaced by redacted `-v2` files, bench removed.

## Audit finding -> where fixed (all in commit 2090d71)

| finding | fix |
|---|---|
| M1 `enroll_in_program` | row utils.py:125 reclassified as read leak + latent write; §6 step 1.3d2 uses the red test that can go red (PermissionError on B's enrolled program); "no row created" test removed |
| M2 desk_access | Summary, §4 (new item), §5; leaks.md header corrected (System User, desk users); fix design says REST and desk are both reachable; new §6 step 1.3f |
| M3 leave create via REST | new inventory row (doctype-level create), apply_leave row, §3 gap, §5; §6 step 1.3d1 covers apply_leave and the doctype create path |
| M4 payment success | row billing.py:101-131 Medium (High with a gateway), get_payment_options suspected; payments moved up to §6 step 1.3e as order-to-invoice and amount binding with a mocked-client test |
| L1 counts | §2: 45 get_all, 34 db.sql (13 in reports) |
| L2 reasons | rows api.py:312, :57, :124, :522 and §2 text corrected; Course Schedule moved to 1.3h |
| L3 fee components etc. | get_fee_components, get_fee_schedule, get_assessment_criteria now LEAK-confirmed (probe data added); article/quiz helpers LEAK-suspected |
| L4 missing items | §4: create_custom_permissions, student_role_desk_access, create_guardian_role, desk_access values, patch order |
| L5 redaction | probe v2 redact() scrubs names, emails, phones in all formats and in paths; evidence regenerated, old unredacted files deleted; no password in any file (random per bench) |
| L6 add_activity | row utils.py:187 OK-low (own student only, crashes); dropped from §6 |
| L7 repeatability | probe docstring and leaks.md header give migrate + `bench use` + serve; apply_leave write proven in both states with unique dates and DB rows |
| L8 print view | probe v2 calls /printview for both families; §5 row; in 1.3b red tests |

Evidence (outside the repo): ~/edu-logs/1.3a-{leaks.md, probe-v2.py, report-v2.py, results-*-v2.json, writes-*-v2.json, ids-v2.json, live-checks-v2.txt, docperm-dump-v2.log, serve-v2.log, fix-setup-v2.log}.
