"""What demo replay mode can run, and which server serves which org.

Since slice 27c replay answers discovery, its preview and enrichment too
(replay_websets, sites); only llm_demo, a live smoke test, is refused.

LIVE_LLM_NODES are the generative steps that call OpenAI for real in replay
when DEMO_LIVE_LLM is on (slice 28), so a recorded demo shows real generation
on fictional data. Each new generative node adds its name here, with a replay
answer in replay_llm for runs without a key.

A worker only claims runs for orgs of its own mode (accounts.mode_org_ids), so
a run started on the other kind of server would wait forever. wrong_server()
refuses it up front instead."""

from app.config import get_settings

UNSUPPORTED_KINDS = ("llm_demo",)
UNAVAILABLE = "Not available in the demo yet: this replays recorded results only"
DEMO_ON_LIVE = (
    "The demo workspace runs on the demo server, which replays fictional data. "
    "Open the demo at its own address to run this."
)
REAL_ON_DEMO = "This server only runs the demo workspace."


def demo_refuses(kind: str) -> bool:
    return get_settings().demo_mode == "replay" and kind in UNSUPPORTED_KINDS


def wrong_server(org_is_demo: bool) -> str | None:
    # Why this server cannot run work for the caller's org, or None.
    replay = get_settings().demo_mode == "replay"
    if org_is_demo and not replay:
        return DEMO_ON_LIVE
    if replay and not org_is_demo:
        return REAL_ON_DEMO
    return None


LIVE_LLM_NODES = (
    "hiring_manager",
    "candidate_match",
    "outreach_draft",
    "follow_up_draft",
    "reply_classify",
    "discovery_plan",
    "score_fit",
    "enrich_company",
)


def live_llm(node: str) -> bool:
    return get_settings().demo_live_llm and node in LIVE_LLM_NODES
