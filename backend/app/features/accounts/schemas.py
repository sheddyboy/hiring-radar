from app.auth import CurrentUser


class MeOut(CurrentUser):
    # True when the API replays recorded results (DEMO_MODE=replay), so the
    # app can say that runs cost nothing and touch no real sites.
    demo_mode: bool
    # True in replay when DEMO_LIVE_LLM sends the generative steps to OpenAI,
    # so the banner does not claim nothing is charged.
    demo_live_llm: bool
    # True when this user may see people features (setting on and demo org).
    people_features: bool
