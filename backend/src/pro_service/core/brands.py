"""Display names for service keys (used for logos, review grouping and search)."""

SERVICE_NAMES: dict[str, str] = {
    "canva": "Canva",
    "figma": "Figma",
    "adobe": "Adobe CC",
    "autodesk": "Autodesk",
    "capcut": "CapCut",
    "prime": "Prime Video",
    "chatgpt": "ChatGPT",
    "gemini": "Gemini",
    "claude": "Claude",
    "perplexity": "Perplexity",
    "midjourney": "Midjourney",
    "duolingo": "Duolingo",
    "expressvpn": "ExpressVPN",
    "icloud": "iCloud+",
}


def service_name(key: str) -> str:
    return SERVICE_NAMES.get(key, key.replace("-", " ").replace("_", " ").title())
