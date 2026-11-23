"""Tavily was replaced by Exa in slices 26a to 26d; nothing may bring it back."""

import importlib.util
from pathlib import Path

from app.config import Settings

APP = Path(__file__).parents[1] / "app"


def test_tavily_search_module_is_gone() -> None:
    assert importlib.util.find_spec("app.integrations.search") is None
    assert "tavily_api_key" not in Settings.model_fields


def test_app_code_never_calls_tavily() -> None:
    for path in APP.rglob("*.py"):
        text = path.read_text()
        assert "api.tavily.com" not in text, path
        assert "search_web" not in text, path
