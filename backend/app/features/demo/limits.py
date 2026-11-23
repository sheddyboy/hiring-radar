"""What demo replay mode can run. Discovery, its preview and enrichment need
recordings that slice 27c adds; llm_demo is a live smoke test."""

from app.config import get_settings

UNSUPPORTED_KINDS = ("discovery", "enrich", "llm_demo")
UNAVAILABLE = "Not available in the demo yet: this replays recorded results only"


def demo_refuses(kind: str) -> bool:
    return get_settings().demo_mode == "replay" and kind in UNSUPPORTED_KINDS
