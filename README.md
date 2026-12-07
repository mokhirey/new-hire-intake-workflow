# New-hire intake workflow

An importable n8n workflow that takes a new-hire intake form and opens the next three things I always have to do: an HRIS profile, an IT ticket (and a laptop / MDM ticket when needed), and a welcome email, plus a Slack note to People ops and the manager.

A Make / Zapier blueprint for the same path lives in `MAKE_ZAPIER_BLUEPRINT.md`. A Python simulator runs the path offline against fake form submissions, so you can see the artifacts without standing up n8n or giving anyone API keys.

This is a portfolio design you can import and walk through with sample data. It is not pointed at a live HRIS.

## Problem

Intake is a handoff: a form says someone is coming, and then People, IT, and the manager each need a kick. When that handoff is a person forwarding an email, a laptop ships late or a welcome note never goes out. I wanted a workflow I could import, read in git, and walk through with sample data before anyone pointed it at a real HRIS.

## What it does

- `n8n/new_hire_intake.json` — a workflow you can import into n8n. Credentials and URLs are placeholders (`api.fake-cedar.example`). It will not run against a real system until you replace those and add your own auth.
- `MAKE_ZAPIER_BLUEPRINT.md` — the same path described in Make modules and Zapier steps, including the one Zapier footgun I care about (default HTTP retries can create a second employee).
- `simulator/workflow.py` — a dry run that reads `data/fake_intake_submissions.csv` and writes the HRIS payloads, tickets, and message drafts to disk. Nothing is sent.

Required fields: first name, last name, personal email, start date, department, title. The HRIS failure path stops before tickets or mail, so a bad POST does not leave a half-provisioned person.

## How to run

### Local simulator (no n8n required)

Python 3.11+, no third-party packages.

```bash
cd new-hire-intake-workflow

python3 simulator/workflow.py

# Validate the JSON only
python3 simulator/workflow.py --check-workflow

python3 -m unittest discover -s tests -v
```

Open `output/simulation_report.md`, then any of the per-person folders. Every artifact is marked `Sent: no`.

### Import into n8n

1. In n8n: **Workflows → Import from File** and choose `n8n/new_hire_intake.json`.
2. Replace the placeholder credentials (SMTP, HRIS header auth, Jira, Slack) and the `api.fake-cedar.example` URLs.
3. Leave the workflow **inactive** until you have posted a fake payload at the webhook and read the output.
4. Do not point it at a live system on the first try.

## Result

I ran the simulator against six fake intake rows. This is what it actually did:

- Priya Shah, Sam Okonkwo, and Riley Nguyen follow the happy path (HRIS, IT ticket, laptop ticket, welcome email, Slack). All five artifacts are written to disk and marked as not sent
- Chris Alvarez has `laptop_needed=no`, so the MDM ticket is skipped and the rest of the path still runs
- Morgan Patel is missing a personal email, so validation fails and People ops gets a draft notice
- Avery Brooks is flagged `force_hris_error` (a demo switch, not a real form field) and stops after the HRIS attempt, with no IT ticket or welcome email

The n8n JSON also passes a structural check: every node is wired, and every credential id still contains `PLACEHOLDER`.
