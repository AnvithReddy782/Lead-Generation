# Workflow: Lead Enrichment and Verification

## Steps
1. Normalize company identity and deduplicate (normalized domain first) before any paid lookup.
2. List missing or stale fields (per `freshness_months`) and rank them by usefulness.
3. Check official company sources first.
4. Check approved free sources next.
5. Before paid provider calls, estimate credits/cost. Get approval unless the call fits inside the `spend` limits in `SKILL.md` that the user has authorized.
6. Enrich only missing or stale fields.
7. Save each field as a field record: value, source ids, `verification_status` (from `references/vocabulary.md`), `checked_at`, `check_method`, confidence.
8. Resolve conflicts or set `conflicting` and flag for review.
9. Never replace a confirmed official value with a lower-confidence provider value; keep the provider value under `alternatives`.
10. Produce a field-level enrichment summary and a cost summary.

## Cost controls
- Per-job, monthly and per-provider limits come from `spend` in `SKILL.md`. A limit of 0 means ask before every paid call.
- Check for duplicates before chargeable calls.
- Preview estimated usage.
- Stop when a limit is reached.
- Never switch silently to a paid provider.
