# Workflow: scheduled runs (standing briefs)

Use when the user wants lead research to repeat on its own, for example "every Monday at 9, find 10 more like this in Dubai and tell me". A scheduled run has nobody to approve a plan or answer a question, so the user approves one **standing brief** up front and every run stays inside it.

The schedule logic lives in `lead_repo.py`, not in any one app. Whatever starts the run (Claude, Codex, Antigravity, Cursor, Windows Task Scheduler, cron), the script decides whether a run is due, blocks double runs, catches up once after missed runs, and writes the digest. That is why the same brief works in every tool.

## 1. Set it up (one conversation)

Ask with the question box (see `SKILL.md`, Required intake), only for what is missing:

1. **What to find**: reuse the last search's brief and targets when the user says "like this"; otherwise what, where, size, how many per run, sources to use or skip.
2. **When**: options such as every Monday 09:00, weekdays 08:00, the 1st of each month. Times are the computer's local time.
3. **Which app should run it**: the one the user is in now (recommended), or the computer's own scheduler so it runs with the app closed.
4. **How to hear about it**: desktop notification, the summary in the run's own chat or inbox, the digest file. Default: all three.

Show the brief back in plain words, get a yes, then save it:

```
lead_repo.py brief save dubai-einvoicing --brief "Mid-size Dubai traders needing e-invoicing" \
  --country "United Arab Emirates" --city Dubai --industry "trading/distribution" --size mid --count 10 \
  --sources "zawya.com,wam.ae" --every weekly --day mon --time 09:00
```

`--every` is `daily`, `weekdays`, `weekly` (with `--day mon..sun`) or `monthly` (with `--day-of-month 1..28`).

Then print the setup for the user's tool and follow it:

```
lead_repo.py brief setup dubai-einvoicing --tool claude-desktop|claude-code|codex|antigravity|cursor|windows|cron|launchd|other
```

It prints the exact prompt to schedule, the timing in words and as cron, and the steps for that tool.

- If **you** can create the schedule (a scheduled-task, automation or `/automation` tool, or permission to run `schtasks`/`crontab`), create it with that prompt and timing, then tell the user where to see, pause or delete it.
- If you can't, give the user the printed steps to paste, in plain words.
- Never pick a cloud scheduler (Claude `/schedule`, Antigravity web, Cursor Automations) unless `data_dir` is in a place that cloud run can read and write. Otherwise each run starts with an empty lead folder and repeats old work. Say this plainly if the user asks for one.

Finish setup by telling the user, in plain words:
- when the first run happens (`brief list` shows it)
- what they will get after each run
- how to change it ("change my Dubai search to Tuesdays"), pause it, or stop it

## 2. Each scheduled run

The scheduled prompt starts you here. Nobody is watching: never use the question box or wait for an answer.

1. `brief start <name>`.
   - **Not due**, **already finished for this slot** or **paused**: say so in one line and stop. This is normal when a scheduler fires early or twice.
   - **Due**: it creates job `<name>-<date>` with the plan already approved.
   - **Already running**: continue that job with `job resume`.
2. **Refresh first**: run `stale`, then re-check the stale fields of Priority A and B leads.
3. **Find new leads** inside the brief's targets only, using the normal flow (`workflows/repo-and-state.md`): repository check, research, `build_record.py`, `check_email_domain.py --update`, `merge --job <job>`.
4. Record each requested source with `job source` (`used`, `blocked`, `no_results`).
5. `brief finish <name> --notify` (leave out `--notify` if the user didn't want notifications). If nothing new was found, use `brief finish <name> --force`. Finishing closes the run, rebuilds the reports, writes `reports/<name>-digest.md` (latest run on top, earlier runs below), sends the notification, and prints the summary.
6. End the run with that printed summary as your final message, unchanged apart from following `references/writing-style.md`. Where the app keeps it (chat, inbox, run history), that is the user's record. Attach the session report or CSV if the app can send files.

## 3. Changing, pausing, stopping

| The user says | Do |
|---|---|
| "Change it to Tuesdays" / "make it 20 a week" | `brief save` again with the new values (keeps its history), then update the timing in the app that runs it |
| "Pause it" / "start it again" | `brief pause <name>` / `brief resume <name>`. Runs missed while paused are skipped, not caught up |
| "Stop it" | `brief delete <name>` (a copy is kept in `backups/`), then remove the entry from the app or scheduler |
| "Run it now" | `brief start <name> --now`, then the normal run steps |
| "What has it found?" | `brief history <name>`, the digest file, and the dashboard filtered to that brief's sessions |

## 4. Rules for unattended runs

- Never contact prospects, never send a draft, never set `approved_for_outreach`.
- No paid calls and no sources outside the brief. If the brief can't be met (sources blocked, nothing new), finish with `--force`, report it, and stop. Never widen the brief alone.
- Record any opt-out you see with `suppress`, as in an attended run.
- Something that needs the user's decision (a conflict, a possible existing customer) goes in the summary under "Worth knowing", with the lead marked `needs_human_review`. Don't wait for an answer.
- If a run fails part-way, the next run resumes the same job. The script won't start a second job for the same slot.
