# Lead Intelligence — agent skill

An [Agent Skills](https://skills.sh/) skill for evidence-backed B2B lead research, qualification and sales conversations. It works in any coding agent that supports skills (Claude Code, Codex, Cursor, GitHub Copilot, Gemini CLI and others).

## Add it

```
npx skills add AnvithReddy782/Lead-Genaration
```

or only this skill:

```
npx skills add AnvithReddy782/Lead-Genaration@lead-intelligence
```

The `skills` CLI asks which agents to add it to and puts it in each one's skills folder. Update later with `npx skills update`. Then ask your agent for a lead task in plain words, e.g. "find 20 dental clinics in Dubai", or call it by name (`/lead-intelligence` in Claude Code).

Requires Python 3.8+ for the helper scripts (standard library only, no packages).

## What it does

| Area | Covers |
|---|---|
| Research | Discover companies by region and industry, account briefs, decision-makers, enrichment and verification |
| Quality | Three separate scores (fit, data confidence, buying signals), priority tiers A / B / research queue, evidence and source for every field, no padding, no guessed data |
| Repository | One master lead list, do-not-contact list, change history and resumable jobs, so nothing is researched twice and opt-outs are never lost |
| Sales | Call prep, message drafts for every stage and channel, call debriefs, deal reviews |
| Free mode (default) | No paid APIs; company websites, news, careers pages, public registers and your own data, plus a free email-domain check |
| Safety | Never sends messages, never scrapes LinkedIn or Google Maps, never bypasses CAPTCHAs, asks before any paid lookup, flags UAE / India privacy and telemarketing rules for review |

## Configure

No seller company is preset. In `skills/lead-intelligence/SKILL.md`, edit the **Active configuration** block: your company name, services, markets, target industries, exclusions, score thresholds, freshness windows, `data_mode` and spend limits. Also review `references/industry-profiles.md`.

Lead data is stored outside the skill, in `~/lead-intelligence-data` by default (`data_dir` in the configuration), so updating the skill never touches your leads.

## Helper scripts

Run from anywhere with the full path to the installed skill folder:

```
python <skill-folder>/scripts/lead_repo.py --help            # repository and job state
python <skill-folder>/scripts/validate_leads.py leads.json    # check records; --hints for upgrade tips
python <skill-folder>/scripts/find_contacts.py company.com --country-code 971   # emails/phones the company publishes
python <skill-folder>/scripts/check_email_domain.py leads.json --update   # free format + MX check
```

## Repository layout

```
skills/lead-intelligence/   the skill (this is what gets installed)
  SKILL.md                  entry point: rules, configuration, which file to read when
  references/               scoring, vocabulary, verification, sources, regions, industries, messaging
  workflows/                step-by-step procedures for each task
  templates/                JSON schema, example record, report and message templates
  scripts/                  validator, repository/state handler, email-domain check
evals/lead-intelligence/    test tasks for changing the skill (not installed)
```

## Reports and dashboard

Every research run is saved as a session. After each run the skill writes, in the data folder (`~/lead-intelligence-data/reports/`):

- `<session>.html` – that run's leads only, with brief, targets, which requested sources worked, and new vs. already-known leads
- `<session>.csv` – the same leads as a spreadsheet
- `dashboard.html` – every lead, filterable by session, tier, status, city, industry, score, named contact and email, with search, sorting, a detail panel with sources, and CSV download of the filtered rows

They rebuild automatically after each merge, status change or opt-out. Open them in any browser; no server or internet needed.

## Scheduled runs

Ask your agent, e.g. "every Monday at 9 find 10 more like this, Dubai only, and tell me". It saves a standing brief you approve once, schedules it with your tool's scheduler, and each run refreshes old leads, finds new ones inside the brief, writes a session report and notifies you. It never contacts prospects. See `skills/lead-intelligence/workflows/scheduled-runs.md`.

## Limits

The skill sets research and output standards; it does not include web access, paid contact databases, mailbox verification or CRM connections. Those come from the tools your agent has. Compliance notes are pointers for review, not legal advice.

## License

MIT — see [LICENSE](LICENSE).
