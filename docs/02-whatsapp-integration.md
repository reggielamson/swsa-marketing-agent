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

Media download: `GET /{media_id}` returns `{url, mime_type, file_size}`; the URL is short-lived and must be fetched with the bearer token. It is streamed to `MEDIA_DIR/<random 32-char id>.<ext>` (via a `.part` file) with a size cap. Accepted types: `image/jpeg`, `image/png`, `video/mp4`, `video/3gpp`; the MIME type must match the message type and the file's first bytes must match (JPEG, PNG, or an MP4 `ftyp` box). Anything else is refused with a plain-language reply and nothing is kept.

Implemented in `app/gateway.py` (pipeline), `app/media.py`, `app/whatsapp.py` (client).

### Inbound pipeline (M2)
1. Verify signature, return 200, process in a background task.
2. Sender not in `users.yaml`: audit-log `rejected_sender` (type only), no reply, no download.
3. Insert into `messages` by `wa_message_id`; a duplicate stops processing.
4. Media: download, validate, store, link to the message row.
5. Hand an `InboundEvent` to the handler. In M2 the handler is a stub that echoes/acknowledges; M3 replaces it with the agent.

## Outbound
- Plain text replies.
- **Interactive reply buttons** (max 3): Approve, Edit, Cancel. Button ids encode the pending action id, e.g. `approve:<id>`.
- Previews of media are sent as image/video messages with a caption.

## 24-hour window and cost
Replies within 24 hours of the user's last message are free-form and, for this use case, effectively free. The design keeps all messages as replies. If a long approval wait passes 24 hours, the agent does not message first; it waits for the user. Template messages (paid) are out of scope for v1.

## Limits to design around
- Text body max 4096 characters. Split long messages.
- Reply buttons: title max 20 chars, max 3 buttons.
- Meta documents WhatsApp media limits of about 5 MB for images and 16 MB for video (from secondary sources; confirm in Meta's "Supported Media Types" table). The app's own cap is `MEDIA_MAX_BYTES`, 64 MB by default, so Meta's limits are the effective ones.
- Reply buttons: the payload shape is built to Meta's documented format but has not yet been exercised against the live API (first live use is M3).
