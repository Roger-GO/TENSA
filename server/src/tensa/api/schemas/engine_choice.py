"""The ``engine`` of a request that calculates, and of its answer.

A session has no engine. Every route that calculates takes the one to run as ``engine`` and its
answer names the one that ran. Which one it is without that is settled in one place,
``tensa.engines.engine_for``.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field

from tensa.engines.ops import EngineName

_WHICH = (
    "The engine that is to do it. Left out, it is the first of ``andes``, ``sienna``, "
    "``pandapower`` and ``veragrid`` that can and is installed, so it depends on what the server "
    "has; the answer names it. An engine that cannot is refused with 409 (category "
    "``engine_unsupported``), and ``GET /engines`` lists what each can do."
)
_WHOSE = (
    "The engine whose run is read. Left out, it is the one that did the last such run; the answer "
    "names it. After a change of the case it is refused with 409, since what the run found is of "
    "another system."
)

#: The query parameter of a GET route that calculates.
EngineQuery = Annotated[EngineName | None, Query(description=_WHICH)]
#: The query parameter of a GET route that reads what an earlier run left.
RunEngineQuery = Annotated[EngineName | None, Query(description=_WHOSE)]


class RunsInAnEngine(BaseModel):
    """The part of a request body that says which engine runs."""

    model_config = ConfigDict(extra="forbid")

    engine: EngineName | None = Field(default=None, description=_WHICH)


class RunsTheDynamics(RunsInAnEngine):
    """The same, for a run that uses the dynamic models of the case."""

    leave_out_unsupported: bool = Field(
        default=False,
        description=(
            "Whether the run goes without the dynamic models of the case its engine does not "
            "have. Without it such a run is refused with 422, whose ``unsupported`` lists them."
        ),
    )


class RanInAnEngine(BaseModel):
    """The part of an answer that says which engine ran."""

    engine: str = Field(..., description="The engine that ran.")


#: What is no option of the operation but of who does it.
CHOICE = frozenset({"engine", "leave_out_unsupported"})

__all__ = [
    "CHOICE",
    "EngineName",
    "EngineQuery",
    "RanInAnEngine",
    "RunEngineQuery",
    "RunsInAnEngine",
    "RunsTheDynamics",
]
