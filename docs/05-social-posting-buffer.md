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

## Media
Buffer fetches media from a **public URL** and the URL must stay live until the post actually publishes. The droplet serves files at `PUBLIC_BASE_URL/media/<id>.<ext>`. Do not delete media until the post is confirmed published (and for scheduled posts, until after the schedule time). Retention: keep 30 days.

> **Update from Buffer's docs (to confirm in the M1 spike):** the API appears to use an upload step. Media is uploaded to `https://uploads.buffer.com` (either a direct upload or `POST /uploads/url` with our public URL, plus `organizationId`), then polled until `status: ready`, and `createPost` references the returned asset **id** (`assets: [{ video: { id } }]`), not a URL. If so, Buffer copies the file once and the "URL must stay live until publish" constraint does not apply. Instagram needs `metadata: { instagram: { type: post|reel|story, shouldShareToFeed } }`; TikTok takes `metadata: { tiktok: { title, isAiGenerated } }`. Limits: image 10 MB, video 1 GB. The `assets:write` scope is needed. Update this doc and the example below after the spike.

## Illustrative request
```graphql
mutation {
  createPost(input: {
    channelId: "<id>",
    text: "<caption>",
    assets: { videos: [{ url: "https://agent.example.com/media/abc.mp4" }] },
    schedulingType: automatic,
    mode: shareNow
  }) { ... }
}
```

## Per-network notes
- **Instagram:** media required; video becomes a Reel. First-comment support may not persist (open Buffer roadmap item) - put hashtags in the caption.
- **Facebook:** text-only allowed.
- **TikTok:** video only. Buffer pulls video from a URL; the domain may need verifying in TikTok's developer dashboard. TikTok disclosure settings may not be exposed by the API.
- Trim captions to each network's limit; the draft tool validates this.

## Scheduling
Default is post now after approval. The user may say "schedule for 9am tomorrow"; the agent passes a schedule time (time zone from config, default business local time).

## Errors
Retry network/5xx with backoff (max 3). GraphQL errors are surfaced to the user in plain language along with which channels succeeded.

## M1 spike checklist
- [ ] Create draft posts for IG, FB, TikTok using a media URL on the droplet.
- [ ] Confirm TikTok accepts the URL (domain verification needed?).
- [ ] Confirm IG video becomes a Reel.
- [ ] Confirm field names and response shape; update this doc.
- [ ] Confirm rate limits and free-plan posting limits.
