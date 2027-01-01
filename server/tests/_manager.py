"""A session manager for a test of a route: it answers from a script and starts no worker."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tensa.core.errors import EngineUnsupportedError
from tensa.core.session import Calculated, SessionManager
from tensa.engines.ops import ENGINE_NAMES, engines_with_op


class ScriptedManager(SessionManager):
    """Every run is answered by ``answer``, or raises ``error``, in ``calls`` as it was asked.

    An engine is chosen as the server's own manager chooses one, with every engine installed.
    """

    def __init__(self, answer: Any = None, error: Exception | None = None) -> None:
        super().__init__()
        self.answer = answer
        self.error = error
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    def engine_of_run(self, session_id: str, op: str, engine: str | None = None) -> str:
        having = engines_with_op(op)
        if engine is not None and engine not in having:
            raise EngineUnsupportedError(op, engine, having)
        return engine or next(name for name in ENGINE_NAMES if name in having)

    async def calculate(
        self, session_id: str, op: str, args: Mapping[str, Any] | None = None, **how: Any
    ) -> Calculated:
        self.calls.append((session_id, op, dict(args or {})))
        if self.error is not None:
            raise self.error
        return Calculated(engine=how["engine"], payload=self.answer)


def client_over(manager: SessionManager, folder: Path) -> TestClient:
    """The API over ``manager``, with ``folder`` as the workspace."""
    app = make_app(
        workspace=folder,
        static_override=folder,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver"}),
    )
    app.state.session_manager = manager
    return TestClient(app, raise_server_exceptions=False)
