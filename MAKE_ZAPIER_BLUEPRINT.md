# Make and Zapier equivalent

I built the runnable version as an n8n workflow because the JSON is easy to inspect in git. The same intake path can be built in Make or Zapier. This is a blueprint, not an export — I have not published a Make scenario or a Zap, and the sample people are fake.

All modules below should start in a dry-run or "skip sending" state. The URLs are placeholders (`api.fake-cedar.example`).

## Shared path

1. **Trigger** — a form submission (Typeform, Google Form, or a native form). Required fields: first name, last name, personal email, start date, department, title. Optional: employment type, office / hybrid / remote, location, manager email, laptop needed.
2. **Validate** — stop if a required field is empty. Notify People ops and do not create a profile.
3. **Create the HRIS profile** — HTTP POST to the HRIS (Rippling or similar). Save the employee id. If the call fails, notify People ops and stop. Do not auto-retry blindly; a retry can create a duplicate.
4. **Open an IT provisioning ticket** — HTTP POST to Jira / the helpdesk, including start date, department, and whether a laptop is needed.
5. **Path: laptop needed** — if yes, open a second ticket for MDM / Apple Business Manager enrollment and shipping.
6. **Send the welcome email** — to the personal inbox, marked clearly as a first-day logistics note.
7. **Post a Slack message** — to a private people-ops channel, not #general. Include the manager.
8. **Respond to the form** — a short "we received this" confirmation.

## Make (Integromat)

Suggested modules, in order:

| Step | Module | Notes |
| --- | --- | --- |
| 1 | **Webhooks → Custom webhook** or **Google Forms / Typeform** | Store the payload as-is for the run log. |
| 2 | **Router** with a filter: required fields exist | Fallback route sends an email (Email or Gmail) to People ops and a webhook response. |
| 3 | **HTTP → Make a request** | `POST https://api.fake-cedar.example/hris/employees`. Use a connection with a header token. Map the employee id from the response. |
| 4 | **Router** on HTTP status | 2xx continues. Anything else emails People ops and stops. |
| 5 | **HTTP → Make a request** | Jira / helpdesk issue for general provisioning. |
| 6 | **Router** | `laptop_needed` is true → second HTTP request for the MDM ticket. False → skip. |
| 7 | **Email or Gmail → Send an email** | Welcome note to `personal_email`. |
| 8 | **Slack → Create a message** | Private `#people-ops-onboarding` channel. |
| 9 | **Webhooks → Webhook response** | `{ ok: true, employee_id }`. |

Turn on Make's error handler (the little bolt on each module) so a timeout on the HRIS call takes the same failure route as a 500. Keep scenario scheduling off until the mapping has been reviewed with a fake payload.

## Zapier

Suggested Zap, with Paths:

| Step | Action | Notes |
| --- | --- | --- |
| 1 | **Catch Hook** or **Google Forms → New response** | Catch Hook is closer to the n8n webhook. |
| 2 | **Filter** | Only continue if the required fields are present. Add a second Zap, or a Path, that emails People ops when the filter would have stopped the run. |
| 3 | **Webhooks by Zapier → POST** | HRIS create. |
| 4 | **Paths by Zapier** | Path A: status is 200/201. Path B: everything else → Gmail to People ops, then Stop. |
| 5 | **Webhooks by Zapier → POST** | IT ticket. |
| 6 | **Paths by Zapier** | Path "Laptop" when `laptop_needed` is true → second POST. Path "No laptop" is a no-op. |
| 7 | **Gmail → Send email** | Welcome note. |
| 8 | **Slack → Send channel message** | Private people-ops channel. |

Zapier will retry failed HTTP steps by default. Turn that off for the HRIS POST, or you will get duplicate employees. If you need a retry, make the HRIS call idempotent (upsert on personal email) before you ever turn retries on.

## What I would not automate on day one

- Messages into a company-wide channel
- Equity grants or payroll changes
- Account deletion or access revocation
- Anything that runs without a person looking at the first ten live submissions
