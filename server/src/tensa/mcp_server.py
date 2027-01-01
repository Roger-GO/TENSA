"""MCP (Model Context Protocol) server exposing TENSA to LLM agents.

Wraps the HTTP API as MCP tools so agent runtimes (Claude Code, etc.) can drive
power-system simulations natively. Two modes:

- ``tensa mcp --url http://127.0.0.1:8000`` — attach to a running server.
- ``tensa mcp --workspace ~/tensa-cases`` — spawn a private ``tensa
  serve`` child on an ephemeral loopback port for the lifetime of the MCP
  process (the usual mode when an MCP client launches this as a stdio server).

Requires the optional ``mcp`` extra: ``pip install 'tensa[mcp]'``. It runs on
version 2 of the ``mcp`` SDK and on 1.x (see :func:`_new_server`).
"""

from __future__ import annotations

import atexit
import functools
import http.client
import json
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from tensa import __version__

if TYPE_CHECKING:
    from mcp.server.mcpserver import MCPServer

_BASE_URL = "http://127.0.0.1:8000"

#: What a refusal of the HTTP API asks for next, in the tools of this server.
_NEXT_STEP = {
    "load-case": "Open a case with load_case, or start one with start_blank_system.",
    "reload-case": "Call reload_case, then try again.",
    "run-pflow": "Call run_pflow, whose answer says what is wrong with the power flow.",
    "add-measurements": (
        "Give the session measurements first (list_api with search 'measurements' has the route)."
    ),
    "wait-for-job": (
        "Another command of this session runs: try again when it has ended, or stop it "
        "(stop_analysis for an analysis; list_api with search 'jobs' for any other)."
    ),
    "wait-for-sweep": "A sweep of this session runs: try again when it has ended.",
    "retry": "Try again.",
}
_PROBLEM_FIELDS = frozenset({"type", "title", "status", "detail", "instance", "recovery"})
_MOST_PROBLEM = 4000


class _KeptOpen:
    """The sessions this program created, kept from closing while the agent thinks.

    The server closes a session no request names for a few minutes, which a browser's page
    never lets happen. An agent can take longer than that over one answer, or wait for its
    user, and would find its case gone. A session no tool was used on for an hour is left to
    the server's rule.
    """

    EVERY_S = 45.0
    AT_MOST_S = 3600.0

    def __init__(self) -> None:
        self._used: dict[str, float] = {}
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def add(self, session_id: Any) -> None:
        with self._lock:
            self._used[str(session_id)] = time.monotonic()
            if self._thread is None:
                self._thread = threading.Thread(target=self._keep, name="sessions", daemon=True)
                self._thread.start()

    def drop(self, session_id: str) -> None:
        with self._lock:
            self._used.pop(session_id, None)

    def touch(self, path: str) -> None:
        """Note that a tool named the session of ``path``."""
        parts = path.split("/")
        with self._lock:
            if len(parts) > 2 and parts[1] == "sessions" and parts[2] in self._used:
                self._used[parts[2]] = time.monotonic()

    def look(self) -> None:
        """Ask the server for each session once, which is what keeps it open."""
        now = time.monotonic()
        with self._lock:
            self._used = {
                name: used for name, used in self._used.items() if now - used < self.AT_MOST_S
            }
            names = list(self._used)
        for name in names:
            request = urllib.request.Request(f"{_BASE_URL}/api/sessions/{name}")
            try:
                with urllib.request.urlopen(request, timeout=30):
                    pass
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    self.drop(name)
            except (OSError, http.client.HTTPException):
                # The server is away; the next tool call is what tells the agent.
                continue

    def _keep(self) -> None:
        while True:
            time.sleep(self.EVERY_S)
            self.look()


_KEPT_OPEN = _KeptOpen()


def _problem_text(problem: dict[str, Any], status: int) -> str:
    """A refusal as the agent reads it: what is wrong, all the server says about it (what
    the case lacks, what depends on an element), and the next step."""
    text = f"{problem.get('title', 'API error')} ({status}): {problem.get('detail') or ''}"
    more = {name: value for name, value in problem.items() if name not in _PROBLEM_FIELDS and value}
    if more:
        told = json.dumps(more, ensure_ascii=False)
        text += " " + (told if len(told) <= _MOST_PROBLEM else told[:_MOST_PROBLEM] + "...")
    recovery = (problem.get("recovery") or {}).get("kind")
    if recovery:
        text += f" Recovery: {recovery}. {_NEXT_STEP.get(recovery, '')}".rstrip()
    return text


def _api(
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    timeout: float = 330,
    root: str = "/api",
) -> Any:
    """Call the TENSA HTTP API; raise a readable error on ProblemDetails, and when the
    server does not answer."""
    _KEPT_OPEN.touch(path)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        f"{_BASE_URL}{root}{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data else {},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as e:
        try:
            problem = json.loads(e.read())
        except Exception:
            problem = {"title": e.reason}
        raise _ToolError(_problem_text(problem, e.code)) from None
    except OSError as e:
        # Refused, reset, or no answer within the timeout.
        raise _ToolError(
            f"TENSA at {_BASE_URL} did not answer: {getattr(e, 'reason', e)}"
        ) from None
    except http.client.HTTPException as e:
        # An answer cut short (``IncompleteRead``), or one that is not HTTP.
        raise _ToolError(f"TENSA at {_BASE_URL} did not answer in full: {e!r}") from None
    try:
        return json.loads(raw) if raw else {"status": "ok"}
    except ValueError:
        raise _ToolError(
            f"TENSA at {_BASE_URL} answered {method} {root}{path} with a body that is not JSON"
        ) from None


_INSTRUCTIONS = (
    "Tools for TENSA, a power-system platform that runs several engines: ANDES, Sienna, "
    "pandapower and VeraGrid. Typical flow: list_workspace_files (list_examples and "
    "add_example put a ready-made case in the workspace first) -> create_session -> "
    "load_case (or start_blank_system and add_element) -> list_analyses -> describe_analysis "
    "-> run_analysis -> close_session. list_analyses says what "
    "can be calculated from the case as it stands, what is missing for the rest, and which "
    "engines do each analysis; for one that is not ready, analysis_needs names each value it "
    "waits for and fill_values puts them in; list_engines says why an engine is not available. run_analysis runs one on one engine or on several at once "
    "and compares their answers; it leaves the open case alone, so editing goes on after "
    "it. A run that takes long answers with its result_id while it goes on: "
    "wait_for_analysis waits for it and stop_analysis ends it. An answer too long to read "
    "at once comes shortened: its 'cut' names what was left out and read_result reads it. A session belongs to no engine: it "
    "holds the case, its edits and its disturbances in TENSA's own form, and an engine gets "
    "them when it runs something. The tools run_pflow, run_tds, run_eig and run_dispatch take "
    "the engine as an argument, and their answer names the one that ran. The case can be changed "
    "before a run and after one, and the next run is of the case as it then stands. Elements are named by keys (get_keys) in analyses, and by model "
    "and idx (get_topology) in the tools that edit. list_api and call_api reach the rest of TENSA's HTTP API."
)


def _new_server() -> tuple[MCPServer, type[Exception]]:
    """The MCP server named ``tensa``, and the exception a tool raises for the agent to
    read, on whichever major of the ``mcp`` SDK is installed.

    2.x calls the class ``MCPServer`` and takes the server's version. It shows the agent
    the text of its ``ToolError`` only; any other exception is answered with the tool's
    name alone. 1.x, which upstream still patches and another tool in the same
    environment may hold, calls it ``FastMCP`` and takes no version, and the server under
    it then answers a client's handshake with the version of the library, which a client
    shows as TENSA's. A module the SDK needs and cannot find is named as itself, not
    reported as a missing extra.
    """
    try:
        from mcp.server.mcpserver import MCPServer
        from mcp.server.mcpserver.exceptions import ToolError
    except ModuleNotFoundError as missing:
        if missing.name in {"mcp", "mcp.server"}:
            raise SystemExit(
                "The MCP server needs the optional 'mcp' dependency.\n"
                "Install it with: pip install 'tensa[mcp]'"
            ) from missing
        if missing.name != "mcp.server.mcpserver":
            raise
    else:
        return MCPServer("tensa", instructions=_INSTRUCTIONS, version=__version__), ToolError
    # mypy reads 2.x, whose ``mcp.server.fastmcp`` only raises an error naming the new class.
    from mcp.server.fastmcp import FastMCP  # type: ignore[attr-defined, unused-ignore]
    from mcp.server.fastmcp.exceptions import ToolError as FastMCPToolError

    server = FastMCP("tensa", instructions=_INSTRUCTIONS)
    server._mcp_server.version = __version__
    return server, FastMCPToolError


mcp, _ToolError = _new_server()


# The most seconds an analysis is waited for: a little over the server's own limit, which
# then answers with what happened.
_ANALYSIS_WAIT = 6 * 3600 + 60

# The answers that were too long to give whole, and those of the last analyses, for
# ``read_result``.
_RESULTS: OrderedDict[str, Any] = OrderedDict()
_RESULTS_LOCK = threading.Lock()
_MOST_RESULTS = 8

# The most characters of JSON in one answer. Agent runtimes cut or refuse a longer one,
# and what is lost there cannot be read again.
_MOST_CHARACTERS = 40_000
_ROWS = 200
# A dictionary with more names than this is a table (a line for each element), not a record.
_RECORD_FIELDS = 60
_MOST_TEXT = 4000
# The most places ``cut`` names one by one.
_MOST_CUTS = 40


def _keep(answer: Any, result_id: str | None = None) -> str:
    """Hold an answer for ``read_result``, and say by which name."""
    name = result_id or uuid.uuid4().hex[:12]
    with _RESULTS_LOCK:
        _RESULTS[name] = answer
        _RESULTS.move_to_end(name)
        while len(_RESULTS) > _MOST_RESULTS:
            _RESULTS.popitem(last=False)
    return name


def _kept(result_id: str) -> Any:
    """The whole answer that was held under ``result_id``."""
    with _RESULTS_LOCK:
        if result_id in _RESULTS:
            return _RESULTS[result_id]
    raise _ToolError(
        f"no result {result_id!r}: the last {_MOST_RESULTS} are kept; ask for it again "
        "(run the analysis again)"
    )


def _place(value: Any, path: str) -> Any:
    """What an answer holds at ``path``."""
    read = 0
    for step in re.finditer(r'\.?([^.\[\]]+)|\[(\d+)\]|\[("(?:[^"\\]|\\.)*")\]', path):
        if step.start() != read:
            break
        read = step.end()
        name, index, quoted = step.groups()
        try:
            if index is not None:
                value = value[int(index)]
            else:
                value = value[json.loads(quoted) if quoted is not None else name]
        except (KeyError, IndexError, TypeError):
            before = path[: step.start()] or "the answer"
            holds = f"; {before} has {', '.join(map(str, list(value)[:20]))}" if isinstance(value, dict) else ""
            holds = f"; {before} has {len(value)} entries" if isinstance(value, list) else holds
            raise _ToolError(f"the result has nothing at {path!r}{holds}") from None
    if read != len(path):
        raise _ToolError(f"the path {path!r} cannot be read; one is outcomes[0].document.tables")
    return value


def _given(document: dict[str, Any] | str) -> Any:
    """A document sent as it is, or the one an earlier answer holds at ``result_id/place``."""
    if not isinstance(document, str):
        return document
    result_id, _, path = document.partition("/")
    return _place(_kept(result_id), path)


def _step(path: str, name: str) -> str:
    """The place of ``name`` under ``path``, as ``read_result`` reads it."""
    if re.search(r'[.\[\]"]', name) or not name:
        return f"{path}[{json.dumps(name)}]"
    return f"{path}.{name}" if path else name


def _excerpt(
    value: Any, rows: int, path: str, cut: dict[str, int], fields: int = _RECORD_FIELDS,
    thin: bool = False,
) -> Any:
    """``value`` with no list longer than ``rows``; ``cut`` gets the length of each that was.

    The samples of a series or a curve are thinned over their whole length, all in the
    same places, so that a shortened curve still has its shape and its end. Any other list
    keeps its first entries, the rows of a matrix among them, whose places belong to the
    keys of its columns. So does a dictionary with more names than ``fields`` (a line for
    each element), and a long text keeps its beginning.
    """
    if isinstance(value, dict):
        names = list(value)
        if len(names) > max(rows, fields):
            cut[path] = len(names)
            names = names[: max(rows, fields)]
        return {
            name: _excerpt(value[name], rows, _step(path, str(name)), cut, fields, thin=True)
            for name in names
        }
    if isinstance(value, str) and len(value) > _MOST_TEXT:
        cut[path] = len(value)
        return value[:_MOST_TEXT]
    if not isinstance(value, list):
        return value
    kept: range | list[int] = range(len(value))
    if len(value) > rows:
        cut[path] = len(value)
        samples = thin and all(item is None or isinstance(item, (int, float)) for item in value)
        if samples and rows > 1:
            kept = _thinned(len(value), -(-(len(value) - 1) // (rows - 1)))
        else:
            kept = range(rows)
    return [_excerpt(value[i], rows, f"{path}[{i}]", cut, fields) for i in kept]


def _length(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, default=str))


def _shown_cuts(cut: dict[str, int]) -> dict[str, Any]:
    """The places that were cut. Where they are many, those that differ only in an index
    are told as one, ``series[*].y``, with the longest length among them."""
    if len(cut) <= _MOST_CUTS:
        return dict(cut)
    alike: dict[str, int] = {}
    for place, length in cut.items():
        name = re.sub(r"\[\d+\]", "[*]", place)
        alike[name] = max(alike.get(name, 0), length)
    shown = sorted(alike)[:_MOST_CUTS]
    told: dict[str, Any] = {name: alike[name] for name in shown}
    if len(alike) > len(shown):
        told["..."] = f"{len(alike) - len(shown)} more places"
    return told


def _fitted(value: Any, rows: int, beside: Any = None) -> tuple[Any, dict[str, Any]]:
    """``value`` with at most ``rows`` entries in a list, fewer where that is still too long
    for one answer, and what was cut. ``beside`` is what the answer holds with the two."""
    room = _MOST_CHARACTERS - _length({**(beside or {}), "answer": None, "cut": None})
    fields = _RECORD_FIELDS
    while True:
        cut: dict[str, int] = {}
        short = _excerpt(value, rows, "", cut, fields)
        shown = _shown_cuts(cut)
        if _length(short) + _length(shown) <= room:
            return short, shown
        if rows > 1:
            rows = max(1, rows // 2)
        elif fields > 4:
            fields //= 2
        else:
            return None, {"": "nothing of it fits; read_result reads it part by part"}


def _sized[**P](tool: Callable[P, Any]) -> Callable[P, Any]:
    """Hold what a tool answers to a length an agent can read, and say how to read the rest."""

    @functools.wraps(tool)
    def answered(*args: P.args, **kwargs: P.kwargs) -> Any:
        answer = tool(*args, **kwargs)
        if _length(answer) <= _MOST_CHARACTERS:
            return answer
        said = {"result_id": _keep(answer), "note": _CUT_NOTE}
        short, cut = _fitted(answer, _ROWS, said)
        return {"result_id": said["result_id"], "answer": short, "cut": cut, "note": _CUT_NOTE}

    return answered


_CUT_NOTE = (
    "This answer was too long and is shortened. cut names each place that was, with its full "
    "length; read_result reads one with the result_id and the place as path."
)


@mcp.tool()
@_sized
def list_workspace_files() -> Any:
    """List case files (xlsx/raw/dyr/json/m) available in the server workspace."""
    return _api("GET", "/workspace/files")


# What ``list_examples`` shows of each case; the rest (citations, licence terms, the checks)
# comes with ``list_examples(example_id=...)``.
_EXAMPLE_BRIEF = (
    "id", "title", "summary", "category", "size", "holds", "default", "in_workspace",
    "differs", "available",
)


@mcp.tool()
@_sized
def list_examples(example_id: str | None = None) -> Any:
    """List the example cases TENSA can add to the workspace with add_example.

    Each has an id, a title, what it is for, its size, what data it holds (the network,
    dynamics, costs, machine-impedance, ratings, areas), whether it is already in the workspace (and,
    for a bundled case, whether that file differs from the one TENSA ships: add_example
    with overwrite puts the shipped one in its place) and where its file comes from. With example_id, returns that one case in full: its
    citations (give them when the case is used in a result), licence, changes made to the
    data, caveats, the analyses it is ready for, and how its results were checked.
    """
    entries = _api("GET", "/examples")["examples"]
    if example_id is not None:
        for entry in entries:
            if entry["id"] == example_id:
                return entry
        known = ", ".join(entry["id"] for entry in entries)
        raise _ToolError(f"no example case {example_id!r}; the cases are: {known}")
    return [
        {
            **{key: entry[key] for key in _EXAMPLE_BRIEF},
            "source": entry["provenance"]["kind"],
            "licence": entry["licence"]["name"],
        }
        for entry in entries
    ]


@mcp.tool()
@_sized
def add_example(example_id: str, overwrite: bool = False) -> Any:
    """Copy an example case into the workspace, then load it with load_case.

    Returns the files written (the case file first, as 'primary') and any warnings. A file
    that is already in the workspace is left alone and the call fails unless overwrite is
    true. The case's source, citations and licence are recorded in EXAMPLE-SOURCES.md in
    the workspace.
    """
    quoted = urllib.parse.quote(example_id, safe="")
    return _api("POST", f"/examples/{quoted}/add?overwrite={'true' if overwrite else 'false'}")


@mcp.tool()
@_sized
def create_session() -> Any:
    """Create a session, which holds one case with its edits and disturbances. Returns session_id.

    A session has no engine: every engine list_engines gives as available can run on its
    case, each when it is asked to. A session stays open while you think, for up to an hour
    without a call; close it with close_session when you are done.
    """
    created = _api("POST", "/sessions")
    _KEPT_OPEN.add(created.get("session_id"))
    return created


@mcp.tool()
@_sized
def close_session(session_id: str) -> Any:
    """Close a session and free the processes its engines run in."""
    _KEPT_OPEN.drop(session_id)
    return _api("DELETE", f"/sessions/{session_id}")


@mcp.tool()
@_sized
def load_case(
    session_id: str,
    primary_path: str,
    addfiles: list[str] | None = None,
) -> Any:
    """Load a case file (path relative to the server workspace; e.g. 'ieee14_full.xlsx').

    Optional addfiles attach dynamic data (e.g. a .dyr next to a .raw).
    Returns the topology summary (buses, lines, generators, ...).
    Opening a case needs no engine, so a case that no engine can run opens too, and can be
    edited and saved. list_analyses says what can be calculated from it, and on which engine.
    """
    body: dict[str, Any] = {"primary_path": primary_path}
    if addfiles:
        body["addfiles"] = addfiles
    return _api("POST", f"/sessions/{session_id}/case", body)


@mcp.tool()
@_sized
def start_blank_system(
    session_id: str, replace: bool = False, freq_hz: float = 60.0, base_mva: float = 100.0
) -> Any:
    """Start an empty system in the session, to build a case with add_element.

    replace puts it in the place of a case that is open, whose unsaved edits are lost.
    freq_hz is the rated frequency (50 or 60) and base_mva the power every per-unit value
    of the network is on.

    Add the buses first, then what stands on them: a Slack (the reference), PV generators,
    PQ loads, Line for lines and transformers, Shunt, and for a time-domain run the
    machines (GENROU or GENCLS, with gen naming their generator) and their controllers.
    describe_element gives the parameters of each. export_case writes the case to a file.
    """
    return _api(
        "POST",
        f"/sessions/{session_id}/blank",
        {"replace": replace, "freq_hz": freq_hz, "base_mva": base_mva},
    )


@mcp.tool()
@_sized
def reload_case(session_id: str, keep_edits: bool = False) -> Any:
    """Go back to the case as its file has it, dropping the edits and the disturbances of the session.

    keep_edits=true keeps the edits and drops only the disturbances. Nothing needs a
    reload before a change or another run: every run starts from the case at 0 s.
    """
    query = "?keep_edits=true" if keep_edits else ""
    return _api("POST", f"/sessions/{session_id}/reload{query}", {})


@mcp.tool()
@_sized
def get_topology(session_id: str) -> Any:
    """Get the current system topology: buses, lines, transformers, generators, loads, shunts, controllers."""
    return _api("GET", f"/sessions/{session_id}/topology")


@mcp.tool()
@_sized
def add_fault(
    session_id: str, bus_idx: str, tf: float, tc: float, xf: float = 0.05, rf: float = 0.0
) -> Any:
    """Register a three-phase bus fault applied from t=tf to t=tc seconds.

    xf/rf are the fault reactance/resistance in pu. It belongs to the case, so a run_tds in
    any engine applies it.
    """
    spec = {"kind": "fault", "bus_idx": bus_idx, "tf": tf, "tc": tc, "xf": xf, "rf": rf}
    return _api("POST", f"/sessions/{session_id}/disturbances", {"disturbances": [spec]})


@mcp.tool()
@_sized
def add_toggle(session_id: str, model: str, dev_idx: str, t: float) -> Any:
    """Register a connect/disconnect event for a device (e.g. model='Line', dev_idx='Line_6') at time t.

    It belongs to the case, so a run_tds in any engine applies it. An engine that cannot
    switch that kind of device refuses the run and says so.
    """
    spec = {"kind": "toggle", "model": model, "dev_idx": dev_idx, "t": t}
    return _api("POST", f"/sessions/{session_id}/disturbances", {"disturbances": [spec]})


@mcp.tool()
@_sized
def add_alter(
    session_id: str, model: str, dev_idx: str, src: str, t: float, method: str, amount: float
) -> Any:
    """Register a parameter change at time t.

    method is one of '+', '-', '*', '/', '=' (e.g. model='PQ', dev_idx='PQ_1',
    src='p0', method='*', amount=1.2 raises that load 20% at t). Use
    get_alterable_params to discover valid src names for a model. It belongs to the case, so
    a run_tds in any engine applies it; an engine that has no such change refuses the run and
    says so.
    """
    spec = {
        "kind": "alter", "model": model, "dev_idx": dev_idx,
        "src": src, "t": t, "method": method, "amount": amount,
    }
    return _api("POST", f"/sessions/{session_id}/disturbances", {"disturbances": [spec]})


@mcp.tool()
@_sized
def get_alterable_params(session_id: str, model: str) -> Any:
    """List the parameter names add_alter takes for a model (e.g. 'PQ')."""
    return _api("GET", f"/sessions/{session_id}/topology/models/{model}/alterable_params")


@mcp.tool()
@_sized
def run_pflow(
    session_id: str,
    tolerance: float | None = None,
    max_iterations: int | None = None,
    flat_start: bool | None = None,
    enforce_q_limits: bool | None = None,
    method: str | None = None,
    engine: str | None = None,
) -> Any:
    """Solve the power flow. Returns convergence flag and solution summary.

    engine is the one to solve it with (list_engines); left out, the first that is available.

    Every setting is optional and applies to this run only. tolerance is the
    mismatch in pu below which the solver stops (1e-12 to 1e-2, default 1e-6);
    max_iterations is the iteration limit (1 to 1000, default 25); flat_start
    starts every bus from 1 pu at angle 0; enforce_q_limits holds a generator
    at its qmin or qmax when its reactive power goes past one. If the solution
    does not converge, retry with a higher max_iterations, flat_start, or a
    looser tolerance. A converged result has a summary of generation, load,
    losses and slack output.
    method is the solver: ANDES takes NR (the default), dishonest
    or NK; Sienna takes ac or newton (the default), trust_region,
    levenberg_marquardt, robust_homotopy, gradient_descent (slow, give it many
    iterations), or dc and ptdf-dc for a DC power flow, whose reactive power
    fields are null. In Sienna the AC power flow takes tolerance,
    max_iterations and enforce_q_limits, and a DC one none of them. A setting the engine
    does not have is refused with 422. Engines: andes, sienna, pandapower, veragrid.
    """
    body = {
        key: value
        for key, value in (
            ("tolerance", tolerance),
            ("max_iterations", max_iterations),
            ("flat_start", flat_start),
            ("enforce_q_limits", enforce_q_limits),
            ("method", method),
            ("engine", engine),
        )
        if value is not None
    }
    return _api("POST", f"/sessions/{session_id}/pflow", body)


@mcp.tool()
@_sized
def run_tds(
    session_id: str,
    tf: float,
    dae_vars: list[str] | None = None,
    controllers: list[dict[str, Any]] | None = None,
    load_model: str | None = None,
    engine: str | None = None,
    leave_out_unsupported: bool = False,
    pflow: dict[str, Any] | None = None,
) -> Any:
    """Run a time-domain simulation from t=0 to t=tf seconds (batch; registered disturbances apply).

    engine is the one to run it in (list_engines); left out, the first that is available.
    A case with dynamic models the engine does not have is refused with 422 and the list of
    them; leave_out_unsupported=true runs without those.

    Synchronous — returns when the simulation finishes (server caps wall time at 300 s).
    dae_vars names ANDES variables to record, as list_dae_variables gives them
    ('omega GENROU 1'); their values at every step come back under "traces".
    controllers closes frequency loops on batteries and other distributed
    generation devices (list_tds_controllers names them). Each is an object:
    {"type": "droop", "model": "ESD1", "idx": 1, "gain": MW per Hz, "deadband": Hz,
    "p_max": MW} or {"type": "ffr", "model": "ESD1", "idx": 1, "power": MW,
    "trigger_deviation": Hz, "trigger_rocof": Hz/s, "hold": s}, both with optional
    "frequency" ("coi" or "bus"), "period" (s between samples, 0.1 by default),
    "t_start" (s) and "ramp" (MW/s). What each did, with its samples (t,
    frequency, command, output, soc), comes back under "controllers". They start
    afresh in every run.
    pflow has the settings of the power flow the run starts from, by the names run_pflow
    has for them ({"enforce_q_limits": true}); an earlier run_pflow has no part in it.
    load_model ('impedance' or 'power') makes that of every load in the run.
    Left out, or 'as-case', a load follows the shares of constant impedance,
    current and power the case gives it, and one with none is a constant
    impedance. dae_vars and controllers are of ANDES; the traces of the other
    engines are named quantity|key. Engines: andes, sienna, veragrid.
    """
    body: dict[str, Any] = {"tf": tf}
    if dae_vars:
        body["dae_vars"] = dae_vars
    if controllers:
        body["controllers"] = controllers
    if load_model is not None:
        body["load_model"] = load_model
    if engine is not None:
        body["engine"] = engine
    if leave_out_unsupported:
        body["leave_out_unsupported"] = True
    if pflow:
        body["pflow"] = pflow
    return _api("POST", f"/sessions/{session_id}/tds", body)


@mcp.tool()
@_sized
def list_tds_controllers(session_id: str) -> Any:
    """List the controllers run_tds takes and the devices of the loaded case they can command.

    "types" are the kinds ('droop', 'ffr'); "targets" are the batteries and other
    distributed generation devices (ESD1, PVD1, EV1, EV2), each with its own power
    limit in MW ("p_limit") and the ANDES variables that show a controller at work
    on it ("variables": pass them as dae_vars). "coi_available" says whether the
    case has the synchronous machines the default frequency reading needs.
    Needs no run. Engines: andes.
    """
    return _api("GET", f"/sessions/{session_id}/tds/controllers")


@mcp.tool()
@_sized
def list_dae_variables(
    session_id: str,
    q: str | None = None,
    kind: str | None = None,
    model: str | None = None,
    limit: int = 100,
) -> Any:
    """List the ANDES variables of the loaded case that run_tds can record.

    Names read '<variable> <Model> <idx>' ('omega GENROU 1', 'vf GENROU 2'); pass
    them as dae_vars. q is words that must all appear in the name, whatever
    their case; kind is 'x' (state) or 'y' (algebraic); model narrows to one
    ANDES model ('GENROU'). Needs no run. Engines: andes.
    """
    params = {
        key: value
        for key, value in (("q", q), ("kind", kind), ("model", model), ("limit", limit))
        if value is not None
    }
    query = urllib.parse.urlencode(params)
    return _api("GET", f"/sessions/{session_id}/dae-variables?{query}")


@mcp.tool()
@_sized
def get_response_metrics(
    session_id: str,
    tf: float,
    dae_vars: list[str],
    t_start: float | None = None,
    t_end: float | None = None,
) -> Any:
    """Run a time-domain simulation and describe how each named ANDES variable responds.

    Per variable: initial and final value, peak and nadir (with times), the
    steepest rate of change over 0.5 s, settling time (2 % band), overshoot and
    the damping ratio and frequency of its oscillation. t_start / t_end narrow
    the window the metrics are read over (a fault applied at t=1 s: t_start=1).
    The values are in ANDES's units (per unit for speed and voltage). The
    traces themselves are not returned; use run_tds for them. Takes 1 to 64
    variables. A run with more samples than the metrics take is read at every
    second or third sample, and the answer says so ("every_nth_sample"). Engines: andes.
    """
    # What POST /response-metrics takes in one request. Read here and not at the
    # top of the module: this is a client of the HTTP API, and the module that
    # holds the limits brings the server with it (the wrapper, numpy, pyarrow).
    from tensa.api.schemas import MAX_METRIC_SAMPLES, MAX_METRIC_SERIES

    # What the metrics would refuse is refused here, before the run is made for it.
    named = len(dict.fromkeys(dae_vars))
    if named == 0:
        raise _ToolError(
            "dae_vars names no variable: give at least one ANDES variable to describe "
            "(list_dae_variables lists them)."
        )
    if named > MAX_METRIC_SERIES:
        raise _ToolError(
            f"dae_vars names {named} variables; the metrics describe at most "
            f"{MAX_METRIC_SERIES} in one call."
        )
    run = _api(
        "POST",
        f"/sessions/{session_id}/tds",
        {"tf": tf, "dae_vars": dae_vars, "engine": "andes"},
    )
    traces = run.get("traces")
    if not traces or not traces.get("variables"):
        return {
            "converged": run.get("converged"),
            "final_t": run.get("final_t"),
            "error": "The run recorded none of the variables, so there is no response to describe.",
        }
    # One series may hold ``MAX_METRIC_SAMPLES`` samples, and a long run of one
    # or two variables records more: thin it rather than lose the run to a 422.
    samples = len(traces["t"])
    every = 1 if samples <= MAX_METRIC_SAMPLES else -(-samples // (MAX_METRIC_SAMPLES - 1))
    kept = _thinned(samples, every)
    t = [traces["t"][i] for i in kept]
    body: dict[str, Any] = {
        "series": [
            {"name": v["name"], "t": t, "y": [v["values"][i] for i in kept]}
            for v in traces["variables"]
        ]
    }
    for key, value in (("t_start", t_start), ("t_end", t_end)):
        if value is not None:
            body[key] = value
    metrics = _api("POST", "/response-metrics", body)
    answer = {
        "converged": run["converged"],
        "final_t": run["final_t"],
        "truncated": traces["truncated"],
        "metrics": metrics["results"],
    }
    if every > 1:
        answer["every_nth_sample"] = every
    return answer


def _thinned(samples: int, every: int) -> range | list[int]:
    """The samples to keep of ``samples`` when only every ``every``-th is: the
    first, each ``every``-th after it, and the last, which is where the run ended."""
    if every <= 1:
        return range(samples)
    kept = list(range(0, samples, every))
    if kept[-1] != samples - 1:
        kept.append(samples - 1)
    return kept


@mcp.tool()
@_sized
def get_operating_point(session_id: str, engine: str | None = None) -> Any:
    """Read the operating point a run left: bus voltages/angles, line flows, generator outputs, load consumption.

    engine is the one whose run is read; left out, the one that ran last. After a TDS in
    ANDES this is the final simulated state. After an edit it is refused, since what
    the run found is of another system. Engines: andes, sienna, pandapower, veragrid.
    """
    query = f"?{urllib.parse.urlencode({'engine': engine})}" if engine is not None else ""
    return _api("GET", f"/sessions/{session_id}/operating-point{query}")


@mcp.tool()
@_sized
def get_messages(session_id: str, level: str = "warning", after: int = 0) -> Any:
    """Read what the engines said while this session's commands ran.

    A run that converged can still carry a warning (a device whose
    initialisation failed, a limit that was not adjusted), and a run that did
    not converge says why. level is the lowest to return: 'warning' (the default)
    gives warnings and errors, 'info' adds how each run went, 'error' only
    errors. Each message has its level, the command that was running (source),
    the logger and the text. A message that was repeated is listed once, with
    its repeat count; if the count grew after you read it, it comes back under a
    new number with the larger count. Pass next_after back as after to read only
    what came since. Needs no run and does not wait for one in progress.
    """
    query = urllib.parse.urlencode({"level": level, "after": after})
    return _api("GET", f"/sessions/{session_id}/messages?{query}")


@mcp.tool()
@_sized
def run_eig(
    session_id: str,
    engine: str | None = None,
    leave_out_unsupported: bool = False,
    pflow: dict[str, Any] | None = None,
) -> Any:
    """Run small-signal eigenvalue analysis; the power flow it stands on is solved first.

    pflow has the settings of that power flow, by the names run_pflow has for them
    ({"enforce_q_limits": true}); an earlier run_pflow has no part in it.

    engine is the one to run it in (list_engines); left out, the first that is available.
    A case with dynamic models the engine does not have is refused with 422 and the list of
    them; leave_out_unsupported=true runs without those. Engines: andes, sienna, veragrid.
    """
    body: dict[str, Any] = {}
    if engine is not None:
        body["engine"] = engine
    if leave_out_unsupported:
        body["leave_out_unsupported"] = True
    if pflow:
        body["pflow"] = pflow
    return _api("POST", f"/sessions/{session_id}/eig", body)


@mcp.tool()
@_sized
def list_engines() -> Any:
    """List the engines, with what each can do.

    Each entry has name, available (with unavailable_reason when false),
    versions, the formats it writes, its routines with their options, and the
    operations it has. Needs no session.
    """
    return _api("GET", "/engines")


@mcp.tool()
@_sized
def get_keys(session_id: str) -> Any:
    """List every element's key in the loaded case, each with bucket, model, idx and source, plus any problems.

    A key names an element the same way in every engine (bus:7,
    branch:7-8-1, gen:1-1, gen:1-1/exciter); use it to match elements
    across engines and to read neutral results. Empty lists when no case
    is loaded.
    """
    return _api("GET", f"/sessions/{session_id}/keys")


@mcp.tool()
@_sized
def network_matrix(session_id: str, kind: str = "ptdf", engine: str | None = None) -> Any:
    """Read a network matrix of the open case.

    kind is ptdf (the default), lodf, ybus or incidence; an engine that does not make the one
    asked for refuses it. The answer is per unit on the case's base_mva: rows and cols name
    each axis (an arc {from, to, keys} or a bus {bus, key}), values holds a dense matrix row
    by row, entries the nonzeros of a ybus. GET /sessions/<id>/ybus (call_api) has the
    admittance matrix ANDES builds. engine left out is the first that is available. Engines:
    sienna, pandapower, veragrid.
    """
    asked = {"kind": kind} | ({"engine": engine} if engine is not None else {})
    query = urllib.parse.urlencode(asked)
    return _api("GET", f"/sessions/{session_id}/network-matrix?{query}")


@mcp.tool()
@_sized
def run_dispatch(
    session_id: str,
    network_model: str = "copper_plate",
    duals: bool = False,
    v_min_pu: float | None = None,
    v_max_pu: float | None = None,
) -> Any:
    """Run the one-period economic dispatch of the open case.

    network_model is copper_plate (the default), dc, ptdf or ac (the full
    AC equations, solved with Ipopt). With ac every bus is held to the case's
    voltage limits; v_min_pu and v_max_pu are those of the buses the case
    gives none, and are needed for them. The answer holds objective_check_per_h
    (the cost as MATPOWER counts it, recomputed from the dispatch and the
    file's gencost, the constant terms included), objective_per_h (the
    solver's objective in $/h, which leaves the constant terms out) and
    fixed_per_h (their sum, the difference between the two), generators keyed by neutral key
    (gen:<bus>-<id>) each with p_mw, bus, id and idx, slacks (every slack
    variable past 1e-6 MW), and duals only when duals is true. The case
    needs generator cost data: a PSS/E .raw carries none (422); a MATPOWER
    .m case does. Engines: sienna.
    """
    body: dict[str, Any] = {"network_model": network_model}
    if duals:
        body["duals"] = True
    if v_min_pu is not None:
        body["v_min_pu"] = v_min_pu
    if v_max_pu is not None:
        body["v_max_pu"] = v_max_pu
    return _api("POST", f"/sessions/{session_id}/dispatch", body)


@mcp.tool()
@_sized
def convert_result(
    kind: str,
    engine: str,
    result: dict[str, Any] | str,
    versions: dict[str, str] | None = None,
    study: dict[str, Any] | None = None,
    keys: list[dict[str, Any]] | None = None,
    status: str = "completed",
) -> Any:
    """Turn one engine result into a neutral results document (tensa_results: 1). Needs no session.

    kind is pflow, tds or eig. result is the engine's own result as its
    API answered it: for pflow the POST /pflow response, for tds the
    "traces" object of a batch run ({t, variables, truncated}), for eig
    the POST /eig response. engine is the engine that produced it. For an
    ANDES tds result, keys is the session's keys lookup as get_keys lists
    it (a Sienna result names its columns neutrally already). The answer
    holds "document" (the neutral document), "skipped" (each column left
    out and why) and "notes". Feed "document" to compare_results.
    An answer that came shortened is given by its result_id in place of the result, with
    the place in it after a slash: "<result_id>/traces".
    """
    body: dict[str, Any] = {
        "kind": kind, "engine": engine, "result": _given(result), "status": status,
    }
    if versions is not None:
        body["versions"] = versions
    if study is not None:
        body["study"] = study
    if keys is not None:
        body["keys"] = keys
    return _api("POST", "/results/convert", body)


@mcp.tool()
@_sized
def compare_results(
    reference: dict[str, Any] | str,
    comparison: dict[str, Any] | str,
    tolerances: dict[str, Any] | None = None,
) -> Any:
    """Compare two neutral results documents (as convert_result answers them). Needs no session.

    reference is the document the comparison is read against; differences
    are comparison minus reference, and radian differences are wrapped to
    [-pi, pi). The answer compares the power flow first (rows per key,
    "operating_point_differs" when a row is outside its tolerance), then
    per series the largest and time-weighted RMS difference over the
    overlap of the time ranges with the swing of the reference, then the
    eigenvalues matched as modes. Unmatched keys and modes are listed,
    never ignored; "not_comparable" holds the pairs that cannot be
    compared with the reason. tolerances overrides the defaults per
    quantity plus frequency_hz, damping_ratio and max_mode_distance.
    A document can also be named by where an earlier answer has it, which compares two
    run_analysis answers without sending them: "<result_id>/outcomes[0].document".
    """
    body: dict[str, Any] = {"reference": _given(reference), "comparison": _given(comparison)}
    if tolerances is not None:
        body["tolerances"] = tolerances
    return _api("POST", "/compare", body)


@mcp.tool()
@_sized
def add_element(session_id: str, model: str, params: dict[str, Any]) -> Any:
    """Add an element to the loaded case.

    The network is given in the fields of the case, in MW, MVAr, kV and per unit:
    {"model": "Bus", "params": {"idx": "1", "name": "North", "vn_kv": 12.47}}
    {"model": "Grid", "params": {"bus": 1, "v_set_pu": 1.0}} (the reference generator)
    {"model": "Generator", "params": {"bus": 2, "p_mw": 3, "v_set_pu": 1.0}}
    {"model": "Load", "params": {"bus": 3, "p_mw": 2.4, "q_mvar": 0.8}}
    {"model": "Line", "params": {"from_bus": 1, "to_bus": 2, "length_km": 3.2,
    "r_ohm_per_km": 0.2, "x_ohm_per_km": 0.35, "c_uf_per_km": 0.01}}, or r_ohm and x_ohm for
    the whole line, or r_pu, x_pu and b_pu.
    {"model": "Transformer", "params": {"from_bus": 3, "to_bus": 4, "rate_mva": 5,
    "vk_percent": 6, "pk_kw": 40}}, or r_pu and x_pu of its rating.
    model can also be any model describe_element lists by group (GENROU, IEEET1, ...), with
    its parameters, and the names of a model of the network work too (PQ with p0, per unit of
    the system). A reference to another device ("bus", "gen", "syn") may be sent as "5" or 5.
    The answer names the element created (model and idx) and the job that added it; read the
    topology for the case after it. An element is added to the case and needs no engine;
    list_analyses says where an engine has no model for it.
    """
    return _api("POST", f"/sessions/{session_id}/elements", {"model": model, "params": params})


@mcp.tool()
@_sized
def describe_element(model: str | None = None) -> Any:
    """The models add_element takes, and the parameters of one.

    Without model: every model by group (Exciter, TurbineGov, Motor, DCLink, ...),
    each with a line on what it is. With the name of a group: the models of that group.
    With the name of a model (GENROU, IEEET1, ...): its parameters,
    the ones add_element cannot do without with "required" true. For the network (Bus, Line,
    Transformer, Load, Generator, Grid, Shunt) also "fields": the same element in the case's
    words and units, which add_element and edit_element take, with "given_as" the ways of
    giving the impedance of a branch. Each has what it is for
    ("info"), its unit, the value it takes when it is left out ("default"), and for a
    reference the group or model it names ("refers_to"): send the idx of a device of it.
    GET /sessions/<id>/models/<model>/doc (call_api) has the equations ANDES gives it.
    Needs no session.
    """
    schema = _api("GET", "/topology/schema")
    models, kinds, network = schema["models"], schema["kinds"], schema["fields"]
    groups: dict[str, dict[str, str]] = {}
    for name, kind in kinds.items():
        groups.setdefault(kind["group"], {})[name] = kind["info"] or ""
    if model is None:
        return {"groups": groups}
    if model in groups and model not in models:
        return {"group": model, "models": groups[model]}
    called = schema["called"].get(model.strip().lower())
    if model not in models and called is not None:
        model = called
    if model not in models and model not in network:
        raise _ToolError(
            f"no model {model!r} to add. The groups are: {', '.join(groups)}. "
            f"The models are: {', '.join(sorted(models))}"
        )

    def told(meta: dict[str, Any]) -> dict[str, Any]:
        """One parameter without what goes without saying."""
        return {
            name: value
            for name, value in meta.items()
            if name != "more" and value is not None and value != []
        }

    in_its_words = {
        name: value
        for name, value in (
            ("fields", [told(meta) for meta in network.get(model, [])]),
            ("given_as", schema["given_as"].get(model)),
        )
        if value
    }
    of = model if model in kinds else "Line"
    return {
        "model": model,
        "group": kinds[of]["group"],
        "info": kinds[of]["info"],
        **in_its_words,
        "params": [told(meta) for meta in models[of]],
    }


@mcp.tool()
@_sized
def edit_element(session_id: str, model: str, idx: str, params: dict[str, Any]) -> Any:
    """Edit parameters of one element: params maps each name to its new value.

    An element of the network takes the fields of the case ({"p_mw": 2.4}, {"vk_percent": 6})
    as add_element does, and the names of its model. model is the one the topology lists it
    under (PQ for a load), or the word add_element takes.
    The case can be edited before a run and after one; every engine's next run is of the case
    as it then stands.
    """
    quoted_model = urllib.parse.quote(model, safe="")
    quoted_idx = urllib.parse.quote(idx, safe="")
    return _api(
        "PUT",
        f"/sessions/{session_id}/elements/{quoted_model}/{quoted_idx}",
        {"params": params},
    )


@mcp.tool()
@_sized
def delete_element(session_id: str, model: str, idx: str, cascade: bool = False) -> Any:
    """Delete an element.

    422 with "dependents" and "disturbances" when other elements name it
    or disturbances act on it: delete those first, or send cascade=true to
    delete them with it. The answer is the topology plus "deleted" and
    "disturbances", what went.
    """
    quoted_model = urllib.parse.quote(model, safe="")
    quoted_idx = urllib.parse.quote(idx, safe="")
    query = urllib.parse.urlencode({"cascade": "true" if cascade else "false"})
    return _api("DELETE", f"/sessions/{session_id}/elements/{quoted_model}/{quoted_idx}?{query}")


@mcp.tool()
@_sized
def undo_last_edit(session_id: str) -> Any:
    """Take back the last add, edit or delete. The topology's "undo" names the edit it acts on, null when there is none."""
    return _api("POST", f"/sessions/{session_id}/undo-last-edit", {})


@mcp.tool()
@_sized
def redo_edit(session_id: str) -> Any:
    """Put back the edit undo_last_edit took back. A delete put back is refused with 422 and the list if anything else has come to depend on the element."""
    return _api("POST", f"/sessions/{session_id}/redo-edit", {})


@mcp.tool()
@_sized
def list_export_formats() -> Any:
    """List the file formats a case can be exported to: which engines read each, what it
    keeps of a case and what it leaves out, and why one cannot be written here."""
    return _api("GET", "/export-formats")["formats"]


@mcp.tool()
@_sized
def export_case(session_id: str, format: str, filename: str, overwrite: bool = False) -> Any:
    """Write the open case, its edits included, to the workspace in the format of any engine.

    format is one of list_export_formats. tensa is TENSA's own workbook and holds everything
    of the case; xlsx is the ANDES workbook. The others are andes-json, psse, matpower,
    pandapower, veragrid and tensa-case (the case document as JSON). The extension is added when filename has none. Answers the files
    written and notes on what of this case they do not hold. The open case is not changed.
    """
    return _api(
        "POST",
        f"/sessions/{session_id}/export",
        {"format": format, "filename": filename, "overwrite": overwrite},
        timeout=_ANALYSIS_WAIT,
    )


@mcp.tool()
@_sized
def list_analyses(session_id: str, ready_only: bool = False) -> Any:
    """List every analysis TENSA has, and whether the open case has the data for it.

    Per analysis: routine (the name run_analysis takes), label, group, description, ready,
    missing (what the case lacks and how to add it), engines (those that can run it here),
    unavailable (the others, with the reason) and comparable (whether two engines' answers
    can be compared). values_to_fill is how many values make one that is not ready so:
    analysis_needs names them and fill_values puts them in the case. some_wait is what only
    some of its engines or options need, with the engines or the option before each.
    options_to_give names the options run_analysis has to be given for it, for which there is
    no default. describe_analysis gives one's options and result tables.
    """
    entries = _api("GET", f"/sessions/{session_id}/analyses")["analyses"]
    return [
        {
            **{name: entry[name] for name in ("routine", "label", "group", "description", "ready")},
            "missing": [item["detail"] for item in entry["missing"]],
            "values_to_fill": sum(item["values"] for item in entry["missing"]),
            "some_wait": [_said_of_some(item) for item in entry["conditional"]],
            "options_to_give": [
                option["name"]
                for option in entry["options"]
                if option["required"] and option.get("default") is None
            ],
            "engines": [item["engine"] for item in entry["engines"] if item["available"]],
            "unavailable": {
                item["engine"]: item["reason"] for item in entry["engines"] if not item["available"]
            },
            "comparable": entry["comparable"],
        }
        for entry in entries
        if entry["ready"] or not ready_only
    ]


def _said_of_some(item: dict[str, Any]) -> str:
    """What only some of the engines or the options of an analysis wait for, with which."""
    who = ", ".join(item["engines"])
    return f"{'; '.join(part for part in (who, item['when']) if part)}: {item['detail']}"


def _elements_named(entry: dict[str, Any]) -> set[str]:
    """The kinds of element the options of an analysis name."""
    options = [*entry["options"], *(o for engine in entry["engines"] for o in engine["options"])]
    named = {kind for option in options for kind in option["elements"]}
    return named | {
        kind for option in options for column in option["columns"] for kind in column["elements"]
    }


@mcp.tool()
@_sized
def describe_analysis(session_id: str, routine: str) -> Any:
    """Describe one analysis: every option with its unit, default, range and choices, the
    options only one engine takes (under engines), and the columns of its result tables.

    An option of kind key or keys names the kinds of element it takes (elements), and one of
    kind rows its columns, each with whether a row needs it. case_elements has the first
    keys of the open case for those kinds (get_keys has them all) and areas its area
    numbers. For an analysis that takes disturbances, each kind with its fields is listed.
    """
    listing = _api("GET", f"/sessions/{session_id}/analyses")
    entries = listing["analyses"]
    for entry in entries:
        if entry["routine"] == routine:
            named = _elements_named(entry)
            answer = {**entry, "case_elements": {
                kind: held for kind, held in listing["elements"].items() if kind in named
            }}
            if any(option["name"] == "from_area" for option in entry["options"]):
                answer["areas"] = listing["areas"]
            if "disturbances" in entry["takes"]:
                answer["case_elements"] = listing["elements"]
                answer["disturbances"] = listing["disturbances"]
            return answer
    known = ", ".join(entry["routine"] for entry in entries)
    raise _ToolError(f"no analysis {routine!r}; the analyses are: {known}")


@dataclass
class _Run:
    """One analysis under way, or ended. The server is asked from a thread of its own, so
    that a long run can be waited for in parts and stopped."""

    result_id: str
    session_id: str
    body: dict[str, Any]
    rows: int
    began: float = field(default_factory=time.monotonic)
    ended: threading.Event = field(default_factory=threading.Event)
    problem: str | None = None

    def ask(self) -> None:
        try:
            answer = _api(
                "POST", f"/sessions/{self.session_id}/analyses", self.body, timeout=_ANALYSIS_WAIT
            )
            _keep(answer, self.result_id)
        except Exception as exc:  # noqa: BLE001 - told to the agent that waits for the run
            self.problem = str(exc)
        finally:
            self.ended.set()


_RUNS: OrderedDict[str, _Run] = OrderedDict()
_MOST_WAIT = 600.0


def _run_named(result_id: str) -> _Run:
    run = _RUNS.get(result_id)
    if run is None:
        raise _ToolError(
            f"no analysis {result_id!r}: the last {_MOST_RESULTS} are kept; run it again"
        )
    return run


def _so_far(run: _Run, going: dict[str, Any]) -> dict[str, Any]:
    """The answers of the engines that have ended, in a run whose others still go: they are
    shown beside ``going``."""
    path = f"/sessions/{run.session_id}/analyses/{run.body['routine']}/so-far"
    try:
        found = _api("GET", path)
    except _ToolError:  # none has begun yet, or the last one has just ended
        return {"outcomes": [], "waiting": run.body["engines"]}
    short, cut = _fitted(found, run.rows, going)
    return {**(short or {}), "cut": cut}


def _run_answer(run: _Run, wait_s: float, so_far: bool = False) -> Any:
    """What a run found, once it has ended within ``wait_s`` seconds, or that it goes on."""
    if not 0 <= wait_s <= _MOST_WAIT:
        raise _ToolError(f"wait_s has to be from 0 to {_MOST_WAIT:g}")
    if not run.ended.wait(wait_s):
        going = {
            "result_id": run.result_id,
            "state": "running",
            "routine": run.body["routine"],
            "engines": run.body["engines"],
            "seconds": round(time.monotonic() - run.began, 1),
            "next": "wait_for_analysis waits for it, stop_analysis ends it",
        }
        return going | (_so_far(run, going) if so_far else {})
    if run.problem is not None:
        raise _ToolError(run.problem)
    said = {"result_id": run.result_id, "state": "ended"}
    short, cut = _fitted(_kept(run.result_id), run.rows, said)
    return {**said, **(short or {}), "cut": cut}


def _need_told(item: dict[str, Any]) -> dict[str, Any]:
    """One need as an agent reads it: the sentence, and a row for each value to fill in."""
    told: dict[str, Any] = {"id": item["id"], "detail": item["detail"]}
    if item["engines"]:
        told["engines"] = item["engines"]
    if item["when"]:
        told["when"] = item["when"]
    if item["places"]:
        told["fill"] = "one of these elements" if item["enough"] == "one" else "every one"
        told["places"] = [
            {
                name: place[name]
                for name in ("key", "name", "field", "label", "unit", "now", "why", "suggestion")
                if place[name] not in (None, "")
            }
            | ({"takes": place["choice"]["value"]} if place["choice"] else {})
            for place in item["places"]
        ]
    return told


@mcp.tool()
@_sized
def analysis_needs(session_id: str, routine: str) -> Any:
    """What one analysis needs of the open case: each value that is missing, and where it goes.

    missing is what every engine of it waits for, some_wait what only the engines or the
    option named there wait for, and assumed what the case does not say and what is taken
    instead. A place is one value: the key of the element, the field, its unit, why it is
    needed and, when there is an honest one, a suggestion with its source; takes is the one
    value of a place that is no number. A suggestion is a
    typical value or one read off another element: tell the user which you take and from
    where, or ask for the real ones. fill says whether one element is enough. Put the values
    in with fill_values.
    """
    listing = _api("GET", f"/sessions/{session_id}/analyses?{urllib.parse.urlencode({'routine': routine})}")
    (entry,) = listing["analyses"]
    return {
        "routine": entry["routine"],
        "label": entry["label"],
        "ready": entry["ready"],
        "missing": [_need_told(item) for item in entry["missing"]],
        "some_wait": [_need_told(item) for item in entry["conditional"]],
        "assumed": [_need_told(item) for item in entry["assumed"]],
    }


@mcp.tool()
@_sized
def fill_values(
    session_id: str, values: dict[str, dict[str, Any]], routine: str | None = None
) -> Any:
    """Put the values an analysis waits for into the open case, on any number of elements.

    values holds them by key and field as analysis_needs names them, each in the unit given
    there: {"gen:1-1": {"cost_c1": 20, "p_min_mw": 0, "p_max_mw": 250}}. All are taken or
    none; a refusal lists every value that will not do and why. One undo_last_edit takes them
    back. It works after a run too: reset true says that results found before are of the case
    as it was, so run them again. With routine, says whether that analysis is ready now and
    what it still waits for. Every engine reads the new values.
    """
    body: dict[str, Any] = {"values": values}
    if routine is not None:
        body["routine"] = routine
    done = _api("POST", f"/sessions/{session_id}/analyses/fill", body)
    answer = {"filled": done["filled"], "reset": done["reset"]}
    entries = done["readiness"]["analyses"]
    if routine is None:
        answer["ready"] = [entry["routine"] for entry in entries if entry["ready"]]
        return answer
    (entry,) = entries
    return answer | {
        "routine": routine,
        "ready": entry["ready"],
        "missing": [_need_told(item) for item in entry["missing"]],
        "some_wait": [_need_told(item) for item in entry["conditional"]],
    }


@mcp.tool()
@_sized
def analysis_rows(session_id: str, routine: str, option: str, keys: list[str] | None = None) -> Any:
    """Rows to begin from for a table an analysis asks for (relays, tap changers, line lengths).

    Works for an option of kind rows that describe_analysis shows with a from_case sentence:
    one row for each element in keys, or for every one in service. They are made of the case's
    ratings and impedances and of usual values; a null still has to be given, and notes say
    what was worked out. Check them, change what you know better and send them in options of
    run_analysis, on any engine.
    """
    return _api(
        "POST",
        f"/sessions/{session_id}/analyses/rows",
        {"routine": routine, "option": option, "keys": keys},
    )


@mcp.tool()
@_sized
def run_analysis(
    session_id: str,
    routine: str,
    engines: list[str],
    options: dict[str, Any] | None = None,
    engine_options: dict[str, dict[str, Any]] | None = None,
    load_model: str | None = None,
    disturbances: list[dict[str, Any]] | None = None,
    tolerances: dict[str, Any] | None = None,
    max_rows: int = 40,
    wait_s: float = 45,
) -> Any:
    """Run one analysis of the open case on one engine, or on several and compare them.

    routine and engines are names list_analyses gives; options go to every engine and
    engine_options to one ({"pandapower": {"method": "iwamoto"}}), as describe_analysis
    lists them. The case is taken as it stands, edits included, and the session is not
    changed. One engine's failure hides no other's answer: each outcome says whether it
    ran, with its results document or its problem, and notes that say what the engine
    could not represent. out_of_step of a 'tds' outcome says when and which machines lost
    step, null where they kept it. unsolved names the engines that ran and found no solution, with the
    reason; comparisons hold every other engine against the first that has a solution.

    For 'tds', disturbances replaces what acts in the open case; left out, the case's own
    events and the session's disturbances act, and [] is a run with nothing acting. Each
    has a kind, times in seconds, and as target the key of an element (get_keys):
    {"kind": "bus_fault", "bus": "bus:7", "t_on": 1.0, "t_clear": 1.1, "r_pu": 0, "x_pu": 0.0001},
    {"kind": "branch_trip", "target": "branch:7-8-1", "t": 1.0} and branch_close,
    {"kind": "gen_trip", "target": "gen:2-1", "t": 1.0},
    {"kind": "load_step", "target": "load:7-1", "t": 1.0, "p_mw": 100, "q_mvar": 20} (what the
    load draws from then on), {"kind": "setpoint", "target": "gen:2-1", "t": 1.0,
    "signal": "p_ref", "value": 0.05, "method": "+"} (also v_ref, q_ref, omega_ref) and
    {"kind": "set", "target": key, "t": 1.0, "param": name, "value": number}.
    load_model ('impedance' or 'power') makes that of every load in 'tds' and 'eig'. Left out,
    a load follows the shares of constant impedance, current and power the case gives it, and
    one with none is a constant impedance; the notes say which.

    An engine does one analysis of a session at a time: a second one on it waits for the
    first, while other engines are free for theirs. The first run of an engine takes longer,
    while it starts. A run that has not ended
    after wait_s seconds (0 to 600) is answered with "state": "running" and goes on:
    wait_for_analysis waits for it, stop_analysis ends it.

    A long table comes with its first max_rows rows and a long series thinned to as many
    samples, fewer where the answer would still be too long; "cut" gives the place and the
    full length of each. read_result reads the rest with the result_id, without running again.
    """
    if max_rows < 1:
        raise _ToolError("max_rows has to be 1 or more")
    if not 0 <= wait_s <= _MOST_WAIT:
        raise _ToolError(f"wait_s has to be from 0 to {_MOST_WAIT:g}")
    body: dict[str, Any] = {"routine": routine, "engines": engines}
    for name, value in (
        ("options", options),
        ("engine_options", engine_options),
        ("load_model", load_model),
        ("disturbances", disturbances),
        ("tolerances", tolerances),
    ):
        if value is not None:
            body[name] = value
    run = _Run(uuid.uuid4().hex[:12], session_id, body, max_rows)
    ended = [name for name, item in _RUNS.items() if item.ended.is_set()]
    for name in ended[: max(0, len(ended) - _MOST_RESULTS + 1)]:
        _RUNS.pop(name, None)
    _RUNS[run.result_id] = run
    threading.Thread(target=run.ask, name=f"analysis-{run.result_id}", daemon=True).start()
    return _run_answer(run, wait_s)


@mcp.tool()
@_sized
def wait_for_analysis(result_id: str, wait_s: float = 45, so_far: bool = False) -> Any:
    """Wait for an analysis that run_analysis left running, on whichever engine it runs.

    Answers what run_analysis would have as soon as it ends, or "state": "running" with the
    seconds it has taken when it has not ended after wait_s seconds (0 to 600). With
    so_far, a run still going also shows the answers of the engines that have ended, with
    their comparisons, and names the others under waiting.
    """
    return _run_answer(_run_named(result_id), wait_s, so_far)


@mcp.tool()
@_sized
def stop_analysis(result_id: str) -> Any:
    """Stop an analysis that run_analysis left running, and answer what it had by then.

    Each engine's outcome says that it was stopped; an engine that had ended keeps its
    answer, and a time-domain run keeps what it had calculated. The session and its case
    stay open, and the next analysis starts the engines again.
    """
    run = _run_named(result_id)
    # A run that has only just been asked for is no job yet: the case is looked at first.
    until = time.monotonic() + 60
    stopped = False
    while not (stopped or run.ended.wait(0.2)) and time.monotonic() < until:
        for job in _api("GET", f"/sessions/{run.session_id}/jobs?kind=analysis"):
            asked = job["request_summary"]
            mine = all(asked.get(name) == run.body[name] for name in ("routine", "engines"))
            if mine and job["status"] in ("pending", "running"):
                _api("DELETE", f"/sessions/{run.session_id}/jobs/{job['id']}")
                stopped = True
    return _run_answer(run, 60)


@mcp.tool()
def read_result(result_id: str, path: str = "", offset: int = 0, limit: int = 200) -> Any:
    """Read a part of an earlier answer that was shortened, without asking for it again.

    path is one of the places its "cut" named (with a number in place of a *), or any other
    place in the answer, such as "outcomes[0].document.tables.pflow.buses" or
    "comparisons[0]"; left out, the whole. A list, a dictionary or a text is answered from
    offset on, at most limit entries of it (characters of a text, ten times as many), with
    its full length, and next_offset where there is more. The last 8 answers are kept.
    """
    whole = _kept(result_id)
    if offset < 0 or limit < 1:
        raise _ToolError("offset has to be 0 or more and limit 1 or more")
    value = _place(whole, path)
    if not isinstance(value, (list, dict, str)):
        return {"path": path, "value": value}
    count = min(limit * 10, _MOST_CHARACTERS // 2) if isinstance(value, str) else limit
    names = list(value) if isinstance(value, dict) else []

    def part(size: int) -> Any:
        if isinstance(value, dict):
            return {name: value[name] for name in names[offset : offset + size]}
        return value[offset : offset + size]

    while _length(part(count)) > _MOST_CHARACTERS and count > 1:
        count = max(1, count // 2)
    shown = part(count)
    answer: dict[str, Any] = {"path": path, "length": len(value), "offset": offset, "value": shown}
    if _length(shown) > _MOST_CHARACTERS:
        # One entry alone is too long: it comes shortened, with the places that were cut.
        first = names[offset] if isinstance(value, dict) else offset
        inside = _step(path, first) if isinstance(first, str) else f"{path}[{first}]"
        short, cut = _fitted(_place(whole, inside), _ROWS)
        answer |= {"value": {first: short} if isinstance(value, dict) else [short]}
        answer["cut"] = {
            f"{inside}{'.' if place and place[0] != '[' else ''}{place}": length
            for place, length in cut.items()
        }
    if offset + count < len(value):
        answer["next_offset"] = offset + count
    return answer


@mcp.tool()
@_sized
def list_api(search: str | None = None) -> Any:
    """List the routes of TENSA's HTTP API, for what no other tool does (snapshots, reports,
    sweeps, bundles, saving under another name). search keeps the routes with that text in
    the path or the summary. call_api calls one.
    """
    wanted = (search or "").lower()
    return [
        {"method": method.upper(), "path": path.removeprefix("/api"), "summary": item.get("summary", "")}
        for path, methods in _api("GET", "/openapi.json", root="")["paths"].items()
        for method, item in methods.items()
        if wanted in f"{path} {item.get('summary', '')}".lower()
    ]


@mcp.tool()
@_sized
def call_api(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    """Call one route of TENSA's HTTP API by the method and path list_api gives, with the
    ids filled in ("/sessions/<id>/snapshots"). Only routes that answer JSON can be read.
    A route whose body you do not know refuses an empty one ({}) with the fields it needs.
    """
    path = path.removeprefix("/api")
    if not path.startswith("/") or method.upper() not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        raise _ToolError("method is GET, POST, PUT, PATCH or DELETE, and path starts with '/'")
    return _api(method.upper(), path, body)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _spawn_server(workspace: str) -> str:
    """Start a private `tensa serve` child and wait until it answers."""
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "tensa", "serve",
         "--workspace", workspace, "--port", str(port), "--bind", "127.0.0.1"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    atexit.register(proc.terminate)
    base = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise SystemExit("tensa serve child exited during startup")
        try:
            with urllib.request.urlopen(f"{base}/api/sessions", timeout=2):
                return base
        except (urllib.error.URLError, OSError):
            time.sleep(0.3)
    raise SystemExit("tensa serve child did not become ready within 60 s")


def run(url: str | None, workspace: str | None) -> None:
    """Entry point used by the ``tensa mcp`` CLI subcommand."""
    global _BASE_URL
    if workspace is not None:
        _BASE_URL = _spawn_server(workspace)
    elif url is not None:
        _BASE_URL = url.rstrip("/")
    mcp.run()  # stdio transport
