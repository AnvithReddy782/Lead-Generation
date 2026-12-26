# B2B Message Templates

Use only after checking the channel, consent/lawful basis, `outreach_permission` and approved company claims. Replace every placeholder and verify every personalization point before sending. `[Seller company]` and the signature come from the `seller` block in `SKILL.md`.

Numbering matches the message types in `references/message-playbook.md`.

**Opt-out line** (include on every first-touch, follow-up, re-engagement and marketing message; adapt to the channel):
> If you'd prefer not to hear from us, just reply "no thanks" and we won't contact you again.

## 1. First-touch email
**Subject:** Exploring [relevant business area] at [Company]

Hello [Name],

I'm [Your Name] from [Seller company]. We work with businesses on [relevant, accurate service area].

I came across [verified company fact/source context] and thought it may be relevant to understand how your team currently approaches [workflow/topic].

Would you be open to a brief conversation to see whether there is any area where we could be useful?

Regards,  
[Signature]

[Opt-out line]

### 1a. Short professional introduction (email or message)
Hello [Name], I'm [Your Name] from [Seller company]. We help businesses with [specific service]. I wanted to understand whether [relevant workflow] is something your team is currently reviewing. Would a short conversation be useful? [Opt-out line]

## 2. Warm introduction / referral
Only when the referral is real and the referrer agreed to be named.

**Subject:** [Referrer name] suggested we speak

Hello [Name],

[Referrer name] at [Referrer company] suggested I get in touch, as you mentioned [what the referrer actually said, confirmed with them].

I'm [Your Name] from [Seller company]; we work on [relevant service]. Would a 20-minute call in the next couple of weeks be useful?

Regards,  
[Signature]

[Opt-out line]

## 3. LinkedIn connection note and follow-up
Use only where platform rules permit; no automated bulk messaging.

**Connection note (under 300 characters):**
Hello [Name], I came across your profile while researching [industry/company context]. I work with [Seller company] on [relevant area] and would be glad to connect.

**Follow-up after accepting:**
Thanks for connecting, [Name]. I noticed [verified fact]. If [workflow] is something your team is looking at, I'd be happy to share how others approach it. No problem at all if it's not relevant.

## 4. WhatsApp Business message
Only where contact through this channel is permitted (prior opt-in or an existing business relationship, per local rules). Never send bulk unsolicited messages.

Hello [Name], this is [Your Name] from [Seller company]. [Truthful reason for contacting them]. We work on [relevant service]. If this is relevant to your role, could we arrange a brief conversation? If this isn't the right contact, please let me know. Reply STOP and we won't message you again.

## 5. Call opening and voicemail
Check local telemarketing rules (permitted hours, do-not-call registers) before calling.

**Call opening:**
"Hello [Name], this is [Your Name] from [Seller company]. I'm calling because [truthful, specific reason]. Is now an OK time for two minutes, or would another time suit you better?"

If they say no: thank them, ask whether a later time or email is better, and record any opt-out.

**Voicemail (under 30 seconds):**
"Hello [Name], this is [Your Name] from [Seller company]. I'm calling about [topic, one line]. I'll also send a short email. If it's of interest, you can reach me on [number]. Thank you."

## 6. Post-call thank-you and recap
Hello [Name],

Thank you for taking the time to speak with me today. I understood that your team is currently [prospect-confirmed summary].

As discussed, I'll [agreed action] by [date]. Please let me know if I have missed or misunderstood anything.

Regards,  
[Signature]

## 7. Meeting / demo invitation and confirmation

**Invitation:**
**Subject:** [Agreed topic] – proposed times

Hello [Name],

Following our conversation, I'd like to suggest a [length]-minute [meeting/demo] on [agreed topic]. Would [option 1] or [option 2] ([time zone]) work for you? Please feel free to invite [relevant colleagues].

Regards,  
[Signature]

**Confirmation:**
**Subject:** Confirmation: [Meeting topic] – [Date]

Hello [Name],

Thank you for agreeing to meet. This is to confirm our discussion on [date/time/time zone] regarding [agreed topic].

We plan to cover [2–3 relevant agenda points]. Please let me know if there is anything specific you would like us to prepare.

Regards,  
[Signature]

## 8. Proposal submission
**Subject:** Proposal for [agreed requirement] – [Company]

Hello [Name],

Thank you for sharing your requirements. Please find attached our proposal covering [prospect-confirmed scope].

The proposal includes [brief accurate summary]. We would be happy to walk you through the scope and address any questions.

Regards,  
[Signature]

## 9. Proposal follow-up
Hello [Name],

I wanted to follow up on the proposal shared on [date] for [agreed requirement]. Have you had a chance to review it?

If useful, we can arrange a short discussion to clarify the scope or any questions from your team.

Regards,  
[Signature]

## 10. No-response follow-up
Hello [Name],

Just following up on my earlier message regarding [topic]. If this is not a current priority, no problem. Please let me know whether it would be better to reconnect at another time.

Regards,  
[Signature]

[Opt-out line]

## 11. Re-engagement (after a pause, with a genuine new reason)
Only with a real, dated reason (new offering relevant to them, a public development at their company, or a time they asked you to reconnect).

Hello [Name],

When we last spoke in [month], you mentioned [prospect-confirmed point / agreed reconnect time]. [Genuine new reason, verified.] Would it be worth a short conversation now?

Regards,  
[Signature]

[Opt-out line]

## 12. Close-the-loop
Hello [Name],

I don't want to keep filling your inbox, so I'll close the loop for now. If [topic] becomes relevant in the future, you're welcome to reach out.

Thank you for your time.

Regards,  
[Signature]

## 13. Opt-out acknowledgement
Hello [Name],

Understood. We will stop sending further outreach to this contact. [If required locally: confirm the channel(s) covered.]

Regards,  
[Signature]

After sending, set `outreach_permission: opted_out` and add the contact to the suppression list.

## Pre-send checklist
- Is the company fact accurate and sourced?
- Is the recipient's name/title current (within `freshness_months`)?
- Is the reason for contact genuine?
- Is every service claim approved and accurate?
- Is the CTA clear and low-pressure?
- Is the channel permitted, and is `outreach_permission` = `permitted`?
- Is the opt-out line included where needed?
- Are all placeholders completed?
- Has a person approved sending?
