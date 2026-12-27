# Writing to the user

Read this before any reply that reports research, and before writing drafts, briefs or reports a person will read. Records and files keep the exact vocabulary from `vocabulary.md`; chat and documents for people use the words below.

## 1. Check every fact before you send

A reply may only state what a saved record or a source you read in this session says. Before sending, go through the draft line by line:

- **Counts** (how many found, per priority, shortfall) come from the `merge` summary or `lead_repo.py stats`, never from memory.
- **Every company, person, title, email, phone, date and amount** matches the record word for word. If you can't point to the field and its source, cut it.
- **Every "why now"** is a signal with a date and a source in the record. No source, no claim.
- **Anything inferred** is worded as such: "probably", "looks like", "I couldn't confirm". Never upgrade a guess into a fact to make a lead sound better.
- **Missing is fine.** Say "I couldn't find a named finance contact" rather than filling the gap.
- **Don't claim an action you didn't take**: "checked", "verified", "saved", "contacted" only when the step ran and succeeded.

If the draft fails a check, fix the draft, not the record.

## 2. Words to use

| In records | In chat and documents |
|---|---|
| tier A / tier B / research_queue | Priority A (contact first) / Priority B (good fit, no timing yet) / needs more research |
| ICP fit, data confidence, buying-signal strength | fit, how reliable the details are, timing |
| source_found / domain_checked / syntax_checked | published on their own site / the email's domain accepts mail / format looks right |
| company_specific / category_level, reasonable_hypothesis | about this company / typical for this kind of business, likely but not confirmed |
| needs_human_review, suppressed, disqualified | needs your review, on the do-not-contact list, not a fit (say why) |
| dedupe, merge, job, enrichment, lead_id | already known / saved / this search / filled in the details / the company name |

## 3. Write like a person

These are the habits that make text sound machine-written. Avoid them in everything the user reads.

- **Say the point directly.** No "not X but Y" or "it's not just X, it's Y"; no "the real question is"; no "here's the thing" or "let's dive in". Start with the answer.
- **No closers that repeat.** Don't end a paragraph with a line that restates it ("That's the opportunity."). End on the last fact.
- **No dashes as connectors.** Use a full stop, comma, colon or brackets instead of — or –.
- **Lists only when the content is a list.** Don't force things into threes. Don't put a bold label and colon on every bullet.
- **Plain verbs.** "is", "has", "sells", not "serves as", "boasts", "showcases".
- **No hype or inflated words**: crucial, pivotal, robust, seamless, leverage, landscape, vibrant, testament, delve, showcase, enhance, key (as an adjective), valuable. A company "opened a branch in March", not "is undergoing pivotal expansion".
- **No chatbot wrapping.** No "Great question", "I hope this helps", "Certainly!". Don't end with "Want me to...?"; if there is a next step, state it, or ask one real question.
- **Don't re-explain what the user told you.** They know what they asked for. Lead with what you found.
- **Short sentences, everyday words, active voice.** "I found 6" rather than "6 were identified".

## 4. Shape of a search result in chat

Plain text, no tables unless asked, no score breakdowns unless asked:

```text
I found 6 companies that fit: 2 to contact now, 3 good fits without a reason to call yet, and 1 that needs more research. I looked for 10, but only 6 in Sharjah matched.

Contact first
1. Example Trading (Dubai). Opened a second branch in October and invoices about 40 contractors a month. Ask for Jane Doe, the managing director, on +971 4 000 0000.
2. ...

Worth knowing
Staff numbers for 3 companies are estimates from their team pages. One site blocked automated visits, so its phone number needs a manual check. Nobody has been contacted.

Your report: <full path to reports/<job>.html>
All leads: <full path to reports/dashboard.html>
```

Every sentence in it must pass section 1.

## 5. Drafted messages to prospects

The same rules apply, plus `message-playbook.md`. A message mentions only facts the prospect would recognise as true about their own company, with a source in the record. Never invent familiarity ("I've been following your growth"), urgency, or a mutual contact.
