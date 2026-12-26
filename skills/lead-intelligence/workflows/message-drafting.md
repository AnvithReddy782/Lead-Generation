# Workflow: Tailored Message Drafting

## Inputs
Company/contact, channel, stage, objective, verified personalization, prior interaction context, desired tone, call to action.

## Steps
1. Check `outreach_permission`. If `opted_out` or `do_not_contact`, stop; only an opt-out acknowledgement may be drafted.
2. Confirm the channel is appropriate and permitted for this contact and region (see `references/regional-research.md`).
3. Pick the message type from `references/message-playbook.md` and its template in `templates/message-templates.md`.
4. Use only verified personalization.
5. Draft concise, natural copy: one purpose, one CTA, accurate sender identity from `seller` in `SKILL.md`, and an opt-out line on every first-touch or follow-up marketing message.
6. Use placeholders for unknown names, dates, attachments or claims; use only approved claims (`seller.approved_claims_source`).
7. Add a subject line for email.
8. Add a short personalization/evidence note for the salesperson.
9. Flag compliance review and human approval before sending.

Offer variants (concise, warm, formal) only when useful.

## Output
Draft message, subject (email), channel, objective, personalization evidence, placeholders to complete, and the pre-send checklist from `templates/message-templates.md`.
