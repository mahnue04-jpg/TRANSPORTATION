"""Parse Render cron log exports for WR_HOSTED_ACCEPTANCE_EVIDENCE_V1 lines.

This harness does NOT call the Render API and does NOT require RENDER_API_KEY.
ChatGPT (or an owner) with authorized Render access exports cron logs; this
script validates sanitized evidence offline.

Usage:
  PYTHONPATH=. python scripts/nova_work_hosted_staging_acceptance.py \\
    --log-file /path/to/cron-14z.log --log-file /path/to/cron-16z.log

  # or stdin
  cat cron.log | PYTHONPATH=. python scripts/nova_work_hosted_staging_acceptance.py
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

EVIDENCE_TYPE = "WR_HOSTED_ACCEPTANCE_EVIDENCE_V1"
REQUIRED_TOP = (
    "deployed_git_commit",
    "scheduler_execution_period",
    "database_identity",
    "persistent_execution_records",
    "federal_discovery",
    "source_discovery_counts",
    "mandatory_qualification_results",
    "historical_opportunity_requalification",
    "duplicate_prevention",
    "enterprise_connection_status",
    "external_submission",
)


def extract_evidence_lines(text: str) -> list[dict]:
    found: list[dict] = []
    for raw in text.splitlines():
        line = raw.strip()
        if EVIDENCE_TYPE not in line:
            continue
        # Prefer full-line JSON; otherwise locate the first object.
        candidates = [line]
        start = line.find("{")
        if start > 0:
            candidates.append(line[start:])
        for candidate in candidates:
            try:
                payload = json.loads(candidate)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict) and payload.get("evidence_type") == EVIDENCE_TYPE:
                found.append(payload)
                break
    return found


def validate_evidence(rows: list[dict]) -> dict:
    periods = []
    missing = []
    for idx, row in enumerate(rows, start=1):
        absent = [key for key in REQUIRED_TOP if key not in row]
        if absent:
            missing.append({"index": idx, "missing_keys": absent})
        periods.append(row.get("scheduler_execution_period"))
        external = row.get("external_submission") or {}
        if external.get("enabled") is True or external.get("env_nova_v3_external_submission_enabled") is True:
            missing.append({"index": idx, "missing_keys": ["external_submission_must_remain_false"]})
    unique_periods = [p for p in dict.fromkeys(periods) if p]
    return {
        "evidence_lines": len(rows),
        "unique_scheduler_periods": unique_periods,
        "independent_periods_observed": len(unique_periods),
        "schema_issues": missing,
        "external_submission_disabled": all(
            not (row.get("external_submission") or {}).get("enabled")
            and not (row.get("external_submission") or {}).get("env_nova_v3_external_submission_enabled")
            for row in rows
        ) if rows else False,
        "federal_discovery_summaries": [
            {
                "period": row.get("scheduler_execution_period"),
                "http_status": (row.get("federal_discovery") or {}).get("http_status"),
                "failure_class": (row.get("federal_discovery") or {}).get("failure_class"),
                "result_count": (row.get("federal_discovery") or {}).get("result_count"),
            }
            for row in rows
        ],
        "deployed_commits": list(dict.fromkeys(
            row.get("deployed_git_commit") for row in rows if row.get("deployed_git_commit")
        )),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--log-file",
        action="append",
        default=[],
        help="Path to a Render cron log export (repeatable)",
    )
    parser.add_argument(
        "--out",
        default="",
        help="Optional path for JSON acceptance report",
    )
    args = parser.parse_args(argv)

    chunks: list[str] = []
    if args.log_file:
        for path in args.log_file:
            chunks.append(Path(path).read_text(encoding="utf-8", errors="replace"))
    else:
        chunks.append(sys.stdin.read())

    rows: list[dict] = []
    for chunk in chunks:
        rows.extend(extract_evidence_lines(chunk))

    report = {
        "status": "INCOMPLETE",
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "evidence_type": EVIDENCE_TYPE,
        "requires_render_api_key": False,
        "external_submission_allowed": False,
        "production_release_authorized": False,
        "validation": validate_evidence(rows),
        "evidence": rows,
        "notes": [
            "Export cron logs from Render for crn-dca5uqek1f9s738t13p0 after deploying the evidence emitter commit.",
            "Two independent scheduler_execution_period values are required for hosted acceptance.",
            "Keep PostgreSQL private; do not paste connection strings.",
        ],
    }
    validation = report["validation"]
    if (
        validation["independent_periods_observed"] >= 2
        and not validation["schema_issues"]
        and validation["external_submission_disabled"]
    ):
        report["status"] = "HOSTED_LOG_EVIDENCE_ACCEPTED"
    elif rows:
        report["status"] = "PARTIAL"
    else:
        report["status"] = "NO_EVIDENCE_LINES_FOUND"

    text = json.dumps(report, indent=2, sort_keys=True)
    if args.out:
        Path(args.out).write_text(text)
    print(text)
    return 0 if report["status"] == "HOSTED_LOG_EVIDENCE_ACCEPTED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
