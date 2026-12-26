# 05 - Social Posting via Buffer

## API
Buffer's public **GraphQL API** (https://developers.buffer.com). Auth with `BUFFER_API_KEY` as a bearer token. Free accounts get 1 API key. Posts are created with the `createPost` mutation; `saveToDraft: true` creates a draft instead of publishing.

Exact schema, field names, and per-network metadata must be confirmed against the live docs in the M1 spike. The examples below are illustrative.

## Channel routing
| Post contents | Channels |
|---|---|
| Video | Instagram (Reel) + Facebook + TikTok |
| Image(s) | Instagram + Facebook |
| No media | Ask the user for an image. If declined, Facebook only (Instagram requires media; TikTok requires video). |

Channel ids come from `BUFFER_CHANNEL_INSTAGRAM`, `BUFFER_CHANNEL_FACEBOOK`, `BUFFER_CHANNEL_TIKTOK`. One `createPost` call per channel; record each result separately so partial failures are visible.

## Media (confirmed in the M1 spike, 2026-12-25)
Media must be **uploaded to Buffer first**; `createPost` references the returned asset `id`, never a URL. Buffer stores the asset for as long as a post or draft uses it, so the old "our URL must stay live until publish" constraint **does not apply**. The droplet's `/media` files only need to live until the upload finishes (keep the 30-day retention as a safety net).

1. **Upload** (needs the `assets:write` scope; API keys created before 2026-12-03 lack it, and ours has it): `POST https://uploads.buffer.com/uploads` with tus headers (`Tus-Resumable: 1.0.0`, `Content-Type: application/offset+octet-stream`, `Upload-Length`, `Upload-Metadata: filename <b64>,organizationId <b64>`) and the file as the body. Up to 100 MB in one request (bigger needs a tus client). Reply `201` with the asset: `id`, `type`, `status: ready`, `video { width, height, durationMs, ... }`. A file upload is `ready` immediately; no polling needed.
2. Alternative: `POST /uploads/url` with `{url, metadata:{filename, organizationId}}` (Buffer downloads it; `200` or `202 processing`, then poll the `assets` query, which also needs `assets:read`). Not needed: we upload the bytes directly.
3. **Attach**: `assets: [{ video: { id } }]` or `[{ image: { id } }]` in `createPost`.

Limits: image 40 MB (jpg/png/webp/heic/avif), GIF 15 MB, video 1 GB (mp4/mov/m4v/avi/webm). One asset can be reused across several posts, so upload once and create one post per channel.

## Draft request (confirmed working)
One `createPost` per channel, same asset id. `saveToDraft: true` returns `status: "draft"`; nothing is published.
```graphql
mutation {
  createPost(input: {
    text: "<caption>"
    channelId: "<id>"
    schedulingType: automatic
    mode: addToQueue
    saveToDraft: true
    assets: [{ video: { id: "<asset id>" } }]
    metadata: { instagram: { type: reel, shouldShareToFeed: true } }
  }) {
    ... on PostActionSuccess { post { id text status assets { id source } } }
    ... on MutationError { message }
  }
}
```
Per-network `metadata` that worked for a video: Instagram `{ instagram: { type: reel, shouldShareToFeed: true } }` (read back as `reel`), Facebook `{ facebook: { type: reel } }`, TikTok `{ tiktok: { title: "...", isAiGenerated: true } }` (input type `TikTokPostMetadataInput`; fields `title`, `isAiGenerated`, `isBrandedContent`, `isBrandOrganic`). Instagram and Facebook metadata `type` is required; for images use `type: post`. For "publish now" drop `saveToDraft` and use `mode: shareNow`. Always request `... on MutationError { message }`: validation failures come back there, not in `errors`.

The spike script is `scripts/buffer_spike.py`.

### In the app (M3)
`app/buffer.py` sends the mutation with GraphQL **variables** (the caption is never spliced into the query string), uploads the file once and reuses the asset id for every channel, and retries network errors, 429 and 5xx up to 3 times with backoff. Approved posts use `mode: shareNow` when `BUFFER_SAVE_TO_DRAFT=false`, otherwise `saveToDraft` drafts. The executor reports each channel's result separately, so a TikTok failure does not hide an Instagram success.
Unverified against the live API: the variables form of the mutation, and TikTok with no `metadata` (the spike sent `title`/`isAiGenerated`; the docs say a title only applies to photo posts).

## Per-network notes
- **Instagram:** media required; video becomes a Reel. First-comment support may not persist (open Buffer roadmap item) - put hashtags in the caption.
- **Facebook:** text-only allowed.
- **TikTok:** needs at least one image or video (up to 35 images or one video). Caption limit 2,200 with a video. Because we upload to Buffer, no domain verification on our side was needed for the draft. `isAiGenerated`, `isBrandedContent` and `isBrandOrganic` are exposed.
- Limits: Instagram 2,200 (each line break counts 2, emoji count 2), Facebook 5,000, TikTok 2,200 with a video. Trim captions to each network's limit; the draft tool validates this.

## Scheduling
Default is post now after approval. The user may say "schedule for 9am tomorrow"; the agent passes a schedule time (time zone from config, default business local time).

## Errors
Retry network/5xx with backoff (max 3). GraphQL errors are surfaced to the user in plain language along with which channels succeeded.

## M1 spike checklist
- [x] Create draft posts for IG, FB, TikTok (done 2026-12-25 with an uploaded 8 s, 1080x1920 test clip; all three returned `status: draft`).
- [x] TikTok URL/domain question: moot, media is uploaded to Buffer rather than pulled from our URL. (Whether TikTok accepts the post at publish time is untested; drafts are not sent to the network.)
- [x] IG video becomes a Reel: yes with `type: reel` (read back as `reel`).
- [x] Field names and response shape confirmed; doc updated.
- [x] Rate limits: response headers showed 1,500 per 15 min, 6,000 per 24 h and 30,000 per 30 days for this key; the upload endpoint allows 30 per minute. Far above our needs. No post limit was hit.
- [ ] Not tested: image upload, text-only Facebook draft, `shareNow` and scheduled posts (these publish, so they were left out).
