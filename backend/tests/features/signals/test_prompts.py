from app.features.signals.prompts import extract_signals, match_articles


def test_signal_prompts_ask_for_roles_only() -> None:
    article = {
        "url": "https://acmepay.co.uk/news",
        "published_at": "2026-01-01",
        "text": "x",
    }
    extract = extract_signals("Acme Pay", "acmepay.co.uk", [article], [])
    match = match_articles("Acme Pay", "acmepay.co.uk", "", [article])
    assert "Never name a person" in extract[0].content
    assert "names no person" in match[0].content
