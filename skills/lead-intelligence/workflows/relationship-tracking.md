# Workflow: Relationship History and Sales Content Library

## Relationship history

Build the account timeline only from supplied CRM records, files, emails, meeting notes or this conversation. Never invent history or imply a relationship that records do not show.

Keep a chronological timeline of research, calls, emails, meetings, demos, proposals, decisions and follow-ups. For each account track:
- Last meaningful interaction (date, channel, who).
- Next agreed action, owner and due date.
- Relationship stage.
- Stakeholders and their roles (with `authority_level`).
- Prospect-stated goals and constraints (label `prospect_confirmed` vs `salesperson_observation`).
- Open questions and risks.
- Communication preferences and `outreach_permission` status.

Recommend the next action from the actual conversation and agreed commitments, not a generic automated cadence.

### Output
1. Timeline table: date, channel, participants, summary, source record.
2. Current state: stage, next action/owner/date, open questions, risks.
3. Gaps in the record (missing dates, owners or outcomes).

## Sales content library

Maintain approved, versioned content for:
- Company introduction.
- Service-specific one-pagers.
- Industry case studies and references.
- Demo scripts and checklists.
- Proposal cover emails.
- FAQs and objection responses.
- Meeting agendas and recap formats.

Use only approved company claims, pricing, case studies, client names and product capabilities (see `seller.approved_claims_source` in `SKILL.md`). When collateral is missing, flag the gap and leave a placeholder; never invent it.
