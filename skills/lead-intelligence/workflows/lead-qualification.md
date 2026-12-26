# Workflow: Lead Qualification

## Qualification questions
- Is the company within the selected market?
- Does its business model match the ICP?
- Is there evidence of a relevant use case (category-level or company-specific)?
- Is a relevant stakeholder identified?
- Is the contact data reliable enough (data confidence)?
- Is there a dated signal or a credible reason for timely engagement?
- Are exclusions, suppression (`outreach_permission`) and compliance checks clear?

## Outcomes

Set `status` (values from `references/vocabulary.md`) from the priority tier in `references/lead-quality-framework.md`:

| Priority tier | Resulting `status` |
|---|---|
| `suppress` | `suppressed` |
| `disqualify` | `disqualified` |
| `A` or `B`, no open conflicts or compliance questions | `qualified` |
| `A` or `B` with an unresolved conflict, authority question or compliance item | `needs_human_review` |
| `research_queue` | `research_queue` |

A qualified lead is not ready for outreach. `approved_for_outreach` is a separate human decision that needs `outreach_permission: permitted` and `compliance.outreach_approval: approved`.
