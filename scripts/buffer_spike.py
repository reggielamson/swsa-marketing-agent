#!/usr/bin/env python3
"""M1 Buffer spike: upload a video to Buffer and create DRAFT posts (never published).

Usage: .venv/bin/python scripts/buffer_spike.py path/to/clip.mp4 [--asset-id ID] [--only instagram,facebook,tiktok]

Reads BUFFER_* from .env. Prints ids and statuses only, never the API key.
Drafts are created with saveToDraft=true; delete them in Buffer afterwards.
"""

import argparse
import base64
import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.buffer.com"
UPLOADS = "https://uploads.buffer.com"


def load_env() -> dict[str, str]:
    env = {}
    for line in (ROOT / ".env").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


ENV = load_env()
KEY = ENV["BUFFER_API_KEY"]
ORG = ENV["BUFFER_ORGANIZATION_ID"]
H = {"Authorization": f"Bearer {KEY}"}


def b64(s: str) -> str:
    return base64.b64encode(s.encode()).decode()


def upload_file(path: Path) -> dict:
    data = path.read_bytes()
    r = httpx.post(
        f"{UPLOADS}/uploads",
        headers={
            **H,
            "Tus-Resumable": "1.0.0",
            "Content-Type": "application/offset+octet-stream",
            "Upload-Length": str(len(data)),
            "Upload-Metadata": f"filename {b64(path.name)},organizationId {b64(ORG)}",
        },
        content=data,
        timeout=120,
    )
    print(f"upload: HTTP {r.status_code}, ratelimit={r.headers.get('ratelimit')}")
    r.raise_for_status()
    return r.json()


def gql(query: str) -> dict:
    r = httpx.post(API, headers=H, json={"query": query}, timeout=60)
    print(f"graphql: HTTP {r.status_code}, ratelimit={r.headers.get('ratelimit')}")
    return r.json()


CAPTION = "TEST DRAFT from the SWSA agent spike - please ignore and delete. #skijumping"

# Per-network metadata, confirmed against the live schema (see docs/05).
METADATA = {
    "instagram": "instagram: { type: reel, shouldShareToFeed: true }",
    "facebook": "facebook: { type: reel }",
    "tiktok": 'tiktok: { title: "SWSA test", isAiGenerated: true }',
}
CHANNELS = {
    "instagram": ENV["BUFFER_CHANNEL_INSTAGRAM"],
    "facebook": ENV["BUFFER_CHANNEL_FACEBOOK"],
    "tiktok": ENV["BUFFER_CHANNEL_TIKTOK"],
}


def create_draft(service: str, asset_id: str) -> dict:
    q = f"""
    mutation {{
      createPost(input: {{
        text: {json.dumps(CAPTION)}
        channelId: {json.dumps(CHANNELS[service])}
        schedulingType: automatic
        mode: addToQueue
        saveToDraft: true
        assets: [{{ video: {{ id: {json.dumps(asset_id)} }} }}]
        metadata: {{ {METADATA[service]} }}
      }}) {{
        ... on PostActionSuccess {{ post {{ id text status assets {{ id source }} }} }}
        ... on MutationError {{ message }}
      }}
    }}"""
    return gql(q)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("clip", nargs="?")
    ap.add_argument("--asset-id")
    ap.add_argument("--only", default="instagram,facebook,tiktok")
    a = ap.parse_args()

    asset_id = a.asset_id
    if not asset_id:
        asset = upload_file(Path(a.clip))
        print(
            "asset:",
            json.dumps({k: asset.get(k) for k in ("id", "type", "status", "size", "video")}),
        )
        asset_id = asset["id"]

    rc = 0
    for svc in a.only.split(","):
        print(f"\n--- {svc}")
        res = create_draft(svc, asset_id)
        print(json.dumps(res, indent=2)[:1500])
        if res.get("errors") or "message" in ((res.get("data") or {}).get("createPost") or {}):
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
