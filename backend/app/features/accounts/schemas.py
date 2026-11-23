from app.auth import CurrentUser


class MeOut(CurrentUser):
    # True when the API replays recorded results (DEMO_MODE=replay), so the
    # app can say that runs cost nothing and touch no real sites.
    demo_mode: bool
