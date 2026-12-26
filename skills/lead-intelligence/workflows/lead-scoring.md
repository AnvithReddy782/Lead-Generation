# Workflow: Lead Scoring

## Steps
1. Load the active configuration (`SKILL.md`) and the relevant industry profile.
2. Score ICP fit, data confidence and buying-signal strength separately, using the dimension keys in `references/lead-quality-framework.md`.
3. For each dimension record points, maximum, evidence and source ids in `scores.<score>.breakdown`. Every non-zero score needs a source.
4. Record unknowns explicitly (0 points, listed under `unknowns`).
5. Apply signal decay by observed date.
6. Apply priority tiers in the stated order and record `priority_tier`.
7. Flag any score that relies on inference, category-level fit only, or stale evidence.
8. Recommend one next action: research, identify stakeholder, verify contact, human review or prepare outreach.
9. Recalculate when evidence changes and append the previous totals to `score_history`.
10. If producing JSON, run `scripts/validate_leads.py` to check totals and tiers.

## Guardrails
- No score inflation to meet quantity targets.
- No unsupported claims of intent, budget, urgency, pain or decision authority.
- No automatic outreach based only on score.
