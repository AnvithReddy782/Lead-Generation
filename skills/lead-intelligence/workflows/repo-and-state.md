# Workflow: Lead Repository and State

Every research job reads from and writes to one persistent repository, so companies are never researched twice, opt-outs are never lost, and a job can be resumed in a later session. All commands are `python <skill-folder>/scripts/lead_repo.py ...`. Standard library only; no paid service.

Data folder: `data_dir` in `SKILL.md` (default `~/lead-intelligence-data`). It holds `leads-master.json`, `suppression.json`, `events.jsonl`, `jobs/`, `briefs/`, `reports/` and `backups/`. Do not edit these files by hand; use the commands so rules and history are kept.

## Every job follows this sequence

| # | Step | Command |
|---|---|---|
| 0 | First use only | `lead_repo.py init` |
| 1 | Start or resume | `job list`, then `job resume <name>` if the request continues earlier work; otherwise `job start <name> --brief "<filters>" --country C --city C --industry I --size small --count N --sources "a.com,b.com"` (name like `dubai-clinics-2026-12`; give only the targets the user set). Scheduled run: `brief start <brief>`, which creates the job only when a run is due (see `workflows/scheduled-runs.md`) |
| 2 | Intake | `job step <name> intake done` |
| 3 | Search plan | Show the plan to the user, `job step <name> search_plan_approved awaiting_approval`. Mark it `done` **only after the user approves**; the script refuses later steps until then. |
| 4 | Discovery | Collect candidates (name, website, city) into a JSON list. |
| 5 | **Repo check** | `check candidates.json --out check.json`. Research only `new` candidates and only the listed stale fields of `known_stale` ones. Drop `suppressed` and `known_disqualified` (report them). `no_key` candidates need a website or name + city before going further. |
| 6 | Research, enrichment, scoring | As in the other workflows. Update `job step` as each step starts and finishes. For every source the user asked for, record the outcome: `job source <name> <site> used\|blocked\|no_results --note "..."`. |
| 7 | Build and check records | Write one short notes object per company (format: `build_record.py --example`), then `build_record.py notes.json --out leads.json --size <band>`. It numbers sources, scores data confidence and company size, weights signals, sets tier and status, and validates; fix every `FIX:` line and rerun. Then `validate_leads.py leads.json --hints` for upgrade tips. |
| 8 | **Merge** | `merge leads.json --job <name>`. New leads get the next `LEAD-#####` id; known leads are updated. Records with validation errors are rejected (fix them; `--force` only if the user says so). |
| 9 | Deliver | `merge` writes this session's report: `reports/<job>.html` (filterable, holds only this session's leads, so it can be shared without the rest of the list) and `reports/<job>.csv`, and refreshes `reports/dashboard.html` (all leads). Give the user the session files and the merge summary, then `job step <name> delivered done`. |

If a step cannot continue (site blocked, spend limit, missing input), set it to `blocked` with a `--note` and tell the user.

## What merge protects

- **Identity:** a stored lead keeps its `lead_id`. Its `dedupe_key` changes only once: from `name|city` to the domain when a website is found.
- **Notes stay:** saved notes, including those applied from the dashboard, are never replaced. New research notes are added below with the date.
- **Found details stay:** an email, phone or company detail that new research did not find again is kept, with its earlier check. New research replaces a value only when it found one.
- **Opt-outs are permanent:** a contact marked `opted_out` or `do_not_contact` stays that way, whatever new research says. Suppressed leads are skipped entirely.
- **Official values win:** if a stored email/phone came from an official page and the new value comes from a weaker source, the stored value stays and the new one is kept under `alternatives`.
- **Reviews stay:** an outreach approval or rejection, a completed suppression check and a contact's `permitted` are not reset by a re-run that left them `not_reviewed`.
- **Status rules:** status changes must follow the allowed transitions in `references/vocabulary.md`. An illegal change is refused and the old status kept, with a note.
- **History:** old scores go to `score_history`; every change is written to `events.jsonl`; the master list is backed up before each write (last 20 kept).
- **Safety:** writes are atomic and the folder is locked during a write, so two runs cannot corrupt it.

## State changes outside a research run

- Change a status: `status LEAD-00012 qualified --note "authority confirmed by phone"`.
- Someone opts out: `suppress --email person@company.com --reason "replied asking not to be contacted"` (or `--domain`, `--phone`). This marks matching contacts `do_not_contact` and, for a domain, the lead `suppressed`. A phone opt-out covers the number in any format (`04 ...`, `00971 4 ...`, `+971 4 ...`). A domain opt-out also covers every email address at that domain; shared mail services such as gmail.com are refused, use `--email`. Do this immediately when an opt-out appears in a debrief or reply.
- Removing a suppression: only when the user explicitly instructs it, with a reason: `unsuppress --domain company.com --reason "..."`. Leads go to `needs_human_review`; contact-level opt-outs stay.

## Other useful commands

- `apply FILE` – apply a `lead-changes-*.json` the user exported from the dashboard (status moves, notes, follow-up dates). Each status move is re-checked against the rules above; an approval to contact also carries the user's checklist, which is refused if a chosen contact has opted out, is blocked or has changed; rejected changes are listed with the reason and shown on the dashboard. Running it twice is safe. A file from another data folder's dashboard is refused unless `--force`. When the user says "apply my dashboard changes", find the newest `lead-changes-*.json` in their Downloads folder, run `apply` on it and report the summary.
- `report [--job NAME]` – rebuild the dashboard (and one session's report) on demand; it also rebuilds after `merge`, `status` and `suppress`.
- `job set <name> --city ...` – change targets mid-job when the user narrows or widens the area.
- `stats` – counts by tier and status, open jobs.
- `list --tier A,B` / `list --status research_queue`.
- `stale` – leads whose data is past `freshness_months`; offer a refresh job.
- `show LEAD-00012` or `show --domain company.com`.
- `export --out leads.csv [--tier A,B] [--outreach-ready]` – suppressed leads are always excluded; `--outreach-ready` keeps only approved leads and permitted contacts.

## Edge cases

- **Same company, different domains** (regional sites, rebrand): keep one record; note the other domain in `notes`. If unsure, keep both and flag `needs_human_review`.
- **Branches:** one lead per sales target. A branch handled separately gets its own lead with `parent_lead_id` set.
- **No website:** the key becomes `normalized name|city`. Names in Arabic and other scripts work. The same name in the same city is treated as the same company when either record has no website, so finding the website later updates the lead instead of adding a second one. If several saved leads could match, nothing is joined and the output says `check for a duplicate`: resolve it with the user.
- **User imports a CRM/Excel list:** convert it to records, `check`, then `merge` with `--job import-<date>`; existing customers can be added to `exclusions` or suppressed with the reason "existing customer".
- **Repository missing or moved:** run `init` (it never overwrites existing files) or point `--data` at the right folder.
