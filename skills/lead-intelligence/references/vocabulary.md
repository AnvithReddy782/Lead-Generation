# Canonical Vocabulary

This file is the single source of truth for every status and label value used by this skill. `SKILL.md`, the workflows, the templates, `templates/lead-output-schema.json` and `scripts/validate_leads.py` must use exactly these values. If you add or rename a value, update all of them together.

## Lead status (`status`)

| Value | Meaning |
|---|---|
| `discovered` | Company found in a permitted source; name, region evidence, source and date recorded. |
| `company_researched` | Company fit researched from primary sources. |
| `contact_identified` | At least one relevant stakeholder identified from a reliable source. |
| `enrichment_pending` | Missing fields queued for enrichment (possibly awaiting spend approval). |
| `contact_data_checked` | Contact fields checked; each field carries a verification status below. |
| `research_queue` | Fit may be promising but critical evidence is missing. |
| `qualified` | Evidence meets the configured qualification threshold. Not the same as outreach approval. |
| `needs_human_review` | Promising, but key evidence, a conflict or compliance status is unresolved. |
| `approved_for_outreach` | Qualified **and** suppression, permission and human approval checks completed. |
| `contacted` | An outreach message or call actually happened (recorded, not assumed). |
| `responded` | Prospect replied. |
| `disqualified` | Clear mismatch, duplicate, inactive entity, out-of-region, prohibited source or exclusion. |
| `suppressed` | Do not contact: opted out, do-not-contact list, legal restriction or internal rule. |

### Allowed status changes (enforced by `scripts/lead_repo.py`)

| From | May move to |
|---|---|
| `discovered` | `company_researched`, `research_queue` |
| `company_researched` | `contact_identified`, `enrichment_pending`, `research_queue`, `needs_human_review`, `qualified` |
| `contact_identified` | `enrichment_pending`, `contact_data_checked`, `research_queue`, `needs_human_review`, `qualified` |
| `enrichment_pending` | `contact_data_checked`, `research_queue`, `needs_human_review` |
| `contact_data_checked` | `qualified`, `needs_human_review`, `research_queue` |
| `research_queue` | `company_researched`, `contact_identified`, `enrichment_pending`, `contact_data_checked`, `needs_human_review`, `qualified` |
| `needs_human_review` | `qualified`, `research_queue`, `approved_for_outreach` |
| `qualified` | `approved_for_outreach`, `needs_human_review`, `research_queue` |
| `approved_for_outreach` | `contacted`, `needs_human_review` |
| `contacted` | `responded` |
| `responded` | `needs_human_review` |
| `disqualified` | `research_queue` (re-open; a note is required) |
| any except `suppressed` | `disqualified`, `suppressed` |
| `suppressed` | nothing, except `lead_repo.py unsuppress` run on the user's explicit instruction with a reason |

Guards: `approved_for_outreach` needs `compliance.outreach_approval = approved`, `compliance.suppression_checked = true` and a contact with `outreach_permission = permitted`. `contacted` is only reachable from `approved_for_outreach`. The user can complete these checks in the dashboard's approval checklist; `apply` records them after checking the do-not-contact list. Never fill in or edit that approval for the user.

## Field verification status (`verification_status`, `email_status`, `phone_status`)

| Value | Meaning |
|---|---|
| `not_checked` | No validation performed. |
| `not_found` | Not found after a documented search. |
| `source_found` | Value appears in a named source. |
| `provider_asserted` | Returned by a data provider; not independently validated. |
| `syntax_checked` | Format only. |
| `domain_checked` | Domain/MX or equivalent technical check only. |
| `deliverability_checked` | Checked by a named verification provider at a recorded time. |
| `phone_format_checked` | Number normalized; not proven active. |
| `company_confirmed` | Confirmed by the company, the person, or an authorized representative. |
| `conflicting` | Credible sources disagree; needs human review. |
| `stale` | Older than the freshness window in the active configuration. |

Never write "verified" on its own. Use one of these values plus the method and date.

## Evidence labels (`evidence_label`) for research observations

- `verified_fact`: direct, attributable evidence.
- `reasonable_hypothesis`: a possible implication; never present as fact.
- `unknown`: not established.
- `conflicting`: credible sources disagree.
- `stale`: evidence is outside the freshness window.

## Call and meeting debrief labels

- `prospect_confirmed`: the prospect said it.
- `salesperson_observation`: the salesperson's interpretation.
- `unconfirmed`: mentioned but not confirmed by the prospect.
- `not_discussed`: not covered in the conversation.

## Decision authority (`authority_level`)

- `confirmed`: a source or the company states the person owns or approves the decision.
- `likely`: title and function strongly suggest a role in the decision; rationale recorded.
- `unknown`: not established. A job title alone is not proof of authority.

## Contact permission (`outreach_permission`)

- `not_reviewed`: permission/suppression not yet checked.
- `permitted`: suppression list checked, channel and lawful basis reviewed, no opt-out on record.
- `opted_out`: the person asked not to be contacted (on any or the relevant channel).
- `do_not_contact`: blocked by a suppression list, legal restriction or internal rule.

## Outreach approval (`compliance.outreach_approval`)

- `not_reviewed`, `approved`, `rejected`, `not_applicable`.

## Service-fit level (`fit_level`)

- `category_level`: the verified business type inherently involves the workflow (max 10 service-relevance points).
- `company_specific`: the company itself shows the workflow, initiative or requirement (up to 25 points).

## Confidence

- `high`, `medium`, `low`, `unknown`.

## Source type (`source_type`)

- `official`, `government_register`, `association`, `licensed_provider`, `public_directory`, `search_discovery`, `user_supplied`, `inferred`.

`inferred` may support a hypothesis only. It never supports a contact field or a non-zero score on its own.

## Priority tier (`priority_tier`)

- `A`, `B`, `research_queue`, `disqualify`, `suppress` (rules in `references/lead-quality-framework.md`).
