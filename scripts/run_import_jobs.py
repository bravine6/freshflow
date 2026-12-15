#!/usr/bin/env python3
"""Run durable R0 import jobs; no automatic retraining or model promotion."""
import argparse
import json
import logging
import os
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", default=".env.staging")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=int, default=60)
    args = parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv(ROOT / args.env_file, override=True)
    from app.services.import_jobs import run_pending
    org = os.environ.get("FRESHFLOW_ORGANISATION_ID")
    if not org:
        org = json.loads((ROOT / "data/manifests/bootstrap_identity.json").read_text())["organisation_id"]
    log_dir = ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, handlers=[logging.StreamHandler(), logging.FileHandler(log_dir / "worker.log")],
                        format="%(asctime)s %(levelname)s %(message)s")
    while True:
        results = run_pending(uuid.UUID(org))
        for job_id, status in results:
            logging.info("job=%s status=%s", job_id, status)
        if args.once:
            return int(any(status == "failed" for _, status in results))
        time.sleep(max(1, args.interval))


if __name__ == "__main__":
    raise SystemExit(main())
