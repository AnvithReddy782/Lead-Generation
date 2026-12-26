# Workflow: Decision-Maker Discovery

## Map the offering to roles

Typical roles (adapt per `references/industry-profiles.md`):
- Owner, founder, CEO, managing director: smaller businesses or strategic purchases.
- COO, operations director/manager: workflow and operational systems.
- CIO, CTO, IT director/manager: technology decisions.
- CFO, finance director, chief accountant: accounting/ERP/e-invoicing.
- Clinic administrator, practice manager, medical director: healthcare operations (medical director is a clinical stakeholder, not automatically the budget owner).
- Head of property management / operations: real-estate operations.

## Steps
1. Map the offering to relevant functions and likely buying-committee roles.
2. Search official leadership/team pages, company announcements, professional profiles accessible through permitted methods, and licensed providers.
3. Confirm the person is currently associated with the company where possible.
4. Record the exact title as sourced; normalize the role separately.
5. Classify `authority_level` (`confirmed`, `likely`, `unknown`) with a rationale. A title alone is not proof of authority.
6. Prefer work contact details. Never guess an email from a naming pattern and present it as real.
7. When several stakeholders matter, identify champion, technical evaluator, budget owner and operational user separately.
8. Record source and date for each person–role link.
9. If no named contact can be found reliably, return the company's official general contact route and mark the named contact `not_found`.

## Stakeholder profile rules
Capture public professional information only: name, exact current title, function, likely relation to the purchase, relevant professional background, publicly stated business priorities (sourced), profile URL and business contact routes. Do not infer personality, private interests, family details, sensitive attributes or private contact details. Record unresolved identity or title conflicts.

## Output
Person name, exact title, normalized role, company, `authority_level` and rationale, professional profile URL (if available), business email/phone with verification statuses, `outreach_permission`, sources, last checked date and unknowns.
