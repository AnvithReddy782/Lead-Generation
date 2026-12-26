# Data Verification, Provenance, and Freshness

## Provenance model

For every important field, keep a field record (`$defs/field` in `templates/lead-output-schema.json`):
- `value`
- `source_ids` (pointing to entries in the record's `sources` list: name, URL, retrieval date, source type)
- `verification_status`
- `checked_at` (ISO 8601) and `check_method` when a check was performed
- `confidence`
- `notes`

A field may have several sources. Keep conflicts (`alternatives`) rather than overwriting silently.

## Verification vocabulary

Use only the **field verification status** values in `references/vocabulary.md` (`not_checked`, `not_found`, `source_found`, `provider_asserted`, `syntax_checked`, `domain_checked`, `deliverability_checked`, `phone_format_checked`, `company_confirmed`, `conflicting`, `stale`).

Never label an email or phone "verified" without naming the method and date.

## Freshness

Freshness windows are set in `freshness_months` in `SKILL.md`. Defaults:
- Company identity/name: 12 months, or sooner when a change signal appears.
- Website and business address: 12 months.
- Job title and decision-maker role: 6 months.
- Email deliverability: check shortly before outreach (1 month), subject to provider terms.
- Phone number: 6 months; recheck before important outreach.
- Buying signals: decay by `signal_decay_months` (see `references/lead-quality-framework.md`).

A field older than its window becomes `stale`.

## Conflict handling

If the official website and a directory disagree, prefer the current official source for contact details and keep the other value under `alternatives`. For legal status, prefer the relevant official register. If sources cannot settle it, set `conflicting` and require human review.

## Data minimization

Collect only fields relevant to B2B prospecting. Avoid sensitive personal data, personal emails, private phone numbers, family details and unrelated information. Keep suppression and opt-out records so they are not reintroduced in future imports.
