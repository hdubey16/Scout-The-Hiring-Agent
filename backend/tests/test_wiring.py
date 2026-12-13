"""Wiring checks: graph reachability, state fields, env vars, API routes and event types.

These are static/structural tests. They keep the pieces connected as the code changes:
a node nobody reaches, a state field nobody reads, an env var nobody documents, an API
route nobody calls, or an event type nobody handles all fail here.
"""

from __future__ import annotations

import re
from pathlib import Path

from scout.graph import build_graph
from scout.state import AgentState

ROOT = Path(__file__).resolve().parents[2]
BACKEND_SRC = [ROOT / "backend" / "src" / "scout", ROOT / "backend" / "api"]
FRONTEND = ROOT / "frontend" / "src"


def _backend_code(exclude: str = "") -> str:
    return "\n".join(
        p.read_text() for d in BACKEND_SRC for p in d.rglob("*.py") if p.name != exclude
    )


def test_every_node_reachable_from_start_and_reaches_end():
    g = build_graph().get_graph()
    succ: dict[str, set[str]] = {n: set() for n in g.nodes}
    pred: dict[str, set[str]] = {n: set() for n in g.nodes}
    for e in g.edges:
        succ[e.source].add(e.target)
        pred[e.target].add(e.source)

    def walk(start: str, nxt: dict[str, set[str]]) -> set[str]:
        seen, todo = {start}, [start]
        while todo:
            for m in nxt[todo.pop()] - seen:
                seen.add(m)
                todo.append(m)
        return seen

    assert walk("__start__", succ) == set(g.nodes), "unreachable nodes"
    assert walk("__end__", pred) == set(g.nodes), "nodes that can never finish"


# Input fields are written by callers (CLI / API), not by nodes.
INPUT_FIELDS = {"raw_request", "user_id", "thread_id", "plan_approval"}
# Known gap, awaiting a decision: intake writes `ambiguities`, nothing reads it yet.
PENDING = {"ambiguities"}


def test_every_state_field_is_written_and_read():
    code = _backend_code(exclude="state.py")
    for field in AgentState.__annotations__:
        writes = re.search(rf'"{field}"\s*:', code) or field in INPUT_FIELDS
        # .get("f") / ["f"] / a ("node", "f") lookup table entry (api/runs.visited_nodes)
        reads = re.search(rf'(?:\.get\(|\[|", )"{field}"', code)
        if field in PENDING:
            continue
        assert writes, f"state field {field!r} is never written"
        assert reads, f"state field {field!r} is never read"


def test_env_example_matches_code():
    code = _backend_code()
    read = set(re.findall(r'(?:getenv|env_(?:int|bool|float))\("([A-Z_]+)"', code))
    example = set(re.findall(r"(?m)^([A-Z_]+)=", (ROOT / ".env.example").read_text()))
    assert read - example == set(), f"read by code but missing from .env.example: {read - example}"
    assert example - read == set(), f"in .env.example but never read: {example - read}"


def test_every_api_route_is_used_and_every_client_call_exists():
    from api.main import app

    routes = {r.path for r in app.routes if getattr(r, "path", "").startswith("/api/")}
    client = (FRONTEND / "api" / "client.ts").read_text()
    # Normalise path params: FastAPI "{thread_id}" vs client "${encodeURIComponent(id)}".
    norm = lambda p: re.sub(r"\{[^}]+\}", "{}", p).replace("brief.{}", "brief.{}")  # noqa: E731
    client_paths = {
        re.sub(r"\$\{[^}]+\}", "{}", m) for m in re.findall(r"`(/api/[^`?]+)", client)
    } | set(re.findall(r'"(/api/[a-z/]+)"', client))
    server = {norm(r) for r in routes}
    assert client_paths <= server, f"client calls missing routes: {client_paths - server}"
    assert server <= client_paths, f"routes no client uses: {server - client_paths}"


def test_every_streamed_event_type_is_handled_by_the_frontend():
    api_code = "\n".join(p.read_text() for p in (ROOT / "backend" / "api").glob("*.py"))
    sent = set(re.findall(r'"type":\s*"([a-z_]+)"', api_code))
    types_ts = (FRONTEND / "api" / "types.ts").read_text()
    union = types_ts.split("export type RunEvent")[1].split(";\n\n")[0]
    declared = set(re.findall(r'type: "([a-z_]+)"', union))
    reducer = (FRONTEND / "api" / "runReducer.ts").read_text()
    handled = set(re.findall(r'case "([a-z_]+)":', reducer.split("function applyEvent")[1]))
    assert sent == declared, f"backend vs frontend types differ: {sent ^ declared}"
    assert declared <= handled, f"events the reducer ignores: {declared - handled}"
