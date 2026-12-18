"""Minimal structured tracing.

Events follow the span/attribute shape used by OpenTelemetry so the local
JSONL output maps cleanly onto Application Insights in Azure. No request
payloads are recorded: only identifiers, decisions and timings, which keeps
personal data out of telemetry by default.
"""

from __future__ import annotations

import json
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator


@dataclass
class TraceRecorder:
    trace_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    events: list[dict[str, Any]] = field(default_factory=list)

    @contextmanager
    def span(self, name: str, **attributes: Any) -> Iterator[dict[str, Any]]:
        span_id = uuid.uuid4().hex[:16]
        started = time.perf_counter()
        event: dict[str, Any] = {
            "trace_id": self.trace_id,
            "span_id": span_id,
            "name": name,
            "attributes": attributes,
            "status": "ok",
        }
        try:
            yield event
        except Exception as exc:  # record, then re-raise: tracing must not hide failures
            event["status"] = "error"
            event["error_type"] = type(exc).__name__
            raise
        finally:
            event["duration_ms"] = round((time.perf_counter() - started) * 1000, 3)
            self.events.append(event)

    def to_jsonl(self) -> str:
        return "\n".join(json.dumps(event, sort_keys=True) for event in self.events) + "\n"
