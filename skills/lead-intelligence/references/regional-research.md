# Regional Research Playbook

## Region-first search

Always treat geography as an explicit filter, not a vague keyword. Record:
- Country
- State/emirate/province
- City
- District/area, if needed
- Branch address and parent-company relationship
- Source and date for location

Do not infer a company's headquarters from one branch address. Distinguish registered office, headquarters, branch, service area, and mailing address.

## Initial market configuration

### United Arab Emirates
Potential filters:
- Emirate: Abu Dhabi, Dubai, Sharjah, Ajman, Umm Al Quwain, Ras Al Khaimah, Fujairah.
- City/area as selected by the user.
- Industry and licensed business category where authoritative public data is available.

Research considerations:
- Prefer official company pages, relevant government/regulator registers, professional associations, and reputable directories.
- Do not imply that a business is licensed or active unless an authoritative source supports it.
- UAE personal-data, telemarketing, and electronic-marketing requirements may apply. Flag compliance review; do not provide legal conclusions.

### India
Potential filters:
- State/union territory, city, district, and pin code if provided.
- Industry and company type.
- Registered office versus operating location.

Research considerations:
- Prefer official company websites, relevant public corporate/regulatory records, professional associations, and reputable directories.
- Do not infer GST, incorporation, or registration status without an authoritative record.
- Applicable privacy, telecom, and commercial communication rules may apply. Flag compliance review.

## Rules to flag for compliance review

Name the relevant rules in the report so a reviewer knows what to check. This is a pointer list, not legal advice. Check the current text, implementing regulations and any updates before relying on it.

**UAE**
- Federal Decree-Law No. 45 of 2021 on the Protection of Personal Data (PDPL) and its implementing regulations.
- Free zones with their own data-protection law: DIFC (Data Protection Law No. 5 of 2020) and ADGM (Data Protection Regulations 2021).
- Telemarketing rules (Cabinet Resolution No. 56 of 2024): permitted calling hours, licensed numbers, do-not-call registry, consent and opt-out handling.
- TDRA rules for commercial SMS/messages and platform rules for WhatsApp Business (opt-in).

**India**
- Digital Personal Data Protection Act, 2023 and its rules as notified.
- TRAI Telecom Commercial Communications Customer Preference Regulations (TCCCPR), 2018: registered headers/templates for commercial SMS and calls, and the national do-not-disturb preference registry.
- Platform rules for WhatsApp Business and LinkedIn messaging.

Record in `compliance.jurisdiction` which set applies, and leave `compliance.outreach_approval` as `not_reviewed` until a person has checked.

## Search design

Build targeted query combinations:
- `industry + city + business category`
- `service use case + industry + region`
- `company type + region + official website`
- `decision-maker role + company + region`

Search in local spellings/languages where useful, but preserve original names and add normalized English transliterations separately. Do not translate legal entity names as if the translation were official.

## Regional data quality

- Normalize country codes and phone formats without claiming a number is active.
- Preserve original phone value and normalized value separately.
- Store address as returned and a normalized address separately.
- Keep local-language company names where present.
- Track source coverage by city/industry so gaps are visible.
- Avoid treating directory coverage as a complete census of businesses.
