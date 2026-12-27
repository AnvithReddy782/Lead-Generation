# Workflow: Free-Mode Research (no paid sources)

Used when `data_mode: free` in `SKILL.md` (the default). The goal is fewer, well-evidenced leads, not a big list. Everything else (evidence rules, vocabulary, scoring, tiers) is unchanged.

## Allowed sources (free, no account needed)

In order of reliability:
1. **Company website:** home, About, Services, Team/Leadership/Doctors/Partners, Contact, Branches/Locations, Careers, News/Press. Read only the pages needed.
2. **Company-published news and press releases**, and reputable news sites, for dated buying signals (expansion, new branch, partnership, tender).
3. **Job postings on the company's own careers page** and public job pages that allow viewing without login. Relevant roles are strong evidence of a need (`relevant_hiring`).
4. **Government and regulator registers with free public search**, used one company at a time. If a CAPTCHA or login appears, stop and give the user the link to check manually.
5. **Industry associations, chambers of commerce and event exhibitor lists** with public member pages.
6. **Search engine results** for discovery only. Confirm every fact on a primary source before using it.
7. **User-supplied data:** past enquiries, CRM exports, referral and event lists. Often the best leads.

Not allowed in free mode: paid APIs, provider free tiers that need an account, scraping of LinkedIn/Google Maps/Facebook pages, guessed email patterns, SMTP "ping" checks of mailboxes.

**Sources the user names:** try each one. If it needs a login, shows a CAPTCHA, blocks automated access or its terms forbid scraping, do not get around it: record it as `blocked` with `job source` and tell the user which sources gave nothing, so they know the list is not complete.

**LinkedIn:** do not open or scrape it automatically. Instead, list "search on LinkedIn: [role] at [company]" as a manual step for the user.

## Steps

1. **Plan:** build 3–6 focused searches (industry + city, service use case + city, "[industry] [city] careers [relevant role]", "[industry] [city] new branch 2026").
2. **Discover:** take candidates from search, associations and user data. Record source and date. Stop at about 2× the requested quantity; quality filtering removes many.
3. **Website pass** for each candidate (5–8 pages max):
   - Confirm identity, region, services and branches.
   - Find the Team page: named people and exact titles. Record `authority_level` honestly (usually `likely` or `unknown`).
   - **Contacts:** run `python <skill-folder>/scripts/find_contacts.py <website> [more sites] --country-code <code>` first. It reads the home page and the contact/about pages, including what a plain text read misses (mailto/tel links, footers, contact settings in the page code, Cloudflare-protected emails), and honours robots.txt. Use only values it shows on the company's own pages; an email on another domain (web designer, platform) or a number flagged as another country needs checking before use. A published email or number is `source_found`; record the page it was on as the source.
   - If the script says the site refused it or the pages are empty without JavaScript, open the contact page with your browser or fetch tool instead. Never disguise the script or get around a block. Record a field as unknown only after the contact page itself has been read.
   - **Mobile numbers:** record a mobile or WhatsApp number only when the company publishes it as a business line. Never take a person's mobile from personal profiles, leaks or people-search sites, and never guess one.
   - Note service-fit evidence (booking forms, portals, multi-branch operations) and label it `company_specific` only when the company itself shows it.
4. **Signals pass:** search for dated news and careers pages. Apply decay.
5. **Free email check:** run `python <skill-folder>/scripts/check_email_domain.py leads.json --update`. This checks format and whether the email's domain accepts mail (MX record). It sets `domain_checked` only for emails that were `not_checked` or `syntax_checked`; it does **not** prove the mailbox exists.
6. **Build, score and tier** with `scripts/build_record.py` (see `workflows/repo-and-state.md` step 7); judge only geography, industry, service relevance and commercial suitability yourself, per `references/lead-quality-framework.md`. Thresholds are the same as in paid mode: a published official email and phone already earn full email and phone points, so well-documented companies can still reach Priority A.
7. **Validate and get upgrade hints:** run `python <skill-folder>/scripts/validate_leads.py leads.json --hints`. For each lead not at A, it lists the dimensions still short and the points available.
8. **Report** using `templates/research-report-template.md`, and add a **Manual upgrade list**: for each B or research-queue lead, the 1–3 cheapest manual steps that could move it up (for example "check the team page for a finance lead", "find a LinkedIn profile for [role]", "call reception to confirm the IT contact").

## What to tell the user

- How many leads met each tier, and that no paid source was used.
- That emails are `source_found` or `domain_checked` at most, so deliverability is not tested.
- The manual upgrade list.
- If the requested quantity was not reached, say so and suggest wider filters (nearby city, adjacent industry) instead of padding.
