"""Select playback instructions; no player or network side effects."""
def select_playback(channel, resolution, validated_urls=()):
    state = resolution.get("state")
    if state in ("playing", "switch") and resolution.get("video_id"):
        return {"type": "youtube", "video_id": resolution["video_id"]}
    if state == "unknown":
        return {"type": "hold", "reason": "temporary_lookup_failure"}
    for source in channel.get("sources", []):
        url = source.get("url", "")
        if (source.get("authorized") is True
                and source.get("distribution_status") == "approved"
                and url.startswith("https://") and url in validated_urls):
            return {"type": "iptv", "url": url}
    return {"type": "waiting", "retry_seconds": resolution.get("retry_seconds", 3600)}
