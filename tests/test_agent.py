"""The agent loop and /chat with a scripted provider. No LLM is ever called."""

import json

import httpx
import pytest
from alembic import command
from fastapi.testclient import TestClient

from procurex import agent, api, providers, services
from procurex.agent import Reply, ToolCall


class FakeProvider:
    """Returns the scripted replies in order, repeating the last one."""

    def __init__(self, *replies: Reply) -> None:
        self.replies = list(replies)
        self.seen: list[list[dict]] = []  # the messages of every call

    def chat(self, system, messages, tools) -> Reply:
        self.seen.append(list(messages))
        return self.replies[min(len(self.seen), len(self.replies)) - 1]

    def tool_results(self, results) -> list[dict]:
        return [{"role": "tool", "content": content} for _, content in results]


def calls(name="run_sql", **arguments) -> Reply:
    return Reply("", [ToolCall("1", name, arguments)], {"role": "assistant"})


DONE = Reply("done", [], {"role": "assistant"})


@pytest.fixture(scope="module")
def engine(alembic_config):
    """The read-only engine on a migrated, empty database."""
    command.upgrade(alembic_config, "head")
    engine = services.readonly_engine()
    yield engine
    engine.dispose()


def test_runs_sql_and_returns_the_result_to_the_model(engine):
    provider = FakeProvider(calls(sql="SELECT 1.50 AS n"), DONE)
    answer = agent.ask(provider, engine, "q")
    assert answer.text == "done"
    assert answer.tool_runs[0].sql == "SELECT 1.50 AS n"
    sent = json.loads(provider.seen[1][-1]["content"])
    assert sent == {"columns": ["n"], "rows": [["1.50"]], "truncated": False}


def test_the_prompt_tells_the_model_how_to_join():
    assert "po_id INTEGER -> purchase_orders.id" in agent.system_prompt()


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        (calls(sql="DELETE FROM suppliers"), "SELECT"),
        (calls(sql="SELECT nope FROM suppliers"), "nope"),
        (calls(), "invalid call"),
        (calls("drop_everything"), "unknown tool"),
        (calls("get_anomalies", limit="many"), "invalid call"),
    ],
)
def test_bad_calls_go_back_to_the_model_as_errors(engine, reply, message):
    answer = agent.ask(FakeProvider(reply, DONE), engine, "q")
    assert answer.text == "done"
    assert message in answer.tool_runs[0].error


def test_no_anomaly_scores_is_said_out_loud(engine):
    answer = agent.ask(FakeProvider(calls("get_anomalies"), DONE), engine, "q")
    assert "may not have been computed" in answer.tool_runs[0].note


def test_tool_rounds_are_capped(engine):
    provider = FakeProvider(calls(sql="SELECT 1"))
    answer = agent.ask(provider, engine, "q")
    assert len(answer.tool_runs) == agent.MAX_TOOL_ROUNDS
    assert len(provider.seen) == agent.MAX_TOOL_ROUNDS + 1
    assert "could not finish" in answer.text


@pytest.fixture
def client(engine):
    api.app.dependency_overrides[api.get_engine] = lambda: engine
    yield TestClient(api.app)
    api.app.dependency_overrides.clear()


def use(provider) -> None:
    api.app.dependency_overrides[providers.get_provider] = lambda: provider


def test_chat_endpoint(client):
    use(FakeProvider(calls(sql="SELECT 1.50 AS n"), DONE))
    body = client.post("/chat", json={"question": "q"}).json()
    assert body["answer"] == "done"
    assert body["queries"][0]["sql"] == "SELECT 1.50 AS n"
    assert body["queries"][0]["rows"] == [["1.50"]]
    assert client.post("/chat", json={"question": ""}).status_code == 422


def test_chat_reports_an_unreachable_llm(client):
    # Port 9 has no server: the real provider fails to connect, no LLM involved.
    use(providers.OllamaProvider("none", host="http://127.0.0.1:9"))
    response = client.post("/chat", json={"question": "q"})
    assert response.status_code == 502
    assert "Ollama" in response.json()["detail"]


def test_an_ollama_timeout_is_a_provider_error(monkeypatch):
    def too_slow(**kwargs):
        raise httpx.ReadTimeout("too slow")

    provider = providers.OllamaProvider("none")
    monkeypatch.setattr(provider.client, "chat", too_slow)
    with pytest.raises(agent.ProviderError, match="too slow"):
        provider.chat("", [], [])


def test_spend_endpoint(client):
    response = client.get("/spend", params={"by": "month", "start": "2025-01-01"})
    assert response.json() == {
        "columns": ["month", "spend"],
        "rows": [],
        "truncated": False,
    }
    assert client.get("/spend", params={"by": "password"}).status_code == 422


def test_anomalies_endpoint(client):
    assert client.get("/anomalies").json()["columns"][0] == "po_id"
    assert client.get("/anomalies", params={"limit": 501}).status_code == 422
