"""FastAPI layer: start -> interrupt -> resume -> done, SSE replay, restart restore, errors."""

from __future__ import annotations

import json
import time

import pytest
from api.events import EventAdapter
from fastapi.testclient import TestClient

from scout import config, llm
from tests.fakes import default_responders, install_adzuna, install_model
from tests.test_graph import ambiguous_intake


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "STATE_DIR", tmp_path / "state")
    yield
    llm.set_model_factory(None)


def client() -> TestClient:
    from api.main import app

    return TestClient(app)


def wait_status(c: TestClient, tid: str, want: set[str], timeout: float = 20) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        snap = c.get(f"/api/runs/{tid}").json()
        if snap["status"] in want:
            return snap
        time.sleep(0.05)
    raise AssertionError(f"run stayed {snap['status']}")


def read_events(c: TestClient, tid: str, until: str, last_id: int | None = None) -> list[dict]:
    headers = {"Last-Event-ID": str(last_id)} if last_id is not None else {}
    events: list[dict] = []
    with c.stream("GET", f"/api/runs/{tid}/events", headers=headers) as resp:
        assert resp.status_code == 200
        for line in resp.iter_lines():
            if line.startswith("data:"):
                events.append(json.loads(line[5:].strip()))
                if events[-1]["type"] == until:
                    break
    return events


def texas(monkeypatch):
    install_model(default_responders(intake=ambiguous_intake, location="Texas", country="us"))
    install_adzuna(monkeypatch, per_query=60)


def test_health_and_graph(monkeypatch):
    install_model(default_responders())
    with client() as c:
        h = c.get("/api/health").json()
        assert h["ok"] and h["llm_configured"] and h["adzuna_configured"]
        assert "test-key" not in json.dumps(h)  # never leaks keys
        g = c.get("/api/graph").json()
        ids = {n["id"] for n in g["nodes"]}
        assert {"intake", "clarify", "fetch_agent", "tools", "analyze_batch", "approve_plan"} <= ids
        cond = {(e["source"], e["target"]) for e in g["edges"] if e["conditional"]}
        assert ("intake", "clarify") in cond and ("collect_postings", "broaden") in cond


def test_start_interrupt_resume_done(monkeypatch):
    texas(monkeypatch)
    with client() as c:
        tid = c.post("/api/runs", json={"request": "Engineer, Texas"}).json()["thread_id"]
        events = read_events(c, tid, until="interrupt")
        types = [e["type"] for e in events]
        assert types[0] == "node_start" and "node_end" in types
        assert events[-1]["pause"]["questions"] and events[-1]["pause"]["round"] == 1
        assert [e["id"] for e in events] == list(range(1, len(events) + 1))

        snap = wait_status(c, tid, {"paused"})
        assert snap["interrupt"]["type"] == "clarify" and "intake" in snap["visited"]

        assert c.post(f"/api/runs/{tid}/resume", json={"approve": True}).status_code == 422
        r = c.post(
            f"/api/runs/{tid}/resume", json={"answers": ["Software engineer", "Whole state"]}
        )
        assert r.status_code == 200
        later = read_events(c, tid, until="done", last_id=events[-1]["id"])
        kinds = {e["type"] for e in later}
        assert {"node_start", "node_end", "progress", "counters", "brief_ready", "done"} <= kinds
        assert any("Fetched page 1" in e.get("message", "") for e in later)
        counters = [e for e in later if e["type"] == "counters"][-1]
        assert (
            counters["relevant"] == 60
            and counters["batches_done"] == counters["batches_total"] == 2
        )

        snap = wait_status(c, tid, {"done"})
        assert snap["brief"]["hiring_outlook"]["label"] and len(snap["postings"]) == 60
        assert snap["brief"]["stats"]["salary"]["values"]  # chart points
        assert [q["answer"] for q in snap["clarifications"]] == ["Software engineer", "Whole state"]
        assert c.post(f"/api/runs/{tid}/resume", json={"answers": ["x"]}).status_code == 409
        for ext, ctype in (
            ("json", "application/json"),
            ("md", "text/markdown"),
            ("csv", "text/csv"),
        ):
            d = c.get(f"/api/runs/{tid}/brief.{ext}")
            assert d.status_code == 200 and d.headers["content-type"].startswith(ctype)


def test_last_event_id_replays_only_missed(monkeypatch):
    install_model(default_responders())
    install_adzuna(monkeypatch, per_query=40)
    with client() as c:
        tid = c.post("/api/runs", json={"request": "Data Analyst, Bangalore"}).json()["thread_id"]
        wait_status(c, tid, {"done"})
        all_events = read_events(c, tid, until="done")
        tail = read_events(c, tid, until="done", last_id=5)
        assert [e["id"] for e in tail] == [e["id"] for e in all_events if e["id"] > 5]


def test_paused_run_survives_server_restart(monkeypatch):
    texas(monkeypatch)
    with client() as c:
        tid = c.post("/api/runs", json={"request": "Engineer, Texas"}).json()["thread_id"]
        wait_status(c, tid, {"paused"})
    with client() as c:  # new lifespan: in-memory buffers gone, checkpoint remains
        snap = c.get(f"/api/runs/{tid}").json()
        assert snap["status"] == "paused" and snap["interrupt"]["type"] == "clarify"
        assert read_events(c, tid, until="interrupt")[-1]["type"] == "interrupt"
        assert (
            c.post(f"/api/runs/{tid}/resume", json={"answers": ["software", "state"]}).status_code
            == 200
        )
        assert wait_status(c, tid, {"done"})["brief"] is not None


def test_plan_approval_edits_validated(monkeypatch):
    install_model(default_responders())
    install_adzuna(monkeypatch, per_query=40)
    with client() as c:
        tid = c.post(
            "/api/runs", json={"request": "Data Analyst, Bangalore", "plan_approval": True}
        ).json()["thread_id"]
        snap = wait_status(c, tid, {"paused"})
        assert snap["interrupt"]["type"] == "approve_plan"
        bad = c.post(f"/api/runs/{tid}/resume", json={"plan": {"max_days_old": 0}})
        assert bad.status_code == 422
        ok = c.post(f"/api/runs/{tid}/resume", json={"plan": {"max_days_old": 14}})
        assert ok.status_code == 200
        assert wait_status(c, tid, {"done"})["brief"]


def test_validation_404_and_missing_keys(monkeypatch):
    install_model(default_responders())
    with client() as c:
        assert c.post("/api/runs", json={"request": "x"}).status_code == 422
        assert (
            c.post("/api/runs", json={"request": "ok request", "currency": "dollars"}).status_code
            == 422
        )
        assert c.get("/api/runs/nope").status_code == 404
        assert c.get("/api/runs/nope/events").status_code == 404
        monkeypatch.delenv("ADZUNA_APP_KEY")
        r = c.post("/api/runs", json={"request": "Data Analyst, Pune"})
        assert r.status_code == 503 and "ADZUNA" in json.dumps(r.json())
        assert c.get("/api/health").json()["ok"] is False


def test_event_adapter_unit():
    a = EventAdapter()
    start = a.translate("tasks", {"id": "1", "name": "compute_stats", "input": {}})
    assert start == [{"type": "node_start", "node": "compute_stats", "label": "Compute stats"}]
    end = a.translate(
        "tasks", {"id": "1", "name": "compute_stats", "error": None, "result": {}, "interrupts": []}
    )
    assert end[0]["type"] == "node_end" and end[0]["summary"].startswith("Computed")
    prog = a.translate("custom", {"kind": "progress", "message": "Analysing 3", "batches_total": 3})
    assert prog[0] == {"type": "progress", "message": "Analysing 3", "batches_total": 3}
    assert prog[1]["batches_total"] == 3
    assert a.translate("tasks", {"id": "x", "name": "__start__", "input": {}}) == []
