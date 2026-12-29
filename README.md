# Lead Intelligence

An AI skill that finds business prospects, checks what it finds, and tells you who to contact first and why.

Ask in plain words, for example "find 10 small accounting firms in Sharjah that might need e-invoicing software". Your AI agent researches real companies, finds the right person and the contact details each company publishes, and ranks the results. Every fact links to its source. It never sends anything to anyone, and it is free by default.

Works with Claude Code, Codex, Cursor, GitHub Copilot, Gemini CLI and other agents that support skills.

![The dashboard: summary tiles, search and the lead list](docs/dashboard-list.png)

*All companies in these pictures are invented.*

## Install

You need Python 3.8 or newer.

```bash
npx skills add AnvithReddy782/Lead-Generation
```

Then tell your agent: "set up the lead-intelligence skill". It asks what you sell, where, and to whom, and saves your answers. To update later, run `npx skills update`.

<details>
<summary>Prefer to let your agent install it? Paste this</summary>

```text
I'd like to try the lead-intelligence skill from https://github.com/AnvithReddy782/Lead-Generation.

First explain in plain words what it does, what I'd get from it, and what installing it
changes on my computer. Then wait for my OK.

Once I agree: install it with  npx skills add AnvithReddy782/Lead-Generation
(or copy its skills/lead-intelligence folder into your skills folder if npx isn't available),
check that it works, and follow the skill's own "First use" steps to set it up for my business.

Don't run a search, contact anyone, sign up for anything or spend money unless I ask.
```

</details>

## Use it

| You want to | Say something like |
|---|---|
| Find prospects | "Find 10 mid-size logistics companies in Dubai that could use our fleet software" |
| Research one company | "Research Example Trading before my call tomorrow" |
| Prepare a call or message | "Prep my call with Jane Doe" or "Draft a short first email to Jane" |
| Record a call | "Here are my call notes, update the lead" |
| Check an old list | "Audit this spreadsheet of leads" |
| Search every week | "Every Monday at 9, find 5 more like these" |
| Stop contacting someone | "Example Trading asked us not to contact them" |
| See everything | "Show my leads dashboard" |

For a new search, the agent shows you a plan first and waits for your approval. A search for 5 to 10 companies usually takes 15 to 30 minutes. You get a short summary in chat, a report page and a CSV for your CRM, and the leads are added to your dashboard.

## The dashboard

Click a tile to see only those leads, or use search and filters.

**Change a lead from the list.** Click its status, follow-up date or the pencil for a note. Click a phone number or email to copy it.

**Track your outreach.** Choose "Approved to contact" and tick a short checklist: who you will contact, that the rules allow it, and that they haven't opted out. Then mark the lead Contacted, and later Responded. Do-not-contact leads can't be approved.

![Setting a follow-up date from the list](docs/quick-change.png)

**Open a lead** for the next step, why it fits, recent news and contacts. The other tabs hold a call script, message drafts, notes, and the evidence behind the scores.

![A lead's page](docs/dashboard-lead.png)

**Copy a message draft** for email, WhatsApp, LinkedIn or voicemail. You send it yourself.

![A message draft](docs/messages.png)

**Save your changes.** They stay in your browser until you click **Export changes**, download the file and tell your agent "apply my dashboard changes".

Press `?` on the page for keyboard shortcuts.

## What the labels mean

| Label | Meaning |
|---|---|
| Priority A | Strong fit, reliable contact details and a recent reason to get in touch. Contact these first |
| Priority B | Good fit, but no clear reason to call now |
| Needs research | Something important is missing, such as a named person |
| Needs your review | Something only you can judge |

Behind each label are three scores out of 100: **Fit** (match with who you sell to), **Data** (how reliable the details are) and **Timing** (recent dated news).

## Privacy and limits

- Your leads stay on your computer, in `lead-intelligence-data` in your home folder. The files are not encrypted. The AI agent you use does see the leads it works on.
- Report pages load nothing from the internet and send nothing out.
- A search report holds only that search's leads. `dashboard.html` holds all of them, including notes, so take care who you share it with.
- It never guesses email addresses, gets around logins or CAPTCHAs, or collects private mobile numbers. It asks before spending any money.
- A do-not-contact request blocks a company or person from future searches and outreach. It does not delete their saved details.
- It needs an agent with web search or a browser to find new companies. Some sites block automated visits, and those leads are marked for a manual check.
- Check the sources before you act. The agent can still make mistakes.

## Settings

Edit "Active configuration" near the top of `SKILL.md`, or ask your agent to change it. You can set your company name and logo, markets, target industries and size, the roles you sell to, exclusions, spending limits and where leads are saved.

This copy shows the SZtech logo. Point `logo` to your own file, or set it to `null` for none.

## For developers

```bash
python skills/lead-intelligence/scripts/lead_repo.py --help   # leads, searches, reports, do-not-contact list
python -m unittest discover -s tests                          # run the tests
```

The full instructions are in [SKILL.md](skills/lead-intelligence/SKILL.md), and weekly searches are explained in [scheduled-runs.md](skills/lead-intelligence/workflows/scheduled-runs.md).

## License

MIT. See [LICENSE](LICENSE). The built-in Poppins font uses the [Open Font License](skills/lead-intelligence/assets/fonts/OFL.txt).
