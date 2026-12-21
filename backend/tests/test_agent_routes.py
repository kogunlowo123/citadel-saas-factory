"""Agent endpoints, with the backbone runtime substituted at its import seam."""

import sys
import types

import pytest


@pytest.fixture
def fake_backbone(monkeypatch):
    """Install stand-ins for the backbone modules the routes import lazily."""
    state = types.SimpleNamespace(
        run_result={}, run_error=None, browse_result={}, browse_error=None
    )

    class AgentSDK:
        async def run_agent(self, agent_id, prompt, context=None):
            if state.run_error:
                raise state.run_error
            return state.run_result

    async def handle_browse_request(tab_url, tab_content, user_query, router):
        if state.browse_error:
            raise state.browse_error
        return state.browse_result

    modules = {
        "backbone": types.ModuleType("backbone"),
        "backbone.runtime": types.ModuleType("backbone.runtime"),
        "backbone.runtime.agent_sdk": types.ModuleType("backbone.runtime.agent_sdk"),
        "backbone.runtime.browse_handler": types.ModuleType("backbone.runtime.browse_handler"),
        "backbone.runtime.model_client": types.ModuleType("backbone.runtime.model_client"),
    }
    modules["backbone.runtime.agent_sdk"].AgentSDK = AgentSDK
    modules["backbone.runtime.browse_handler"].handle_browse_request = handle_browse_request
    modules["backbone.runtime.model_client"].ModelRouter = type("ModelRouter", (), {})
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    return state


async def test_run_agent_returns_runtime_result(client, fake_backbone):
    fake_backbone.run_result = {
        "status": "ok",
        "output": "done",
        "model_used": "m",
        "tier": "cheap_fast",
    }
    response = await client.post("/agent/run", json={"agent_id": "eng-api-designer", "prompt": "p"})
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "agent_id": "eng-api-designer",
        "output": "done",
        "model_used": "m",
        "tier": "cheap_fast",
    }


async def test_run_agent_maps_unknown_agent_and_runtime_failure(client, fake_backbone):
    fake_backbone.run_error = KeyError("nope")
    missing = await client.post("/agent/run", json={"agent_id": "nope", "prompt": "p"})
    assert missing.status_code == 404
    fake_backbone.run_error = RuntimeError("provider down")
    failed = await client.post("/agent/run", json={"agent_id": "x", "prompt": "p"})
    assert failed.status_code == 500
    assert "provider down" not in failed.text


async def test_browse_returns_answer_and_hides_internal_errors(client, fake_backbone):
    body = {"tab_url": "https://example.com", "tab_content": "text", "user_query": "what?"}
    fake_backbone.browse_result = {"status": "ok", "answer": "42", "model_used": "m"}
    ok = await client.post("/agent/browse", json=body)
    assert ok.json() == {
        "status": "ok",
        "answer": "42",
        "model_used": "m",
        "url": "https://example.com",
    }
    fake_backbone.browse_error = RuntimeError("secret detail")
    failed = await client.post("/agent/browse", json=body)
    assert failed.status_code == 500 and "secret detail" not in failed.text


async def test_browse_enforces_size_limits(client, fake_backbone):
    body = {"tab_url": "https://example.com", "tab_content": "x" * 20001, "user_query": "q"}
    assert (await client.post("/agent/browse", json=body)).status_code == 422
