# Lead Intelligence

An AI skill that finds business prospects for you, checks what it finds, and tells you who to contact first and why.

You ask in plain words, for example "find 10 small accounting firms in Sharjah that might need e-invoicing software". Your AI agent researches real companies and finds the person you should speak to. It collects only the email and phone each company publishes itself, then ranks the results. Every fact links to the page it came from, so you can check it. It doesn't guess, and it sends nothing to anyone.

It runs inside AI agents that support skills, such as Claude Code, Codex, Cursor, GitHub Copilot and Gemini CLI. It's free: by default it uses only public sources and never calls a paid data service.

## Contents

- [Set it up with one prompt](#set-it-up-with-one-prompt)
- [Install it yourself](#install-it-yourself)
- [How a search works](#how-a-search-works)
- [What you get, and how to use it](#what-you-get-and-how-to-use-it)
- [Reading the labels and scores](#reading-the-labels-and-scores)
- [Things you can ask](#things-you-can-ask)
- [How it keeps answers accurate](#how-it-keeps-answers-accurate)
- [It remembers what it found](#it-remembers-what-it-found)
- [Automatic weekly searches](#automatic-weekly-searches)
- [What it will never do](#what-it-will-never-do)
- [Settings](#settings)
- [Helper scripts](#helper-scripts)
- [Limits](#limits)

## Set it up with one prompt

Copy the text in the box and paste it into your AI agent. The agent installs the skill, checks that it works, asks you a few questions about your business and then shows you how to use it.

```text
Please install and set up the "lead-intelligence" skill for me, then show me how to use it.

1. Install it. Run:  npx skills add AnvithReddy782/Lead-Genaration
   When the installer asks which agents to add it to, choose the one I am using now.
   If npx or Node.js is not available, clone https://github.com/AnvithReddy782/Lead-Genaration
   and copy the folder skills/lead-intelligence into your skills folder
   (for Claude Code that is ~/.claude/skills/lead-intelligence).

2. Check it works. Confirm Python 3.8 or newer is installed (python --version).
   If it is missing, tell me how to install it and stop there. Then run, using the
   full path of the installed skill folder:
       python <skill-folder>/scripts/validate_leads.py <skill-folder>/templates/example-lead.json
   It should say "0 error(s)". Tell me in one line whether it passed.

3. Ask me about my business. If you have a question tool (multiple-choice box),
   use it; otherwise ask in one message:
   - What is my company called, and what do I sell?
   - Which countries or cities do I sell in?
   - Which kinds of businesses are my usual customers? ("not sure" is fine)
   - What size are they usually? (1-9 staff, 10-49, 50-249, 250+, any)
   Put my answers into the "Active configuration" block of the installed SKILL.md
   (seller.company_name, seller.services, markets, target_industries, target_size).
   Change nothing else, and show me the lines you changed.

4. In plain words and no more than 15 lines, tell me:
   - what I can ask it to do, with 3 examples that fit my business
   - what happens during a search (it asks a few questions, shows a plan, waits for my OK)
   - what I get at the end: a short summary, a report I open in my browser,
     a spreadsheet, and a dashboard of all my leads
   - where my leads are saved on this computer
   - that it never contacts anyone, never uses paid services and never guesses emails

5. Offer to run a first small search (5 leads). Do not start until I say yes.

Do not send any messages, sign up for any service or spend money while doing this.
```

In Claude Code you can also type `/lead-intelligence` followed by your request once it is installed.

## Install it yourself

```bash
npx skills add AnvithReddy782/Lead-Genaration
```

The installer asks which agents to add it to and copies the skill into each one's skills folder. To update later, run `npx skills update`.

The helper scripts need Python 3.8 or newer and nothing else.

Then open `SKILL.md` in the installed folder, find "Active configuration" and fill in your company name, what you sell and where. The setup prompt above does this for you.

## How a search works

1. You ask in your own words.
2. The agent asks what it still needs in a question box with ready-made choices: what you sell (if it doesn't know yet), which businesses, where, and what size. You click an option or type your own. In agents without a question box it asks the same things in one short message.
3. It shows you the search plan: the area, the kind of company, how many leads, who to look for, which sources it will use, and any defaults it assumed. You approve it or change it. Nothing is researched before you approve.
4. It checks its saved leads and skips companies it researched recently, plus anyone on your do-not-contact list.
5. It researches each company: the company's own website, recent news, job posts and public registers. It finds a decision-maker and the email and phone the company publishes.
6. It scores and ranks the companies. It never pads the list: if only 4 good companies exist, you get 4, and it tells you so.
7. It saves everything and gives you the outputs below.

A search of 5 to 10 companies usually takes 15 to 30 minutes, depending on how much each company publishes.

## What you get, and how to use it

Each search produces four things. They are ordinary files on your own computer, in the `lead-intelligence-data/reports` folder in your home folder. Nothing is uploaded anywhere, and the reports open in any browser without a login or an internet connection.

### 1. A short summary in chat

It reads like a note from a colleague:

```text
I found 6 companies that fit: 2 to contact now, 3 good fits without a reason to call yet,
and 1 that needs more research. I looked for 10, but only 6 in Sharjah matched.

Contact first
1. Example Trading (Dubai). Opened a second branch in October and invoices about
   40 contractors a month. Ask for Jane Doe, the managing director, on +971 4 000 0000.
2. ...

Worth knowing
Staff numbers for 3 companies are estimates from their team pages. One site blocked
automated visits, so its phone number needs a manual check. Nobody has been contacted.

Your report: C:\Users\you\lead-intelligence-data\reports\sharjah-accounting-2027-01.html
All leads:   C:\Users\you\lead-intelligence-data\reports\dashboard.html
```

Use it to decide what to do today. The "Contact first" leads are the ones to call this week.

### 2. The session report (one search)

This is a web page with only the leads from that search. At the top you see the brief, the counts, and which sources worked or were blocked. Below that is the list of leads.

Click any company to open its full profile:

- the next step, in one sentence
- why it fits, and whether that is a fact about this company or just typical for its industry
- a short description and its size
- the contacts, with copy buttons for each email and phone, and whether each was published on the company's own site
- the dated news that suggests now is a good time, with links
- how each score was reached
- what is still unknown
- every source link

How to use it: before a call, open the company and read "Next step", "Why it fits" and "Still unknown". Click the source links to check anything you plan to mention. Copy the number straight from the page.

### 3. The spreadsheet (CSV)

The same leads, one row each, ready for Excel, Google Sheets or your CRM's import. It has these columns:

- lead ID, company, website, city
- priority, status, and the fit, data and timing scores
- contact name and title, email, phone
- next step
- whether the lead was new in this search or already known
- whether it sits outside the area you asked for

How to use it: import it into your CRM, or sort and share it with your team. The dashboard also has a Download CSV button that exports exactly the rows you have filtered.

### 4. The dashboard (all your leads)

One page with every lead from every search, rebuilt automatically after each search or change. You can:

- click the summary tiles to show only Priority A, Priority B, needs research or needs your review
- filter by search session, city, industry and status, and set minimum scores
- show only leads that have a named person or an email
- search by company, person or note (press `/` to jump to search)
- sort by best first, fit, data, timing, name or newest

The page remembers your filters in its address, so a bookmark brings you back to the same view. It works on a phone, a tablet and a computer, and prints cleanly.

How to use it: make it your weekly to-do list. Filter to Priority A, work down the list, and tell the agent what happened ("called Jane, she wants a demo in March"). It updates the lead and the dashboard.

To open it at any time, ask your agent to "show my leads dashboard".

### Other outputs, when you ask for them

| You ask for | You get |
|---|---|
| Call prep | A one-page brief: what the company does, likely needs (marked as guesses), questions to ask, and what to avoid saying |
| A message draft | A short email, LinkedIn or WhatsApp message using only facts the prospect would recognise. You send it yourself |
| A call debrief | Your notes turned into a summary, next steps and an update to the lead |
| A list audit | Your existing spreadsheet checked for duplicates, missing sources, out-of-date details and do-not-contact entries |

## Reading the labels and scores

Each lead gets one label:

| Label | What it means | What to do |
|---|---|---|
| Priority A | Strong fit, reliable contact details, and a dated reason to get in touch now | Contact these first |
| Priority B | Good fit and usable details, but no clear timing reason yet | Contact when you have time, or wait for news |
| Needs research | Promising, but something important is missing, such as a named person or proof of fit | Don't contact yet. The report says what's missing |
| Needs your review | Something only you can judge, such as a possible conflict | Take a quick look |

Three scores from 0 to 100 sit behind each label, shown as bars:

- Fit: how well the company matches who you sell to (area, industry, size and need).
- Data: how reliable the details are. A number from the company's own contact page scores higher than one from a directory.
- Timing: recent, dated news that suggests now is a good moment. Older news counts for less, and news without a source counts for nothing.

A green bar is strong, blue is good enough and amber is weak.

## Things you can ask

| You want to | Say something like |
|---|---|
| Find new prospects | "Find 10 mid-size logistics companies in Dubai that could use our fleet software" |
| Focus on small businesses | "Find 5 small family-run clinics in Pune" |
| Use particular sources | "Find restaurants in Abu Dhabi using the chamber of commerce directory" |
| Research one company | "Research Example Trading before my call tomorrow" |
| Find the right person | "Who handles finance at Example Trading?" |
| Prepare for a call | "Prep my call with Jane Doe at Example Trading" |
| Write a message | "Draft a short, friendly first email to Jane" |
| Record a call | "Here are my call notes, update the lead" |
| Check an old list | "Audit this spreadsheet of leads" (attach the file) |
| See everything | "Show my leads dashboard" |
| Stop contacting someone | "Example Trading asked us not to contact them" |

## How it keeps answers accurate

AI tools can state things that sound right but aren't. The skill has rules against that, and scripts that enforce some of them:

- Every company, person, email, phone, date and reason it reports must exist in a saved record that links to the page it came from. Before replying, the agent checks its summary against those records and removes anything it can't trace.
- Counts in the summary come from the saved results, not from the agent's memory.
- Guesses are labelled as guesses ("likely", "couldn't confirm"), and gaps stay gaps. If no finance manager is named anywhere, it says so.
- Emails are never made up from name patterns. An email counts only if the company published it.
- A validator script rejects records with missing sources, impossible scores or wrong labels before they are saved.
- The writing rules ban hype and filler, so a company that opened a branch in March is described that way, not as "experiencing pivotal growth".

Read the evidence before you act on it. The report makes that quick.

## It remembers what it found

Everything is kept in one folder on your computer, `lead-intelligence-data` in your home folder:

| File or folder | What it holds |
|---|---|
| `leads-master.json` | Every lead, with its sources and score history |
| `suppression.json` | Your do-not-contact list |
| `events.jsonl` | A log of what changed, when, and in which search |
| `jobs/` | Each search's brief and progress, so an unfinished search can resume |
| `reports/` | The session reports, CSVs and the dashboard |
| `backups/` | Automatic copies taken before each change |

So it never researches the same company twice unless the details have gone stale. A do-not-contact request is permanent: that company or person never appears in a later search or export. Updating the skill never touches this folder.

## Automatic weekly searches

Ask something like "every Monday at 9, find 5 more like these in Dubai and let me know". The agent asks a few questions in the question box (what to find, when, which app should run it, how you want to hear about it), shows you the brief, and saves it once you approve.

It works with whichever scheduler your tool has:

| Tool | Where the schedule lives |
|---|---|
| Claude desktop app | Scheduled tasks |
| Claude Code in a terminal | Your computer's scheduler running `claude -p` (`/loop` only repeats while the session is open) |
| Codex | Automations in the Codex app, or your computer's scheduler running `codex exec` |
| Google Antigravity | `/automation` (a local automation; new ones start paused, so switch it on) |
| Cursor | Automations run in the cloud and can't see a lead folder on your computer, so use your computer's scheduler instead |
| Anything else, or with the apps closed | Windows Task Scheduler, cron or launchd |

The agent sets it up for you when its tool allows that, or gives you the exact steps to paste. Run `lead_repo.py brief setup <name> --tool <tool>` to print them yourself.

The timing and run history live in the skill's own script, so every tool behaves the same way:

- A run only happens when it's due. If the scheduler fires twice or a few minutes early, the second start does nothing.
- If your computer was off at the scheduled time, the next start catches up once, not once for every missed week.
- If a run stops half-way, the next one continues it.
- You can pause, resume, change or delete a schedule by asking ("pause my Dubai search").

After each run you get:

- a desktop notification with the counts
- the run's summary in that app's chat or inbox
- the session report and spreadsheet
- `reports/<brief>-digest.md`, a running digest with the latest run on top: new leads by priority, the ones to contact first, leads whose priority changed, sources that didn't work, and earlier runs below

Scheduled runs never contact anyone, never spend money, never ask you questions mid-run and never widen the brief on their own. Details are in [`workflows/scheduled-runs.md`](skills/lead-intelligence/workflows/scheduled-runs.md).

## What it will never do

- Contact anyone. It drafts messages and you send them.
- Guess an email address or call an unchecked detail verified.
- Collect personal mobile numbers from profiles, leaked lists or people-search sites. It uses only numbers a business publishes.
- Scrape LinkedIn or Google Maps, get around a login or CAPTCHA, or disguise itself to get into a site that blocks it. If a site refuses, it tells you and moves on.
- Spend money. It uses free sources unless you allow paid ones, and asks before every paid lookup.
- Make something up to fill a gap.

It also flags privacy and marketing rules for you to check, for example in the UAE and India. That is a reminder, not legal advice.

## Settings

Everything you can adjust is in the "Active configuration" block near the top of `SKILL.md`:

| Setting | What it controls |
|---|---|
| `seller` | Your company name, what you sell, your email signature |
| `markets`, `target_industries`, `target_size` | Your usual areas, kinds of customer and company size (`any` is fine) |
| `buyer_roles` | The people you usually talk to, such as owner, finance head or IT lead |
| `exclusions` | Existing customers or competitors to skip |
| `data_mode` | `free` (the default) or `paid_allowed` |
| `spend` | Money limits if you ever allow paid sources (0 means always ask first) |
| `scoring` | The scores needed for Priority A and B |
| `data_dir` | Where your leads are saved |

It works for any industry. When it meets a new one, it drafts a short profile of who makes decisions and what matters there, and shows it to you in the plan.

## Helper scripts

The agent runs these for you, but you can run them yourself:

```bash
python <skill-folder>/scripts/lead_repo.py --help          # saved leads, searches, reports, do-not-contact list
python <skill-folder>/scripts/lead_repo.py report          # rebuild the dashboard and print its path
python <skill-folder>/scripts/lead_repo.py brief list      # your scheduled searches, their state and next run
python <skill-folder>/scripts/find_contacts.py example.com --country-code 971   # emails and phones a company publishes on its site
python <skill-folder>/scripts/build_record.py --example    # the notes format the agent fills in for each company
python <skill-folder>/scripts/check_email_domain.py leads.json --update          # free check that an email's domain accepts mail
python <skill-folder>/scripts/validate_leads.py leads.json --hints               # check records and get tips for weak leads
```

`find_contacts.py` names itself honestly to websites, follows each site's robots.txt rules and waits between requests.

What's in this repository:

```text
skills/lead-intelligence/   the skill (this is what gets installed)
  SKILL.md                  the main instructions and your settings
  workflows/                step-by-step guides for each kind of task
  references/               scoring rules, writing rules, sources, regions, industries
  templates/                the dashboard, an example lead, message and report templates
  scripts/                  the helper scripts above
evals/lead-intelligence/    test tasks used when changing the skill (not installed)
```

## Limits

- It can only research with the tools your agent has. Without web search or a browser, it can plan a search or work on lists you give it, but not find new companies.
- Free sources rarely name finance or IT managers. You'll often get the owner or managing director, or a general line, and the report says which.
- Some websites block automated visits. Those leads are marked for a manual check.
- The free email check confirms the domain accepts mail, not that a particular mailbox exists.
- The agent's judgment varies a little between runs. The scoring rules and checks keep it close, but read the evidence before you act.

## License

MIT. See [LICENSE](LICENSE).
