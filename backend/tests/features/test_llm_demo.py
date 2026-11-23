from uuid import uuid4

from langchain_core.messages import AIMessage

from app.features.runs import llm_demo


class FakeLlm:
    async def ainvoke(self, messages):
        return AIMessage("An executive search firm recruits senior leaders.")


async def test_llm_demo_emits_reply_length_not_text(monkeypatch) -> None:
    events = []

    async def emit_event(conn, org_id, run_id, kind, message, data=None):
        events.append((kind, data))

    monkeypatch.setattr(llm_demo, "get_llm", lambda kind: FakeLlm())
    monkeypatch.setattr(llm_demo, "emit_event", emit_event)
    run = {"id": uuid4(), "org_id": uuid4(), "project_id": uuid4(), "kind": "llm_demo"}

    stats = await llm_demo.run(None, run)

    assert stats == {"llm_calls": 1}
    assert events == [("progress", {"reply_chars": 49})]
