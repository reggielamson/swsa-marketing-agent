"""Channel routing and caption limits (docs/05). Enforced in code, not just in the prompt."""

CHANNELS = ("instagram", "facebook", "tiktok")
LIMITS = {"instagram": 2200, "facebook": 5000, "tiktok": 2200}


class NeedsMedia(Exception):
    """No media and the user has not agreed to a Facebook-only post."""


def route(media_kind: str | None, text_only_ok: bool = False) -> list[str]:
    """Video -> IG (Reel) + FB + TikTok. Image -> IG + FB. No media -> FB only, if agreed."""
    if media_kind == "video":
        return list(CHANNELS)
    if media_kind == "image":
        return ["instagram", "facebook"]
    if text_only_ok:
        return ["facebook"]
    raise NeedsMedia(
        "No media is attached. Instagram needs an image or video and TikTok needs a video. "
        "Ask the user to send an image or video; only if they decline, retry with "
        "text_only_ok=true for a Facebook-only post."
    )


def label(channel: str, media_kind: str | None) -> str:
    if channel == "instagram" and media_kind == "video":
        return "Instagram (Reel)"
    if channel == "facebook" and media_kind == "video":
        return "Facebook (Reel)"
    return channel.capitalize() if channel != "tiktok" else "TikTok"


def caption_length(channel: str, text: str) -> int:
    """Buffer counts UTF-16 code units; Instagram also counts each line break as 2."""
    n = len(text.encode("utf-16-le")) // 2
    return n + text.count("\n") if channel == "instagram" else n


def caption_problems(channels: list[str], text: str) -> list[str]:
    out = []
    for ch in channels:
        n = caption_length(ch, text)
        if n > LIMITS[ch]:
            out.append(f"{ch} allows {LIMITS[ch]} characters; this caption counts {n}")
    return out
