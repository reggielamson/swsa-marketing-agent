# 02 - WhatsApp Integration

## Decision
Use the official **Meta WhatsApp Cloud API**. Unofficial libraries (whatsapp-web.js, Baileys) violate WhatsApp's terms and risk a permanent ban of the business number. Do not use them.

## Setup steps
1. Create a Meta Business account and verify the business (needed for production limits).
2. Create a Meta developer app, add the **WhatsApp** product.
3. Use the **free test number** Meta provides for development. Add up to 5 recipient numbers and verify each.
4. Create a **system user** in Business Settings, grant it the app and WhatsApp account, generate a **permanent token** (the API-setup page token expires in 24h).
5. Configure the webhook: callback `https://<PUBLIC_BASE_URL>/webhook`, verify token = `WHATSAPP_VERIFY_TOKEN`, subscribe to the `messages` field.
6. For production, register the real number (see [03-phone-number](03-phone-number.md)).

## Webhook
- `GET /webhook`: if `hub.mode=subscribe` and `hub.verify_token` matches, return `hub.challenge`.
- `POST /webhook`: verify `X-Hub-Signature-256` = HMAC-SHA256 of the raw body with `WHATSAPP_APP_SECRET`. Reject with 403 on mismatch. Return 200 quickly; process in the background.
- Meta retries on non-200, so dedupe on `messages[].id`.
- Ignore `statuses` events except for logging delivery failures.

## Inbound message types handled
| Type | Handling |
|---|---|
| `text` | passed to agent |
| `image`, `video` | download via media id, store, expose as media URL to agent |
| `interactive` (button reply) | mapped to Approve / Edit / Cancel on the pending action |
| other | reply that the type is unsupported |

Media download: `GET /{media_id}` returns a temporary URL; fetch it with the bearer token. Save to `MEDIA_DIR` as `<random 32-char id>.<ext>`.

## Outbound
- Plain text replies.
- **Interactive reply buttons** (max 3): Approve, Edit, Cancel. Button ids encode the pending action id, e.g. `approve:<id>`.
- Previews of media are sent as image/video messages with a caption.

## 24-hour window and cost
Replies within 24 hours of the user's last message are free-form and, for this use case, effectively free. The design keeps all messages as replies. If a long approval wait passes 24 hours, the agent does not message first; it waits for the user. Template messages (paid) are out of scope for v1.

## Limits to design around
- Text body max 4096 characters. Split long messages.
- Reply buttons: title max 20 chars, max 3 buttons.
- Video/image size caps apply (check current Meta docs before M2).
