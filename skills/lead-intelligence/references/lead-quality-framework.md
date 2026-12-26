# Lead Quality and Scoring Framework

Thresholds live in the `scoring` block of `SKILL.md`. Values in this file are the defaults that block starts with. Allowed labels are in `references/vocabulary.md`.

## Keep three scores separate

Never collapse the dimensions into one opaque "AI score".

1. **ICP fit (0–100):** how closely the company matches the target customer profile.
2. **Data confidence (0–100):** how reliable and current the company and contact information is, including whether a relevant person can be reached.
3. **Buying-signal strength (0–100):** strength of dated, observable evidence suggesting a timely opportunity.

A high-fit company with weak contact data is a research target, not outreach-ready. An accurate record with no service fit is not a qualified lead.

Each dimension is stored with its points, maximum, evidence and source ids (`scores.*.breakdown` in the schema), so totals are always explainable and can be recomputed by `scripts/validate_leads.py`.

## ICP fit rubric (100 points)

| Dimension (key) | Max | Evidence |
|---|---:|---|
| Geography (`geography`) | 20 | Operates in the target country/city (official contact page, register). |
| Industry / business model (`industry_model`) | 25 | Matches the target sector and the use case for the offering. |
| Company profile (`company_profile`) | 20 | Size, complexity, branch count or operating profile fits the ICP. |
| Service relevance (`service_relevance`) | 25 | See the two levels below. |
| Commercial suitability (`commercial_suitability`) | 10 | Sourced indicators of ability to procure: branch count, employee range, funding, tenders, published client base. |

**Service relevance has two evidence levels:**
- **Up to 10 – category-level fit.** The company's *verified* business model inherently involves the workflow the offering serves (for example, a verified multi-doctor clinic schedules patients). Record it as category-level, not as a company-specific need.
- **Up to 25 – company-specific evidence.** The company publicly shows the relevant workflow, initiative or requirement (online booking journey, a job ad for an ERP administrator, a stated digitization project).

Never score service relevance from the *absence* of a feature.

If a dimension is unknown, award 0 and list it under unknowns. Unknown is not a negative fact. Explain the evidence behind every non-zero score.

Decision-maker reachability is scored once, in data confidence, not again here.

## Data confidence rubric (100 points)

| Dimension (key) | Max | Evidence |
|---|---:|---|
| Company identity (`company_identity`) | 20 | Official website or register confirms the entity. |
| Website / domain (`website_domain`) | 10 | Official site resolves and matches the entity. |
| Location (`location`) | 15 | Official contact/location page or authoritative directory. |
| Contact identity and role (`contact_role`) | 25 | Relevant, current stakeholder on a company page, official profile or reliable professional source. Official general contact route only: max 8. |
| Email quality (`email`) | 15 | `deliverability_checked` by a named provider, or published on an official page. `syntax_checked` / `domain_checked` only, and not published on an official page: max 4. |
| Phone quality (`phone`) | 10 | Official published business number. `phone_format_checked` alone: max 3. |
| Freshness / provenance (`freshness`) | 5 | Sources dated and within `freshness_months` for each field. |

A provider's own "confidence" figure is not a deliverability result. Record provider and timestamp.

## Buying-signal strength rubric (100 points)

Only observable, dated signals with a source. Suggested weights:

| Signal (key) | Weight |
|---|---:|
| Direct inbound enquiry or referral (`inbound_or_referral`) | 30 |
| Explicit request for a relevant solution or RFP/tender (`rfp_or_request`) | 30 |
| Publicly stated problem matching the offer (`stated_problem`) | 20 |
| Announced expansion or new branch (`expansion`) | 20 |
| Relevant hiring or technology-transformation role (`relevant_hiring`) | 15 |
| Recent operational initiative or partnership (`initiative_partnership`) | 15 |

Cap at 100. **Decay** by observed date, using `signal_decay_months`: full weight up to 6 months, half weight up to 12 months, a quarter weight up to 24 months, zero after that. A signal with no observed date counts at half weight and must be flagged.

A signal is not proof of budget, intent or authority. Do not infer intent from a generic website, company size or a missing feature.

## Priority tiers

Apply in this order; the first rule that matches wins.

1. **`suppress`:** opted out, do-not-contact, legal restriction or internal suppression rule.
2. **`disqualify`:** clear mismatch, duplicate, inactive entity (evidenced), out-of-region, prohibited source or exclusion criterion.
3. **`A`:** ICP fit ≥ 80 **and** data confidence ≥ 75 **and** a meaningful reason to engage. A meaningful reason is buying-signal strength ≥ 15 **or** service relevance scored at the company-specific level (> 10 points).
4. **`B`:** ICP fit ≥ 65 **and** data confidence ≥ 60.
5. **`research_queue`:** everything else, including a strong fit with weak data.

A high buying-signal score is never permission to contact. Outreach permission and lawful basis are separate checks (`outreach_permission`, `compliance.outreach_approval`).

### Calibration note

Without company-specific evidence, ICP fit tops out around 75 (20 + 25 + 20 + 10 category-level), so Priority A requires real company-specific evidence by design. If, after a real batch, almost no leads reach A or B, review the thresholds in `SKILL.md` with the user rather than loosening the evidence rules.

## Explainability

Every scored lead includes:
- Points per dimension and the source(s) behind each non-zero score.
- Evidence summary.
- Unknowns and conflicting information.
- Last researched date.
- Recommended next research or sales action.

## Service-fit examples (customize per seller)

- Healthcare CRM: clinic/hospital/practice operations; appointment workflows; multi-branch operations; publicly evidenced patient-management requirements.
- Accounting/ERP/e-invoicing: businesses or firms with finance operations matching the offering; confirm the jurisdiction's current e-invoicing rules before making any claim.
- Real-estate software: agencies/property managers with listing, property, tenant or customer workflows.
- Custom applications/websites: a demonstrable digital product, workflow or web requirement.
- AI/automation: a repetitive, documented workflow or a stated automation initiative.

These are research hypotheses and fit indicators, not proof that a prospect is dissatisfied or buying.
