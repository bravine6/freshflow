# FreshFlow — Fresh-Food Replenishment

A forecasting and ordering prototype built against Steps 1-7 of the
Fresh-Food Replenishment project (business case through interaction design),
for Bravine Cheruiyot. Backend: FastAPI + PostgreSQL. Frontend: React +
Vite + Tailwind, built from the Step 7 Stitch design system. ML:
scikit-learn baselines, LightGBM, NHITS (PyTorch Lightning), on the public
FreshRetailNet-50K dataset (CC BY 4.0, Dingdong-Inc).

**Release boundary:** no retailer has been recruited, so operational
ordering (R1) is structurally blocked throughout -- real code, zero rows,
by design. Only the public-data research release (R0) has real content.
See `docs/OPERATING_INSTRUCTIONS.md` for what that means screen by screen.

## Quick start

For **localhost staging on Windows**, use the existing virtual environment and follow
[the localhost runbook](docs/RUNBOOK.md). After backup: run
`scripts/local_staging.py setup`, `migrate`, `build`, `check`, then `serve` with
`.venv\Scripts\python.exe`. Open **http://localhost:8000**. Staging uses an individual
login and a separate import worker; no external hosting is required. R1 remains blocked.

The development commands below retain the disclosed demo identity selector.

```bash
sudo -u postgres bash scripts/bootstrap_db.sh   # idempotent
.venv/bin/pip install --break-system-packages -r requirements.lock.txt
cp .env.example .env   # fill in what bootstrap_db.sh printed
.venv/bin/alembic -c backend/alembic.ini upgrade head
.venv/bin/python scripts/seed_dev_identity.py
cd frontend && npm install && cd ..

.venv/bin/uvicorn app.main:app --reload --app-dir backend --port 8000  # terminal 1
cd frontend && npm run dev                                              # terminal 2
```

### Windows (PowerShell)

Use **Python 3.13 exactly**: newer versions (3.14, 3.15) have no Windows build of `ray`, a
dependency of NHITS, so the install fails. Check with `.venv\Scripts\python.exe --version`.

The bash script doesn't run in PowerShell; use the equivalent SQL file, and
the venv's `Scripts\` folder instead of `bin/`:

```powershell
& "C:\Program Files\PostgreSQL\16\bin\psql.exe" -U postgres -v owner_pw=CHOOSE_ONE -v app_pw=CHOOSE_ANOTHER -f scripts\bootstrap_db.sql
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
Copy-Item .env.example .env   # put the two passwords you chose into it
.venv\Scripts\alembic.exe -c backend\alembic.ini upgrade head
.venv\Scripts\python.exe scripts\seed_dev_identity.py
cd frontend; npm install; cd ..

.venv\Scripts\uvicorn.exe app.main:app --reload --app-dir backend --port 8000  # terminal 1
cd frontend; npm run dev                                                       # terminal 2
```

Full instructions, every command (ingestion, training, each test suite),
and the complete list of known gaps are in
**[`docs/OPERATING_INSTRUCTIONS.md`](docs/OPERATING_INSTRUCTIONS.md)**.
Staging, backups, monitoring, rollback and the pilot plan are in
**[`docs/RUNBOOK.md`](docs/RUNBOOK.md)**; changes per release in
[`CHANGELOG.md`](CHANGELOG.md).

## Known gaps (see OPERATING_INSTRUCTIONS.md for the full list)

Training (M-01..M-04, track S) runs on the real public dataset: the first real
run (111 series, 598 in-stock final-test days) is described in the Step 8 report.
Training makes a candidate; `scripts/promote_run.py` publishes it after review.
Track A is not trained (its target needs hourly sales, which are not mapped).

Everything else -- schema, RLS tenant isolation, the importer, the ordering-
policy math, the review/approval/export/receiving/waste workflow, the
frontend -- is real and tested (208 passing tests across three suites).
Operational ordering is implemented but unreachable end-to-end because no
retailer has been recruited (not because of a feature flag).
