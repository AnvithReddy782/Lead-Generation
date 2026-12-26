# Workflow: Company Discovery

## Inputs
Required: offering, country/region, target industry/category.
Optional: company size, business type, quantity, exclusions, sources, output format.

## Steps
1. Restate the target filters and note assumptions.
2. Build focused searches by city/category and use permitted sources.
3. Capture company name, official domain, business category, location, description, source, and retrieval date.
4. Open/inspect primary company pages where possible.
5. Resolve duplicates: set `dedupe_key` to the normalized domain (lowercase, no `www.`, no path); when there is no domain, use normalized name + city. Never merge on similar names alone.
6. Preserve branches as locations linked to parent companies.
7. Exclude out-of-region, clearly irrelevant, duplicate, inactive (only if evidenced), or prohibited-source records.
8. Mark incomplete records for further research instead of guessing.
9. Provide a source coverage summary and remaining gaps.

## Completion criteria
A discovered company (`status: discovered`) must have a name, target-region evidence, a source, and a discovery date. A company is not “qualified” merely because it was discovered.
