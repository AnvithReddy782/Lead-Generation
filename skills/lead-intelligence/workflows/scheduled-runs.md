# Workflow: Scheduled Runs (standing briefs)

Use when the user wants lead research to repeat on its own, e.g. "every Monday find 10 more like this, Dubai only, and tell me". A scheduled run has nobody to approve a search plan, so the user approves one **standing brief** up front, and each run stays inside it.

## Setting it up (one conversation, three questions at most)

1. **Brief:** reuse the last job's brief and targets when the user says "like this"; otherwise ask what to find. Fill in: country, city (or "anywhere in <country>"), industry, how many per run, sources the user wants searched.
2. **When:** day and time in plain words ("Mondays 09:00"). Default weekly.
3. **How to be told:** whatever the client offers (app notification, a message in the chat, attached report). Default: notification plus the session report.

Show the brief back in one short block and save it only after the user says yes:

```
lead_repo.py brief save dubai-einvoicing --brief "Mid-size Dubai traders needing e-invoicing" \
  --country "United Arab Emirates" --city Dubai --industry "trading/distribution" --count 10 \
  --sources "zawya.com,wam.ae" --schedule "Mondays 09:00"
```

Then create the schedule with the client's own scheduler, with this prompt:

> Use the lead-intelligence skill to run standing brief `dubai-einvoicing`.

| Client | How to schedule |
|---|---|
| Claude desktop app | its scheduled-tasks feature (runs on this computer, so it can reach the data folder) |
| Claude Code CLI | `/loop` while a session is open; cloud `/schedule` only if the data folder is reachable from the cloud, otherwise use the OS scheduler |
| Any other agent | the OS scheduler (Windows Task Scheduler, cron, launchd) calling the agent's non-interactive mode with the prompt above |

If the client has no scheduler, give the user the OS-scheduler command to paste, and say that it runs only while the computer is on.

## Each scheduled run

1. `job start <brief>-<YYYY-MM-DD> --from-brief <brief>`: the brief counts as the approved plan.
2. **Refresh first:** `stale`; re-check stale fields of A and B leads.
3. **Find new leads** inside the brief's targets only, then the normal flow (`workflows/repo-and-state.md`): repo check, research, score, validate, `merge --job`.
4. Record each requested source with `job source` (`used`, `blocked`, `no_results`).
5. `merge` rebuilds the session report and dashboard. Tell the user: new A/B leads, leads that changed tier, blocked sources, and the path of `reports/<job>.html`. Attach the session CSV or HTML when the client can send files.

## Limits of an unattended run

- Never contact prospects, never draft-and-send, never change a lead to `approved_for_outreach`.
- No paid calls and no sources outside the brief. If the brief cannot be met (sources blocked, nothing new), finish, report it, and stop; never widen the brief alone.
- An opt-out seen in a run is still recorded with `suppress`.
- Change or stop a brief only when the user asks: `brief save` again overwrites it; deleting the schedule is done in the client's scheduler.
