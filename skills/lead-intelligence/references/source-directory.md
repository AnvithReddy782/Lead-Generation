# Source Directory and Selection Policy

This document is a policy and source-category guide, not an assertion that every source is available or free.

## Preferred source hierarchy

1. Official company website or company-controlled profile.
2. Relevant official government/regulator register.
3. Official professional/industry association.
4. Licensed B2B data provider with documented permitted use.
5. Reputable public business directory.
6. Search engine result used for discovery only; validate against a primary source.

## Source evaluation checklist

Before using a source, record:
- Does its terms/API permit this use?
- Does it permit automated collection?
- Are commercial prospecting and storage permitted?
- Are there rate limits or attribution requirements?
- Does the source provide provenance and update dates?
- Does it expose professional/business data or personal data?
- Are regional privacy/marketing rules relevant?
- Is the source reliable for this field and region?
- Is the data already present, making a paid lookup unnecessary?

## Google Maps / Places
Use official APIs or permitted interfaces. Review current pricing, field-specific billing, terms, attribution, storage, and caching restrictions before implementation. Do not treat Places data as an unrestricted exportable database. Avoid scraping Google Maps pages.

## LinkedIn
Use official APIs or authorized integrations within their permissions. Do not scrape LinkedIn pages or use tools that bypass access controls or platform restrictions. Public visibility does not itself authorize bulk extraction.

## Facebook / Instagram
Use official APIs and permissions for eligible pages and data. Do not scrape personal profiles or bypass platform controls.

## Company websites
Respect robots directives where applicable, site terms, rate limits, and applicable law. Crawl only pages needed for business research. Identify the crawler where appropriate, throttle requests, avoid login-only content, and stop on blocks or access restrictions.

## Paid data providers
Before a lookup:
1. Check whether the record already exists.
2. Confirm the provider's permitted purpose and regional coverage.
3. Estimate credits/cost.
4. Obtain user approval if spending was not already authorized.
5. Store provider name, returned timestamp, and confidence/status.
6. Do not assume provider data is correct or consented for outreach.

## Prohibited practices
- CAPTCHA solving or bypass.
- Credential sharing or account impersonation.
- Circumventing paywalls, login walls, technical restrictions, or rate limits.
- Scraping against source terms.
- Buying or using unlawfully obtained personal data.
- Reconstructing hidden personal contact details.
- Sending unsolicited campaigns without required compliance checks and authorization.
