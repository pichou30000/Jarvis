"""Tests hors ligne : le client Claude et le service météo sont simulés."""

import json
from types import SimpleNamespace as NS

import httpx
import pytest
from fastapi.testclient import TestClient

from jarvis import agent, server, tools
from jarvis.memory import Memory


# ---------- Faux client Claude ----------
class FakeStream:
    def __init__(self, events, final):
        self.events, self.final = events, final

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        return iter(self.events)

    def get_final_message(self):
        return self.final


class FakeClient:
    """Rejoue une suite de réponses scriptées et enregistre les requêtes."""

    def __init__(self, turns):
        self.turns = list(turns)
        self.calls = []
        self.beta = NS(messages=NS(stream=self._stream))

    def _stream(self, **kwargs):
        # copie des messages au moment de l'appel
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return self.turns.pop(0)


def text_turn(text):
    block = NS(type="text", text=text)
    return FakeStream([NS(type="text", text=text)], NS(content=[block], stop_reason="end_turn"))


def tool_turn(name, args, tid="toolu_1"):
    block = NS(type="tool_use", id=tid, name=name, input=args)
    return FakeStream([NS(type="content_block_start", content_block=block)],
                      NS(content=[block], stop_reason="tool_use"))


@pytest.fixture
def memory(tmp_path):
    return Memory(tmp_path / "memory.json")


# ---------- Mémoire ----------
def test_memory_add_dedupe_remove(memory):
    a = memory.add("Pichou aime le café noir")
    assert memory.add("pichou aime le café noir")["id"] == a["id"]
    b = memory.add("Sa sœur s'appelle Léa")
    assert [f["id"] for f in memory.search("sœur")] == [b["id"]]
    assert memory.remove(a["id"]) and not memory.remove(a["id"])
    assert "Léa" in memory.as_prompt()


# ---------- Outils ----------
def test_get_time_and_bad_timezone():
    assert "(Europe/Paris)" in tools.get_time("Europe/Paris")
    with pytest.raises(tools.ToolError):
        tools.get_time("Mars/Olympus")


def test_validation_rejects_bad_input(memory):
    with pytest.raises(tools.ToolError):
        tools.run_tool("remember", {}, memory)
    with pytest.raises(tools.ToolError):
        tools.run_tool("forget", {"id": "trois"}, memory)
    with pytest.raises(tools.ToolError):
        tools.run_tool("get_time", {"timezone": "Europe/Paris", "extra": 1}, memory)


def test_get_weather_formats_open_meteo():
    def handler(request):
        if "geocoding" in request.url.host:
            return httpx.Response(200, json={"results": [
                {"name": "Lyon", "country": "France", "latitude": 45.75, "longitude": 4.85}]})
        return httpx.Response(200, json={
            "current": {"temperature_2m": 7.4, "apparent_temperature": 5.1, "weather_code": 61,
                        "wind_speed_10m": 12.0, "relative_humidity_2m": 88},
            "daily": {"time": ["2026-12-02", "2026-12-03", "2026-12-04"],
                      "weather_code": [61, 3, 0], "temperature_2m_max": [9, 8, 10],
                      "temperature_2m_min": [4, 2, 1], "precipitation_probability_max": [80, 20, 0]},
        })

    out = tools.get_weather("Lyon", http=httpx.Client(transport=httpx.MockTransport(handler)))
    assert "Lyon (France)" in out and "pluie légère" in out and "7°C" in out
    assert "2026-12-04 : ciel dégagé, 1–10°C" in out


# ---------- Boucle de conversation ----------
def test_simple_reply(memory):
    client = FakeClient([text_turn("Bonsoir !")])
    j = agent.Jarvis(client=client, memory=memory)
    conv = j.get_conversation(None)
    events = list(j.chat(conv, "Salut"))
    assert [e["type"] for e in events] == ["text", "done"]
    call = client.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["fallbacks"] == "default"
    assert any(t.get("type") == "web_search_20260209" for t in call["tools"])
    assert conv.messages[-1]["role"] == "assistant"


def test_tool_loop_remember_then_answer(memory):
    client = FakeClient([tool_turn("remember", {"fact": "Pichou habite à Nîmes"}), text_turn("C'est noté.")])
    j = agent.Jarvis(client=client, memory=memory)
    conv = j.get_conversation(None)
    events = list(j.chat(conv, "Retiens que j'habite à Nîmes"))
    assert [e["type"] for e in events] == ["tool", "memory", "text", "done"]
    assert memory.all()[0]["fact"] == "Pichou habite à Nîmes"
    result = client.calls[1]["messages"][-1]["content"][0]
    assert result["type"] == "tool_result" and result["tool_use_id"] == "toolu_1"
    assert result["is_error"] is False


def test_tool_error_is_reported_not_raised(memory):
    client = FakeClient([tool_turn("forget", {"id": 42}), text_turn("Je n'avais rien sous ce numéro.")])
    j = agent.Jarvis(client=client, memory=memory)
    list(j.chat(j.get_conversation(None), "Oublie le souvenir 42"))
    result = client.calls[1]["messages"][-1]["content"][0]
    assert result["is_error"] is True and "42" in result["content"]


def test_system_prompt_contains_memory(memory):
    memory.add("Aime le jazz")
    client = FakeClient([text_turn("ok")])
    j = agent.Jarvis(client=client, memory=memory)
    list(j.chat(j.get_conversation(None), "hello"))
    assert "Aime le jazz" in client.calls[0]["system"][0]["text"]


# ---------- Serveur ----------
def test_server_chat_streams_sse(memory, monkeypatch):
    fake = agent.Jarvis(client=FakeClient([text_turn("Bonjour Pichou")]), memory=memory)
    monkeypatch.setattr(server, "_jarvis", fake)
    with TestClient(server.app) as http:
        assert http.get("/").status_code == 200
        res = http.post("/api/chat", json={"message": "Salut"})
        events = [json.loads(l[6:]) for l in res.text.split("\n\n") if l.startswith("data: ")]
        assert events[0]["type"] == "start"
        assert {"type": "text", "text": "Bonjour Pichou"} in events
        assert events[-1]["type"] == "done"


def test_server_password(memory, monkeypatch):
    monkeypatch.setattr(server, "_jarvis", agent.Jarvis(client=FakeClient([]), memory=memory))
    monkeypatch.setattr(server.config, "PASSWORD", "secret")
    with TestClient(server.app) as http:
        assert http.get("/api/memory").status_code == 401
        assert http.get("/api/memory", headers={"X-Jarvis-Password": "secret"}).status_code == 200
