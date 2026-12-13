"""Progress events for the live mission log.

Role in the graph: nodes and the tool call ``emit(...)`` to report what they
are doing ("Fetched page 2 ... 31 new"). Under ``graph.astream(stream_mode=
[..., "custom"])`` these arrive as ``custom`` chunks, which the API turns into
SSE ``progress`` events. Outside a streaming run (CLI ``invoke``, unit tests)
there is no stream writer and ``emit`` is a no-op, so nodes never depend on it.
"""

from __future__ import annotations

from typing import Any


def emit(message: str, **data: Any) -> None:
    """Send one human-readable progress message (plus optional structured data)."""
    from langgraph.config import get_stream_writer

    try:
        writer = get_stream_writer()
    # No graph stream here. RuntimeError: outside any runnable (CLI, unit tests);
    # KeyError('__pregel_runtime'): inside a runnable but not a graph (tool invoked directly).
    except (RuntimeError, KeyError):
        return
    writer({"kind": "progress", "message": message, **data})
