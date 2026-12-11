"""HTTP routes of the hosted connector that aren't MCP tools."""

import importlib

from starlette.testclient import TestClient


def _client(monkeypatch, token=None):
    if token is None:
        monkeypatch.delenv("OPENAI_APPS_CHALLENGE", raising=False)
    else:
        monkeypatch.setenv("OPENAI_APPS_CHALLENGE", token)
    hosted = importlib.import_module("autocad_mcp.hosted")
    return TestClient(hosted.app)


def test_openai_challenge_returns_exact_token(monkeypatch):
    r = _client(monkeypatch, " abc123token \n").get("/.well-known/openai-apps-challenge")
    assert r.status_code == 200
    assert r.text == "abc123token"
    assert r.headers["content-type"].startswith("text/plain")


def test_openai_challenge_absent_without_token(monkeypatch):
    r = _client(monkeypatch).get("/.well-known/openai-apps-challenge")
    assert r.status_code == 404


def test_health(monkeypatch):
    assert _client(monkeypatch).get("/health").json() == {"ok": True}
