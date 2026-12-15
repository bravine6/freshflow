# Step 10 — localhost release status

Target: localhost only, confirmed by the owner. Candidate v0.10.1-rc1 incorporates
base commit 6dcae1ed97a1db8be00243d73628a5894bf3bd52. No hosting has been provisioned.

The R0 research application passed isolated PostgreSQL/Linux QA: 211 existing/added
Python tests, two additional interval-monitor regressions, 18 frontend tests, a frontend
build, 14 localhost/import/model/database recovery checks and a supervised startup/
shutdown smoke check. The monitoring command completed with exit 0 in the QA research
workspace. Actual execution on the owner's Windows PC is **Not executed** here.

The drill began with zero sales/store/product/supplier/model/forecast rows, then
explicitly imported 200 genuine published records from each source file. A legacy-key
fault fixture used the four genuine disclosed records; repair removed four exact
duplicate copies without deleting forecasts. Two moving-average configurations were
used solely to exercise publication and rollback. They are not a fresh model-selection
study or evidence of retailer benefit. Database restore used a new database and checked
table counts, source hashes, totals and model-file integrity. The restored API served
the same earlier forecast identity and values. The working database was not overwritten.

Step 9 defect IDs/requirements are preserved in STEP10_DEFECT_STATUS.csv: ten fixes
verified in QA, two partial, three open. The physical-unit order assembler, receipt/
waste persistence, complete retailer CSV flow and governing model protocol still need
work. Duplicate-key repair on the owner's database needs execution and retest. The
legacy run's development rescore is labelled retrospective; it is not an independent
rolling-origin validation. Lost-demand validation remains Not executed.

R1 retailer operation and shadow pilot are **Blocked/Pending**. No retailer sessions,
procurement, measured savings, fill-rate improvement, waste reduction or operational
availability findings are claimed. The pilot CSV is a blank template. Duration and
thresholds await actual supplier cycles, usable observations, agreement and a named
daily decision/incident owner. Automatic supplier submission is outside this release.

Next release decision: use the candidate for localhost R0 research after the owner
backs up, migrates and passes the startup checks in RUNBOOK.md. Hold retailer ordering
until the unresolved data/model/workflow requirements and actual retailer gates pass.
