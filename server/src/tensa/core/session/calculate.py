"""Running an operation of an engine on the case of a session.

A session holds a case and no engine. What a request asks to be calculated is done by the engine it
names, or by the first that can (``tensa.engines.engine_for``). ANDES shares the process that holds
the case. Every other engine has a process of its own, which belongs to the session (``side``): it is
handed the case as it stands, and what the run goes through, before it runs. Neither the caller nor
the answer can tell the two apart: the session is as busy during a run of the one as of the other,
the same request stops both, what they say goes to the messages of the session, and the results go
by the ids the case has for its elements.
"""

from __future__ import annotations

import asyncio
import contextlib
import math
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from tensa.core.errors import (
    AndesAppError,
    EigPrerequisiteError,
    RunOutdatedError,
    SessionBusyError,
    SetupFailedError,
)
from tensa.core.messages import NOTICE_LOGGER, MessageLevel, MessageLog
from tensa.core.session.base import _Session
from tensa.core.session.errors import SessionExpiredError, SweepInProgressError, WorkerError
from tensa.core.session.registry import _current_inflight_job
from tensa.core.session.side import SideMixin, SideSession
from tensa.engines.arguments import DC_METHODS, arguments_for
from tensa.engines.keys import bus_key
from tensa.engines.ops import ENGINE_LABELS, READS
from tensa.engines.registry import engine_for

#: The operations that use the dynamic models of a case, with the analysis each is.
_DYNAMIC = {"run_eig": "eig", "run_tds": "tds", "init_tds": "tds"}
#: The other analyses with an operation of their own; ``run_routine`` names its analysis.
_ANALYSIS = {
    "run_pflow": "pflow",
    "run_dcpf": "dcpf",
    "run_opf": "opf",
    "run_dispatch": "opf",
    "run_short_circuit": "short_circuit",
    "network_matrix": "matrices",
}
#: The ones that go through what happens to the case.
_GOES_THROUGH = frozenset({"run_tds", "init_tds"})
#: The operations that read what an earlier one left, with that one and what it is called.
_READS_OF = {
    "eig_participation": ("run_eig", "eigenvalue analysis"),
    "eig_state_matrix": ("run_eig", "eigenvalue analysis"),
}


@dataclass(frozen=True)
class Calculated:
    """The answer of an operation, and the engine that gave it."""

    engine: str
    payload: Any


Runner = Callable[[str, dict[str, Any]], Awaitable[Any]]


class CalculateMixin(SideMixin):
    """Runs of any engine on the case of a session."""

    async def calculate(
        self,
        session_id: str,
        op: str,
        args: dict[str, Any] | None = None,
        *,
        engine: str | None = None,
        leave_out_unsupported: bool = False,
        timeout: float | None = None,
    ) -> Calculated:
        """Do ``op`` of the operations an engine has (``ENGINE_OPS``) on the open case.

        ``engine`` left out is the first engine that has the operation and can run here, and for
        one that reads what an earlier run left, the engine of that run. ``leave_out_unsupported``
        runs without the dynamic models the engine lacks, where the run is refused otherwise.

        Raises what :meth:`invoke` does, ``EngineUnsupportedError`` for an engine without the
        operation and ``EngineUnavailableError`` for one that cannot run here.
        """
        sess = self._require_session(session_id)
        name = self.engine_of_run(session_id, op, engine)

        async def run(target: str, given: dict[str, Any]) -> Any:
            return await self.invoke(target, op, given, timeout=timeout)

        payload = await self._run_on(
            sess, name, op, args or {}, run, leave_out_unsupported, wait=False
        )
        return Calculated(name, payload)

    async def calculate_streaming(
        self,
        session_id: str,
        op: str,
        args: dict[str, Any],
        *,
        engine: str,
        leave_out_unsupported: bool = False,
        on_metadata: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
        on_frame: Callable[[bytes], Awaitable[None]] | None = None,
        timeout: float | None = None,
    ) -> Any:
        """As :meth:`calculate`, for a run that is told as it goes (:meth:`invoke_streaming`)."""

        async def run(target: str, given: dict[str, Any]) -> Any:
            return await self.invoke_streaming(
                target, op, given, on_metadata=on_metadata, on_frame=on_frame, timeout=timeout
            )

        sess = self._require_session(session_id)
        return await self._run_on(sess, engine, op, args, run, leave_out_unsupported, wait=True)

    # ---- which engine -----

    def engine_of_run(self, session_id: str, op: str, named: str | None = None) -> str:
        """The engine for ``op``: the one named, that of the run whose results ``op`` reads, or
        the first that can."""
        sess = self._require_session(session_id)
        if named is None and op in _READS_OF:
            named = sess.ran.get(_READS_OF[op][0])
        return engine_for(op, named)

    # ---- one run -----

    async def _run_on(
        self,
        sess: _Session,
        engine: str,
        op: str,
        args: dict[str, Any],
        run: Runner,
        leave_out: bool,
        *,
        wait: bool,
    ) -> Any:
        before = sess.messages.last()
        try:
            payload = await self._run_there(sess, engine, op, args, run, leave_out, wait=wait)
        except WorkerError as exc:
            if op not in READS:
                _say(sess, engine, op, [("error", str(exc))], before)
            raise
        if op == "run_pflow" and engine != "andes" and not payload.get("converged", True):
            # ANDES logs that itself.
            _say(sess, engine, op, [("error", "The power flow did not converge.")], before)
        return payload

    async def _run_there(
        self,
        sess: _Session,
        engine: str,
        op: str,
        args: dict[str, Any],
        run: Runner,
        leave_out: bool,
        *,
        wait: bool,
    ) -> Any:
        try:
            args = arguments_for(engine, op, args)
        except AndesAppError as exc:
            raise _worker_error(exc) from exc
        if engine == "andes":
            if op in _DYNAMIC:
                exchange = await self._case_for(sess, {}, wait=wait)
                without = await asyncio.to_thread(
                    refuse_unfit, engine, _DYNAMIC[op], exchange["document"], leave_out=leave_out
                )
                _say_left_out(sess, engine, without, exchange["document"], op)
            payload = await run(sess.session_id, args)
        elif op in READS:
            payload = await self._read_beside(sess, engine, op, args, run)
        else:
            async with self._occupied(sess, op, wait=wait):
                payload = await self._run_beside(sess, engine, op, args, run, leave_out, wait=wait)
        if op not in READS:
            sess.ran[op] = engine
        return payload

    @contextlib.asynccontextmanager
    async def _occupied(self, sess: _Session, op: str, *, wait: bool) -> AsyncIterator[None]:
        """Have the session be busy with a run that is not in the process of the case.

        With ``wait`` it waits for one that is going on, as a streamed run does, and otherwise a
        session that is busy is refused.
        """
        while sess.occupied is not None:
            if not wait:
                raise SessionBusyError(current_job=_current_inflight_job(sess))
            await asyncio.sleep(0.02)
        sess.occupied, sess.stop_asked = op, False
        try:
            yield
        finally:
            sess.occupied = sess.running_beside = None

    async def _case_for(
        self, sess: _Session, asked: dict[str, Any], *, wait: bool = False
    ) -> dict[str, Any]:
        """The case as it stands. ``asked`` says what it is for (``export_exchange``)."""
        exchange: dict[str, Any] = await self._ask_case(sess, "export_exchange", asked, wait=wait)
        return exchange

    async def _ask_case(
        self, sess: _Session, op: str, args: dict[str, Any], *, wait: bool
    ) -> Any:
        """Ask the process of the case for something a run elsewhere needs. With ``wait`` it waits
        for what that process is at, and otherwise a session that is busy is refused."""
        while True:
            try:
                return await self.invoke(sess.session_id, op, args, within_run=True)
            except (SessionBusyError, SweepInProgressError):
                if not wait:
                    raise
                await asyncio.sleep(0.02)

    async def _read_beside(
        self, sess: _Session, engine: str, op: str, args: dict[str, Any], run: Runner
    ) -> Any:
        """A read of the case, or of what the last run of ``engine`` left."""
        exchange = await self._case_for(sess, {})
        side = await self.side_session(sess.session_id, engine)
        async with side.lock:
            with self._telling(sess, side):
                if op in _READS_OF:
                    before, called = _READS_OF[op]
                    if before not in side.ran:
                        raise _worker_error(
                            EigPrerequisiteError(
                                f"there is no {called} of {ENGINE_LABELS[engine]} to read: run it first"
                            )
                        )
                    if side.ran[before] != exchange["fingerprint"]:
                        raise _worker_error(RunOutdatedError(called))
                else:
                    await self.hand_over(side, exchange)
                return await run(side.session_id, args)

    async def _run_beside(
        self,
        sess: _Session,
        engine: str,
        op: str,
        args: dict[str, Any],
        run: Runner,
        leave_out: bool,
        *,
        wait: bool,
    ) -> Any:
        """A run of an engine with a process of its own, from the case to the ids of the answer."""
        asked = {"runs": True, "goes_through": op in _GOES_THROUGH}
        exchange = await self._case_for(sess, asked, wait=wait)
        routine = _analysis_of(op, args)
        if routine is not None:
            await asyncio.to_thread(
                refuse_unfit,
                engine,
                routine,
                exchange["document"],
                # A study without dynamics leaves the dynamic models aside.
                leave_out=leave_out or op not in _DYNAMIC,
                modelled_by_the_run=bool(args.get("ext_sienna")),
            )
        side = await self.side_session(sess.session_id, engine)
        async with side.lock:
            await self.forget_stop(side.session_id)
            sess.running_beside = side.session_id
            side.ran.pop(op, None)
            if op == "run_pflow":
                side.solved = None
            try:
                with self._telling(sess, side):
                    await self.hand_over(side, exchange)
                    if op in _DYNAMIC:
                        if not leave_out:
                            refuse_left_out(side)
                        # The request can give a unit a model of its own.
                        case = {} if args.get("ext_sienna") else exchange["document"]
                        _say_left_out(sess, engine, side.left_out, case, op)
                        args = dict(args)
                        await self._solve_first(side, op, args.pop("pflow", None) or {})
                    if op in _GOES_THROUGH:
                        args = await self._goes_through(side, args, exchange["acting"])
                    await self._ask_case(sess, "note_run", {}, wait=True)
                    if sess.stop_asked:
                        await self.signal_abort(side.session_id)
                    payload = await run(side.session_id, args)
            except TimeoutError:
                # The worker is still at it, and would keep the next run waiting.
                await self.drop_side_session(sess.session_id, engine)
                raise
            side.ran[op] = exchange["fingerprint"]
        if op == "run_pflow":
            if engine != "sienna":  # which is told the ids with the case
                payload = by_the_ids_of_the_case(payload, exchange["held"]["handles"])
            if payload.get("converged") and args.get("method") not in DC_METHODS:
                side.solved = _named(args)
                await self._keep_solution(sess, engine, exchange["fingerprint"], payload)
        return payload

    async def _solve_first(self, side: SideSession, op: str, settings: dict[str, Any]) -> None:
        """The power flow a dynamic analysis starts from, unless the engine stands at the one of
        these settings."""
        if side.solved == _named(settings):
            return
        side.solved = None
        found = await self.invoke(side.session_id, "run_pflow", settings)
        if not found.get("converged"):
            refusal = EigPrerequisiteError if op == "run_eig" else SetupFailedError
            raise _worker_error(
                refusal(
                    "the power flow of the case does not converge, so there is no operating point "
                    "to start from"
                )
            )
        side.solved = _named(settings)

    async def _goes_through(
        self, side: SideSession, args: dict[str, Any], acting: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """Tell the engine what the run goes through, the way it takes it."""
        if side.engine == "sienna":
            await self.invoke(side.session_id, "go_through", {"disturbances": acting})
            return args
        return args | {"disturbances": acting}

    async def _keep_solution(
        self, sess: _Session, engine: str, case: str, payload: Mapping[str, Any]
    ) -> None:
        """Hand the power flow to the process of the case, for a save and an operating point."""
        keys = payload["keys"]
        angles = payload["bus_angles"]
        volts = {
            keys["bus"][str(idx)]: (v, math.degrees(angles[idx]))
            for idx, v in payload["bus_voltages"].items()
            if str(idx) in keys["bus"]
        }
        output = {
            keys["generator"][str(idx)]: (unit["p"], unit["q"])
            for idx, unit in payload["generator_outputs"].items()
            if str(idx) in keys["generator"] and unit["q"] is not None
        }
        found = {"engine": engine, "case": case, "volts": volts, "output": output}
        await self.invoke(sess.session_id, "keep_solution", found, within_run=True)

    def telling(self, owner_id: str, side: SideSession) -> Any:
        """Have what the engine of ``side`` says go to the messages of the session ``owner_id``."""
        return self._telling(self._require_session(owner_id), side)

    def last_message(self, owner_id: str) -> int:
        """The number of the newest message of a session, for ``say``."""
        return self._require_session(owner_id).messages.last()

    def say(
        self,
        owner_id: str,
        engine: str,
        source: str,
        said: Iterable[tuple[MessageLevel, str]],
        since: int,
    ) -> None:
        """Put what came of a run of ``engine`` in the messages of a session, without what the
        engine has said itself since the message numbered ``since``."""
        _say(self._require_session(owner_id), engine, source, said, since)

    @contextlib.contextmanager
    def _telling(self, sess: _Session, side: SideSession) -> Any:
        """Have what the engine says go to the messages of the session."""
        with self._registry_lock:
            beside = self._sessions.get(side.session_id)
        if beside is None:
            raise SessionExpiredError("the engine was stopped before it began: run it again")
        beside.messages = sess.messages
        try:
            yield
        finally:
            beside.messages = MessageLog()


def _analysis_of(op: str, args: Mapping[str, Any]) -> str | None:
    """The analysis an operation is a run of, by its name in the table of the analyses."""
    if op == "run_pflow" and args.get("method") in DC_METHODS:
        return "dcpf"
    if op == "run_routine":
        return str(args.get("routine"))
    return _DYNAMIC.get(op) or _ANALYSIS.get(op)


def _named(settings: Mapping[str, Any]) -> dict[str, Any]:
    """The settings a request names; ``None`` is one it leaves alone."""
    return {name: value for name, value in settings.items() if value is not None}


def _worker_error(exc: Exception) -> WorkerError:
    """An error of the manager as a worker would report it, so that a route answers it so."""
    return WorkerError(type(exc).__name__, str(exc))


def refuse_unfit(
    engine: str,
    routine: str,
    document: Mapping[str, Any],
    *,
    leave_out: bool,
    modelled_by_the_run: bool = False,
) -> list[dict[str, str]]:
    """Refuse a case ``engine`` would refuse for ``routine``, before it is started for it: its own
    refusal comes once it has started and read the case, which for Sienna takes a minute or more.

    ``leave_out`` runs without the dynamic models the engine lacks, which are the answer. With
    ``modelled_by_the_run`` the request itself gives dynamic models to units, so what units lack is
    left to the engine.
    """
    from tensa.engines.case_doc import CaseDocument
    from tensa.engines.lacking import lacking_in
    from tensa.engines.needs import refused_by, view_of

    case = CaseDocument.model_validate(document)
    lacking = lacking_in(engine, case)
    if not leave_out:
        _refuse(engine, lacking)
    if modelled_by_the_run:
        return lacking
    found = refused_by(view_of(case), routine, engine)
    if found:
        raise WorkerError(AndesAppError.__name__, " ".join(one.detail for one in found))
    return lacking


def refuse_left_out(side: SideSession) -> None:
    """Refuse a run without the dynamic models the engine could not take of the case."""
    _refuse(side.engine, side.left_out)


def _say(
    sess: _Session,
    engine: str,
    source: str,
    said: Iterable[tuple[MessageLevel, str]],
    since: int,
) -> None:
    there = sess.messages.said_since(since)
    sess.messages.extend(
        [
            {
                "level": level,
                "time": time.time(),
                "logger": NOTICE_LOGGER,
                "engine": engine,
                "source": source,
                "text": text,
            }
            for level, text in said
            if (engine, text) not in there
        ]
    )


def _say_left_out(
    sess: _Session,
    engine: str,
    lacking: list[dict[str, str]],
    document: Mapping[str, Any],
    op: str,
) -> None:
    """Say of a run without the models its engine lacks which they are, and what the units that
    keep none do in it, with every such run: the engine itself speaks of them only when it is
    given the case."""
    from tensa.engines.case_doc import CaseDocument
    from tensa.engines.lacking import said_of
    from tensa.engines.left_without import said_of_units, units_left_without

    if not lacking:
        return
    case = CaseDocument.model_validate(document) if document else None
    units = [] if case is None else units_left_without(case, lacking)
    text = " ".join([said_of(engine, lacking), "The run is without them.", *said_of_units(units)])
    said = {"level": "warning", "time": time.time(), "logger": NOTICE_LOGGER, "source": op, "text": text}
    sess.messages.extend([{**said, "engine": engine}])


def _refuse(engine: str, lacking: list[dict[str, str]]) -> None:
    from tensa.engines.lacking import refusal

    if lacking:
        raise WorkerError(
            "UnsupportedModelsError", refusal(engine, lacking), extra={"unsupported": lacking}
        )


def by_the_ids_of_the_case(
    payload: dict[str, Any], handles: Mapping[str, tuple[str, Any]]
) -> dict[str, Any]:
    """A power flow with every element under the id the case has for it.

    An engine that knows the elements by their keys answers by those, and names the bus of a flow,
    an output or a load by its number.
    """
    keys: Mapping[str, Mapping[str, str]] = payload.get("keys") or {}

    def own(kind: str, idx: Any) -> Any:
        key = keys.get(kind, {}).get(str(idx), bus_key(idx) if kind == "bus" else str(idx))
        handle = handles.get(key)
        return idx if handle is None else handle[1]

    def renamed(kind: str, values: Mapping[Any, Any], *buses: str) -> dict[Any, Any]:
        return {
            own(kind, idx): value
            if not buses
            else {**value, **{name: own("bus", value[name]) for name in buses}}
            for idx, value in values.items()
        }

    return payload | {
        "bus_voltages": renamed("bus", payload["bus_voltages"]),
        "bus_angles": renamed("bus", payload["bus_angles"]),
        "line_flows": renamed("line", payload["line_flows"], "from_idx", "to_idx"),
        "generator_outputs": renamed("generator", payload["generator_outputs"], "bus"),
        "load_consumption": renamed("load", payload["load_consumption"], "bus"),
        "keys": {
            kind: {str(own(kind, idx)): key for idx, key in named.items()}
            for kind, named in keys.items()
        },
    }


__all__ = [
    "Calculated",
    "CalculateMixin",
    "by_the_ids_of_the_case",
    "refuse_left_out",
    "refuse_unfit",
]
