# 03 - Phone Number

Goal: a free (or nearly free) number for the WhatsApp business line.

## Options
| Option | Cost | Use | Notes |
|---|---|---|---|
| Meta test number | Free | Development | Messages up to 5 verified recipients. Cannot be used for production. |
| Google Voice | Free | Production candidate | VoIP number. See risks below. |
| Twilio / Telnyx | ~$1-1.15/month | Fallback | Reliable verification, number stays yours. |
| Existing prepaid SIM | SIM cost | Alternative | Real mobile number, SMS verification works. |

## Recommended path
1. Build and test everything on the **Meta test number**.
2. Get a **Google Voice** number and try to register it for production.
3. If verification fails or the number is later reclaimed, switch to Twilio/Telnyx.

## Verifying Google Voice with the Cloud API
Meta verifies a number by SMS or voice call, then requires a **6-digit two-step PIN**. Meta rates SMS codes to VoIP numbers "not recommended" and voice codes "standard", so request the **voice call** code.

1. Create a Google Voice number (needs a US Google account and an existing US mobile or landline for Google's own verification).
2. Add the number in Meta WhatsApp Manager > Phone numbers. Choose **voice call** verification.
3. Answer in Google Voice, enter the code.
4. Set the two-step PIN and store it in the team password manager.
5. Set the display name; it needs Meta approval.
6. Update `WHATSAPP_PHONE_NUMBER_ID` to the new number's id.

## Risks and mitigations
- **Number is not usable in the WhatsApp phone app** once registered on the Cloud API. Use a number that has never been on WhatsApp, or delete that WhatsApp account first.
- **Google can reclaim inactive Google Voice numbers.** Place a call or send a text from the number monthly. Calendar reminder.
- **Verification may be refused for VoIP.** Fall back to Twilio/Telnyx; no code change needed beyond the phone number id.
- **Losing the PIN** blocks changes. Store it securely.
- Staff phones that message the line are separate from this number; each staff member's own WhatsApp number goes in `config/users.yaml`.
