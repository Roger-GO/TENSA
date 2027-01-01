"""What the routes of the operations routines have in common: the dispatch, the unit commitment
and the day in two stages."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from fastapi import HTTPException, Request, status

from tensa.api.calculation import calculate
from tensa.api.error_mapping import map_worker_error
from tensa.core.session import Calculated, WorkerError
from tensa.engines.sienna.dispatch import NO_COST_DATA_MESSAGE

# What these routes answer for a category of their own, beside the shared map. A worker reports
# the concrete class of an error, so each of the three requests has its line.
_CATEGORY_STATUS: Final = {
    "NoCaseLoadedError": status.HTTP_409_CONFLICT,
    "DispatchRequestError": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "UcRequestError": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "SimRequestError": status.HTTP_422_UNPROCESSABLE_CONTENT,
}


async def run_operation(
    request: Request, session_id: str, op: str, args: dict[str, Any], engine: str | None
) -> Calculated:
    """Run one of the operations routines on the open case.

    A case without costs is refused with 422, as Julia says it, and anything else Julia stops
    on is a 502.
    """
    try:
        return await calculate(request, session_id, op, args, engine=engine)
    except WorkerError as exc:
        code = _CATEGORY_STATUS.get(exc.category)
        if exc.category == "SiennaError":
            without_costs = exc.detail == NO_COST_DATA_MESSAGE
            code = (
                status.HTTP_422_UNPROCESSABLE_CONTENT
                if without_costs
                else status.HTTP_502_BAD_GATEWAY
            )
        if code is None:
            raise map_worker_error(exc) from exc
        raise HTTPException(status_code=code, detail=exc.detail) from exc


def by_key(payload: Mapping[str, Any], generators: Mapping[str, Any]) -> dict[str, Any]:
    """Rows of ``generators`` by the key of each, with the engine's name for it as ``idx``.

    The ``id`` of one is its key's (``gen:<bus>-<id>``): the one the engine reads off its own
    name is, for a generator of a MATPOWER file, its row in the file.
    """
    key_of = payload.get("keys", {}).get("generator", {})
    found: dict[str, Any] = {}
    for idx, row in generators.items():
        key = key_of.get(idx)
        if key is None:
            found[str(idx)] = {**row, "idx": idx}
        else:
            found[key] = {**row, "idx": idx, "id": key.split(":", 1)[1].split("-", 1)[1]}
    return found


__all__ = ["by_key", "run_operation"]
