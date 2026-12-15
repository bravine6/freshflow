"""Shared plumbing for the Step 9 validation scripts: repository/organisation lookup,
code-version stamp, and a result recorder that writes JSON + Markdown evidence.

Every check ends in exactly one of the four Step 9 states: Passed, Failed, Blocked
(cannot run: a precondition such as retailer data does not exist) or Not executed
(could run, but was not run here -- the reason is recorded).
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(REPO_ROOT))

STATES = ("Passed", "Failed", "Blocked", "Not executed")
BOOTSTRAP = REPO_ROOT / "data" / "manifests" / "bootstrap_identity.json"


def org_id() -> uuid.UUID:
    import os
    if os.environ.get("FRESHFLOW_ORGANISATION_ID"):
        return uuid.UUID(os.environ["FRESHFLOW_ORGANISATION_ID"])
    if not BOOTSTRAP.exists():
        sys.exit("No organisation bootstrapped yet. Run scripts/seed_dev_identity.py first.")
    return uuid.UUID(json.loads(BOOTSTRAP.read_text())["organisation_id"])


def code_version() -> dict:
    def git(*args: str) -> str | None:
        try:
            return subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=True).stdout.strip()
        except Exception:  # noqa: BLE001 - no git: say so rather than guess
            return None
    status = git("status", "--porcelain", "--untracked-files=no")
    return {"commit": git("rev-parse", "HEAD"), "uncommitted_changes": bool(status) if status is not None else None}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


@dataclass
class Check:
    id: str
    area: str
    name: str
    status: str
    expected: str
    observed: str
    evidence: dict = field(default_factory=dict)


@dataclass
class Report:
    kind: str
    started_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
    code: dict = field(default_factory=code_version)
    context: dict = field(default_factory=dict)
    checks: list[Check] = field(default_factory=list)
    tables: dict = field(default_factory=dict)

    def add(self, id: str, area: str, name: str, status: str, expected: str, observed: str, **evidence) -> Check:
        assert status in STATES, status
        c = Check(id, area, name, status, expected, observed, evidence)
        self.checks.append(c)
        mark = {"Passed": "PASS", "Failed": "FAIL", "Blocked": "BLOCKED", "Not executed": "NOT RUN"}[status]
        print(f"[{mark:7}] {id} {name}: {observed}")
        return c

    def write(self) -> Path:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        out = REPO_ROOT / "ml" / "artefacts" / "validation" / f"{self.kind}_{stamp}"
        out.mkdir(parents=True, exist_ok=True)
        (out / "report.json").write_text(json.dumps(asdict(self), indent=2, default=str) + "\n")
        lines = [f"# {self.kind} — {self.started_at}", "", f"Code: {self.code}", "", f"Context: {json.dumps(self.context, default=str)}", "",
                 "| ID | Area | Check | Status | Expected | Observed |", "| --- | --- | --- | --- | --- | --- |"]
        lines += [f"| {c.id} | {c.area} | {c.name} | {c.status} | {c.expected} | {c.observed} |" for c in self.checks]
        for name, rows in self.tables.items():
            if not rows:
                continue
            cols = list(rows[0].keys())
            lines += ["", f"## {name}", "", "| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
            lines += ["| " + " | ".join("" if r.get(c) is None else (f"{r[c]:.4f}" if isinstance(r[c], float) else str(r[c])) for c in cols) + " |" for r in rows]
        (out / "report.md").write_text("\n".join(lines) + "\n")
        counts = {s: sum(c.status == s for c in self.checks) for s in STATES}
        print(f"\n{counts}\nEvidence written to {out}")
        return out
