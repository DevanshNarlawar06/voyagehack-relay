# Slack app (PRD 16.2)

Relay's Slack app runs in Socket Mode, so the demo needs no public URL. It does these things:

- **DMs** go through the same intake path as web chat (`relay/api/chat.py`), so the answers and
  routing are the same as on the web, and only masked copies are stored. "I want to resign" starts
  the exit workflow for the signed-in employee; the manager then has to accept it on the website.
- **Approval cards.** Every open human task gets one Block Kit card. It shows the title, the
  exception analyst's three lines, the key facts, the policy rule and one button per option. A task
  assigned to a named person who is on Slack goes to them as a DM; any other task goes to its role's
  channel (`#hr-ops`, `#it-fulfilment`, `#admin-fulfilment`, `#finance-ops`, `#approvals`). Each
  card is posted once; `slack_posts` remembers which. A click is decided as the Relay user mapped
  from the Slack id (`users.slack_user_id`), with every check the console applies. Reject, override,
  or going against the analyst's suggestion opens a modal that asks for a reason.
- **SLA reminders in team channels.** When a step's SLA reminder fires (a laptop order, an access
  card, a joiner who has not uploaded), the reminder is posted to the team's channel, for example
  `#it-fulfilment` for IT. It is read from the audit log after the engine commits, so Slack never
  holds the engine up, and `slack_notices` makes sure each reminder is posted once. Escalations
  open a task, so they arrive as an approval card in the same channel.
- **Chasing.** Choosing "chase" on an overdue step messages whoever it waits on: the named person as
  a DM, otherwise their role's channel, or the joiner or leaver if they are on Slack. When Relay
  can't reach them, `#hr-ops` is asked to contact them directly. Nothing is sent if the step was
  done in the meantime. Applicants are never chased.
- **Manager digest.** `relay slack --digest` sends each manager on Slack a templated summary of
  their joiners' onboarding progress. Schedule it daily with cron or a CI job.

In a DM, `inbox`, `help`, `confidential: ...` and `disconnect` work as they do in the
[other chat apps](chat-apps.md). Routine cards use the same plain wording. Decisions about
hiring, employment, pay and personal data, and confidential reports, show only as a notice with a
link to the website.

## Set it up (issue #21)

1. Create the app from `deploy/slack-manifest.yaml` (Create an app > From a manifest).
2. Generate an app-level token with `connections:write` and install the app to the workspace.
3. Put `SLACK_BOT_TOKEN` and `SLACK_APP_TOKEN` in `.env` (never commit them).
4. Have each person connect their own account: **Chat apps** in the console gives them a code to send
   to the Relay app ([chat-apps.md](chat-apps.md)). The seed gives managers `UTBO…` placeholders,
   which this replaces.
5. Run a worker and the app side by side:

```bash
relay worker
relay slack
```

A Slack id that maps to no Relay user gets a polite refusal and can do nothing.
