"""Offline simulator for the new-hire intake workflow.

It follows the same steps as n8n/new_hire_intake.json without calling
any real HRIS, Jira, email, or Slack account.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW_PATH = ROOT / "n8n" / "new_hire_intake.json"
DATA = ROOT / "data" / "fake_intake_submissions.csv"
DEFAULT_OUTPUT = ROOT / "output"

REQUIRED = ("first_name", "last_name", "personal_email", "start_date", "department", "title")


def load_workflow(path: Path = WORKFLOW_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def validate_workflow(workflow: dict) -> list[str]:
    """Structural checks so the JSON is actually import-shaped, not just a sketch."""
    errors: list[str] = []
    if not workflow.get("name"):
        errors.append("Workflow is missing a name.")
    nodes = workflow.get("nodes") or []
    if not nodes:
        errors.append("Workflow has no nodes.")
    names = [n.get("name") for n in nodes]
    if len(names) != len(set(names)):
        errors.append("Duplicate node names.")
    for node in nodes:
        for key in ("id", "name", "type", "typeVersion", "position", "parameters"):
            if key not in node:
                errors.append(f"Node {node.get('name')!r} is missing {key}.")
        creds = (node.get("credentials") or {})
        for bucket, meta in creds.items():
            if isinstance(meta, dict) and "PLACEHOLDER" not in str(meta.get("id", "")):
                errors.append(f"Node {node.get('name')!r} has a non-placeholder credential id.")

    connections = workflow.get("connections") or {}
    node_names = set(names)
    mentioned = set()
    for src, payload in connections.items():
        if src not in node_names:
            errors.append(f"Connection source {src!r} is not a node.")
        for branch in payload.get("main") or []:
            for link in branch:
                target = link.get("node")
                mentioned.add(target)
                if target not in node_names:
                    errors.append(f"Connection target {target!r} is not a node.")

    # Every non-sticky, non-trigger node should be reachable.
    sticky = {n["name"] for n in nodes if n.get("type") == "n8n-nodes-base.stickyNote"}
    triggers = {n["name"] for n in nodes if n.get("type") == "n8n-nodes-base.webhook"}
    for name in node_names - sticky - triggers:
        if name not in mentioned:
            errors.append(f"Node {name!r} is never targeted by a connection.")
    return errors


def truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "y"}


def read_submissions(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return [
            {k: (v or "").strip() for k, v in row.items()}
            for row in csv.DictReader(handle)
            if any((v or "").strip() for v in row.values())
        ]


def employee_id_for(row: dict) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", f"{row['first_name']}-{row['last_name']}".lower()).strip("-")
    return f"EMP-{slug[:20].upper()}"


def run_one(row: dict, as_of: date) -> dict:
    """Return a run record with artifacts and a terminal reason."""
    record = {
        "input": row,
        "as_of": as_of.isoformat(),
        "ok": False,
        "reason": "",
        "employee_id": "",
        "artifacts": [],
    }
    missing = [f for f in REQUIRED if not row.get(f)]
    if missing:
        record["reason"] = "validation_failed"
        record["artifacts"].append(
            _artifact("ops_email", "people-ops@fake-cedar.example",
                      "Intake form incomplete — needs a human",
                      f"Missing fields: {', '.join(missing)}.")
        )
        return record

    if truthy(row.get("force_hris_error")):
        record["reason"] = "hris_failed"
        record["artifacts"].append(
            _artifact("hris_request", "https://api.fake-cedar.example/hris/employees",
                      "POST employee (dry run — not sent)", json.dumps(_hris_payload(row), indent=2))
        )
        record["artifacts"].append(
            _artifact("ops_email", "people-ops@fake-cedar.example",
                      f"HRIS create failed for {row['first_name']} {row['last_name']}",
                      "Simulated HRIS error. Do not retry automatically without checking for a duplicate.")
        )
        return record

    employee_id = row.get("employee_id") or employee_id_for(row)
    record["employee_id"] = employee_id
    record["artifacts"].append(
        _artifact("hris_request", "https://api.fake-cedar.example/hris/employees",
                  f"POST employee {employee_id} (dry run — not sent)",
                  json.dumps({**_hris_payload(row), "employee_id": employee_id}, indent=2))
    )
    record["artifacts"].append(
        _artifact("it_ticket", "https://api.fake-cedar.example/jira/issue",
                  f"New hire provisioning — {row['first_name']} {row['last_name']} ({employee_id})",
                  f"Start date: {row['start_date']}\nDepartment: {row['department']}\nTitle: {row['title']}\n"
                  f"Arrangement: {row.get('work_arrangement')}\nLaptop needed: {row.get('laptop_needed')}")
    )
    if truthy(row.get("laptop_needed")):
        record["artifacts"].append(
            _artifact("device_ticket", "https://api.fake-cedar.example/jira/issue",
                      f"Laptop + MDM — {row['first_name']} {row['last_name']}",
                      f"Enroll in MDM / Apple Business Manager and ship or stage before {row['start_date']}.")
        )
    record["artifacts"].append(
        _artifact("welcome_email", row["personal_email"],
                  f"Welcome — your first day is {row['start_date']}",
                  f"Hi {row['first_name']},\n\nWe received your intake form and opened your onboarding "
                  f"profile ({employee_id}). Your start date is {row['start_date']}. "
                  f"You will get a more detailed first-day note later this week.\n\n"
                  "DRAFT / demo. Not sent.")
    )
    record["artifacts"].append(
        _artifact("slack", "#people-ops-onboarding",
                  "New hire intake complete",
                  f"{row['first_name']} {row['last_name']} starts {row['start_date']} as {row['title']} "
                  f"({row['department']}). HRIS id: {employee_id}. Manager: {row.get('manager_email') or 'TBD'}.")
    )
    record["ok"] = True
    record["reason"] = "success"
    return record


def _hris_payload(row: dict) -> dict:
    return {
        "first_name": row.get("first_name"),
        "last_name": row.get("last_name"),
        "personal_email": row.get("personal_email"),
        "start_date": row.get("start_date"),
        "department": row.get("department"),
        "title": row.get("title"),
        "employment_type": row.get("employment_type") or "full_time",
        "work_arrangement": row.get("work_arrangement") or "office",
        "location": row.get("location"),
        "manager_email": row.get("manager_email"),
        "laptop_needed": truthy(row.get("laptop_needed")),
        "source": "intake_form",
    }


def _artifact(kind: str, target: str, title: str, body: str) -> dict:
    return {"kind": kind, "target": target, "title": title, "body": body, "sent": False}


def write_outputs(runs: list[dict], output: Path) -> Path:
    output.mkdir(parents=True, exist_ok=True)
    (output / "README.txt").write_text(
        "SYNTHETIC DEMO. Artifacts below were not sent to any real system, inbox, or Slack workspace.\n",
        encoding="utf-8",
    )
    lines = [
        "# Intake simulation results",
        "",
        "_Dry run. Nothing was posted to an HRIS, ticket queue, inbox, or Slack workspace._",
        "",
        f"{len(runs)} submission(s). {sum(1 for r in runs if r['ok'])} succeeded, "
        f"{sum(1 for r in runs if not r['ok'])} stopped for a human.",
        "",
        "| Name | Start | Result | Employee ID | Artifacts |",
        "| --- | --- | --- | --- | --- |",
    ]
    for run in runs:
        row = run["input"]
        name = f"{row.get('first_name', '')} {row.get('last_name', '')}".strip() or "(incomplete)"
        lines.append(
            f"| {name} | {row.get('start_date') or '—'} | {run['reason']} | "
            f"{run['employee_id'] or '—'} | {len(run['artifacts'])} |"
        )
        slug = (run["employee_id"] or name or "unknown").lower().replace(" ", "-")
        person_dir = output / re.sub(r"[^a-z0-9\-]+", "-", slug)
        person_dir.mkdir(parents=True, exist_ok=True)
        (person_dir / "result.json").write_text(json.dumps(run, indent=2), encoding="utf-8")
        for i, art in enumerate(run["artifacts"], start=1):
            (person_dir / f"{i:02d}_{art['kind']}.txt").write_text(
                f"To: {art['target']}\nSubject: {art['title']}\nSent: no\n\n{art['body']}\n",
                encoding="utf-8",
            )
    lines.append("")
    (output / "simulation_report.md").write_text("\n".join(lines), encoding="utf-8")
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Dry-run the new-hire intake workflow against fake form rows.")
    parser.add_argument("--input", type=Path, default=DATA)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--as-of", default="2026-01-05")
    parser.add_argument("--check-workflow", action="store_true", help="Only validate the n8n JSON.")
    args = parser.parse_args(argv)

    workflow = load_workflow()
    errors = validate_workflow(workflow)
    if errors:
        print("Workflow JSON failed validation:")
        for err in errors:
            print(f"  - {err}")
        return 1
    if args.check_workflow:
        print(f"Workflow OK: {workflow['name']} ({len(workflow['nodes'])} nodes).")
        return 0

    as_of = datetime.strptime(args.as_of, "%Y-%m-%d").date()
    rows = read_submissions(args.input)
    runs = [run_one(row, as_of) for row in rows]
    write_outputs(runs, args.output)
    print(f"Validated n8n JSON ({len(workflow['nodes'])} nodes).")
    print(f"Simulated {len(runs)} intake(s) as of {as_of.isoformat()} (dry run, nothing sent).")
    for run in runs:
        row = run["input"]
        print(f"  - {row.get('first_name', '?')} {row.get('last_name', '?')}: {run['reason']}")
    print(f"Wrote {args.output / 'simulation_report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
