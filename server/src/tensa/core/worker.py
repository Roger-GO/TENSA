"""Per-session subprocess worker.

This module is the entry point for ``multiprocessing.Process``. It runs in a
fresh Python process spawned by ``SessionManager`` (one worker per session)
and communicates with the FastAPI parent via two ``multiprocessing.Pipe``
endpoints (``ctrl`` for commands, ``data`` for responses).

Threading model inside the worker:

- **Main thread** — owns the ``Wrapper`` instance and the integration loop
  during ``run_tds``. Reads commands off the control Pipe, dispatches to the
  wrapper, writes results to the data Pipe. The TDS integration runs on this
  thread because ``ss.TDS.run()`` is synchronous and ``callpert`` fires from
  inside it.
- **Abort thread** — watches a ``multiprocessing.Event`` (``abort_event``).
  The parent sets the event via the control channel; the wrapper's
  ``callpert`` callback checks the event each invocation and sets
  ``ss.TDS.busted = True`` on detect. Decoupling abort polling from the data
  Pipe keeps the abort flag current even while ``callpert`` is blocked
  writing a frame to a full data Pipe.
- **Orphan-detection thread (macOS only)** — polls ``os.getppid()`` every 1 s.
  When the parent dies, ``getppid()`` returns 1 (init). The thread then
  ``os.kill(os.getpid(), SIGTERM)``. On Linux this thread is unnecessary
  because ``PR_SET_PDEATHSIG(SIGTERM)`` is set at entry.

A streaming run has no credit protocol. Frames go out on the data Pipe as fast
as the solver produces them, and the one thing that paces the solver is that
``Pipe.send`` blocks while the pipe's buffer is full, so it can run no faster
than the parent reads. The parent reads without waiting for any client; a
client that falls behind is sent a ``resync`` (see
``SessionManager.attach_to_run``), never waited for.

The worker ignores SIGINT: a terminal sends Ctrl+C to every process in the
foreground group, and the parent alone decides when workers stop.

The worker enables ``faulthandler``: a crash inside a C extension (a segfault in
the sparse solver, an abort from a BLAS thread) otherwise kills the process
without a word, and the parent only learns that the pipe broke. With it, the
Python stack of every thread goes to the worker's stderr, which is the server's.

Wire protocol on the control Pipe (parent → worker):

    {"op": "load_case", "args": {"path": ..., "addfiles": [...]}, "seq": N}
    {"op": "add_disturbance", "args": {"spec": <dict>}, "seq": N}
    {"op": "run_pflow", "args": {"tolerance": ..., "max_iterations": ..., "flat_start": ..., "enforce_q_limits": ..., "method": ..., "n_factorize": ..., "linesearch": ...}, "seq": N}
    {"op": "run_tds", "args": {"tf": ..., "h": ...}, "seq": N}
    {"op": "reload_case", "args": {}, "seq": N}
    {"op": "topology", "args": {}, "seq": N}
    {"op": "alterable_params", "args": {"model": "Bus"}, "seq": N}
    {"op": "shutdown", "args": {}, "seq": N}

Wire protocol on the data Pipe (worker → parent):

    {"type": "result", "seq": N, "payload": <serializable>}
    {"type": "error", "seq": N, "category": "...", "detail": "..."}

Abort is signaled out-of-band via ``abort_event.set()``; the worker does NOT
acknowledge the abort, it only cooperatively terminates the active TDS.
"""

from __future__ import annotations

import contextlib
import dataclasses
import faulthandler
import mimetypes
import os
import signal
import site
import sys
import sysconfig
import tempfile
import threading
import time
import zoneinfo
from collections.abc import Callable, Sequence
from multiprocessing.connection import Connection
from multiprocessing.synchronize import Event as EventType
from typing import Any

from tensa.core.dae_vars import as_dict, dae_variables, resolve_dae_vars, search_dae_variables
from tensa.core.disturbance import AlterSpec, FaultSpec, ToggleSpec
from tensa.core.errors import (
    AndesAppError,
    DisturbanceCommitError,
    ElementHasDependentsError,
    EngineUnsupportedError,
    FillError,
    NoCaseLoadedError,
    TdsRequestError,
    UnsupportedModelsError,
    short_repr,
)
from tensa.core.messages import (
    PathScrubber,
    attach_log,
    begin_command,
    install_capture,
    uninstall_capture,
)
from tensa.core.pflow_notices import log_pflow_notices
from tensa.core.session_dirs import proc_stat_path

# AndesAppError catches the new ElementValidationError /
# ElementNotFoundError / SystemAlreadyLoadedError subclasses and forwards
# them with their class name as ``category``; the routes layer maps each
# to the right HTTP status (see api/error_mapping.py:map_worker_error).
from tensa.core.stream import (
    DEFAULT_VARS,
    VAR_GROUPS,
    StreamCollector,
    TraceRecorder,
    VarGroup,
    bus_idx_values_from_system,
    line_idx_values_from_system,
    pq_idx_values_from_system,
    run_tds_stream,
    syngen_idx_values_from_system,
    var_column_names,
)
from tensa.core.tds_controllers import ControllerBank, parse_controllers
from tensa.core.tds_controllers import log_notices as log_controller_notices
from tensa.core.tds_steps import StepClock, stored_step
from tensa.core.wrapper import Wrapper, tds_fixed_step, validate_step_size
from tensa.core.wrapper.tds import validate_integrator
from tensa.engines import frames
from tensa.engines.base import EngineRuntime, TdsStreamPlan
from tensa.engines.ops import ENGINE_OPS, engines_with_op
from tensa.engines.registry import load_runtime
from tensa.engines.routines import run_routine
from tensa.engines.series_names import (
    build_name,
    neutral_name_andes,
    state_name_andes,
)


def _set_parent_death_signal() -> None:
    """On Linux, request SIGTERM when the parent process dies.

    Uses ``prctl(PR_SET_PDEATHSIG, SIGTERM)`` via ctypes. No-op on non-Linux
    systems. The macOS orphan-detection thread covers Darwin separately.
    """
    if sys.platform != "linux":
        return
    try:
        import ctypes

        # PR_SET_PDEATHSIG = 1 (linux/prctl.h)
        libc = ctypes.CDLL("libc.so.6", use_errno=True)
        PR_SET_PDEATHSIG = 1
        libc.prctl(PR_SET_PDEATHSIG, signal.SIGTERM, 0, 0, 0)
    except OSError:  # pragma: no cover — libc not available
        pass


def _spawn_orphan_detector() -> None:
    """On macOS, spawn a daemon thread that self-SIGTERMs when the parent
    process dies (``os.getppid() == 1``).
    """
    if sys.platform != "darwin":
        return

    def _watch() -> None:
        while True:
            if os.getppid() == 1:
                os.kill(os.getpid(), signal.SIGTERM)
                return
            time.sleep(1.0)

    t = threading.Thread(target=_watch, name="orphan-detector", daemon=True)
    t.start()


def _ignore_sigint() -> None:
    """Leave Ctrl+C to the parent.

    A terminal delivers SIGINT to every process in the foreground group, workers
    included. The server stops its workers itself (a ``shutdown`` command, then
    SIGTERM), and a worker that raised ``KeyboardInterrupt`` instead would only
    print a traceback and die before the server asked it to. A TDS run is aborted
    through ``abort_event``, never by a signal.

    This runs when ``worker_main`` starts, so a Ctrl+C in the first seconds, while
    the child is still importing numpy and ANDES, is not covered.
    """
    # ValueError: not the main thread. OSError: the platform refuses.
    with contextlib.suppress(ValueError, OSError):
        signal.signal(signal.SIGINT, signal.SIG_IGN)


def _enable_faulthandler() -> None:
    """Have a native crash print the stack of every Python thread to stderr.

    Covers SIGSEGV, SIGFPE, SIGABRT, SIGBUS and SIGILL, and on Windows an access
    violation. A handler that is already installed (pytest's, when a test runs the
    worker in its own process, or ``PYTHONFAULTHANDLER``) is left as it is.

    Best effort: with no usable stderr (a Windows ``pythonw`` process has none) there
    is nowhere to write, and the worker runs without it.
    """
    if faulthandler.is_enabled():
        return
    # RuntimeError: ``sys.stderr`` is None. OSError and ValueError: it has no file
    # descriptor (``io.UnsupportedOperation`` is both), or it is closed.
    with contextlib.suppress(RuntimeError, OSError, ValueError, AttributeError):
        faulthandler.enable(all_threads=True)


def _warm_andes() -> None:
    """Import what the first case load would otherwise import, while the worker
    has nothing else to do.

    A fresh worker has not imported ANDES, so its first ``load_case`` pays for
    ``import andes``, for every model module the System builds, and for pandas,
    scipy and openpyxl, which the case readers pull in: about 1.0 s for IEEE 14,
    against 0.2 s for the same load once they are in. The web UI opens a session
    when the page loads, seconds before anyone picks a case, so imports done here
    cost the user nothing.

    The generated code in ``~/.andes/pycode`` is left alone on purpose. ANDES
    reloads it for every System it builds, so importing it here saves nothing.

    Best effort: a failure only means the first load imports whatever is missing,
    and reports the real error itself if there is one.
    """
    import importlib
    import logging

    try:
        import andes.models
        import andes.routines

        # The modules ``System()`` imports to build its models and routines: the two
        # lists ANDES's own registry walks (a test fails if an upgrade renames them).
        for module_name, _classes in andes.models.file_classes:
            importlib.import_module(f"andes.models.{module_name}")
        for module_name in andes.routines.all_routines:
            importlib.import_module(f"andes.routines.{module_name}")
    except Exception as exc:  # noqa: BLE001 — warming is an optimisation, never a failure
        logging.getLogger("tensa.worker").warning(
            "could not pre-import ANDES (%s: %s); the first case load will import it",
            exc.__class__.__name__,
            exc,
        )
        return
    for name in ("pandas", "scipy.sparse.linalg", "openpyxl"):
        with contextlib.suppress(ImportError):
            importlib.import_module(name)


def _warm_up_if_idle(ctrl: Connection, warm_up: Callable[[], None]) -> float | None:
    """Run the engine's warm-up, unless a command is already waiting.

    A command that arrives before the worker is up (a script that creates a
    session and loads a case at once) pulls in what it needs itself, and a warm-up
    first would only delay it. Called before the first ``recv``, so a command
    that arrives during the warm-up waits for it. A worker warms up only its own
    engine, and at most once.

    Returns the seconds the warm-up took, or ``None`` when it did not run.
    """
    try:
        if ctrl.poll(0):
            return None
    except (EOFError, OSError):
        return None
    started = time.monotonic()
    warm_up()
    return time.monotonic() - started


def _normalized_path(path: str) -> str:
    """``realpath`` plus ``normcase``: two spellings of one location (symlinks,
    and on Windows letter case and slashes) compare equal."""
    return os.path.normcase(os.path.realpath(path))


def _is_within(path: str, root: str) -> bool:
    """Whether ``path`` is ``root`` or lies beneath it; both normalized.

    Compares whole path components, so ``/ws/cases2`` is not within ``/ws/cases``.
    """
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:
        # Different drives on Windows, or one path relative and the other not.
        return False


def _interpreter_roots() -> tuple[str, ...]:
    """Directories that hold the interpreter's own files, normalized.

    ANDES reads data files from its install tree, the standard library reads its own and
    TENSA reads its own, so opens there are not worth a warning. Built from the
    interpreter's own idea of its layout (prefixes, ``sysconfig``, site directories)
    instead of a path pattern, so it holds for a venv, conda, Homebrew, python.org on
    Windows and a distro package alike. On a system-wide interpreter a prefix is a shared
    tree such as ``/usr``; the hook only logs, so a quiet open there costs nothing.
    """
    paths = sysconfig.get_paths()
    candidates = [
        sys.prefix,
        sys.exec_prefix,
        sys.base_prefix,
        sys.base_exec_prefix,
        *(paths.get(key, "") for key in ("stdlib", "platstdlib", "purelib", "platlib")),
        site.getusersitepackages(),
        # TENSA's own folder: the worker reads the example catalog and the cases TENSA bundles
        # from it, and in a source checkout installed for development it is under none of
        # the directories above.
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    ]
    # Very old virtualenv releases ship a ``site`` without ``getsitepackages``.
    with contextlib.suppress(AttributeError):
        candidates.extend(site.getsitepackages())
    roots = {_normalized_path(c) for c in candidates if c}
    # A filesystem root would trust every path.
    return tuple(sorted(r for r in roots if os.path.dirname(r) != r))


# Opens of these are the import system reading the interpreter's own code; not
# worth a log line wherever the file lives.
_QUIET_OPEN_SUFFIXES = (".py", ".pyc", ".so", ".pyd", ".pth")

# The ``tempfile`` module says what it creates through two audit events, which the hook
# below listens for: a file or directory made by this process is opened again as a matter
# of course (the pieces xlsxwriter saves a workbook from, the directory a report is written
# in). The set that remembers them is emptied when it passes this many.
_TEMPFILE_EVENTS = frozenset({"tempfile.mkstemp", "tempfile.mkdtemp"})
_MAX_REMEMBERED_TEMP_PATHS = 10_000


def _routine_files(*directories: str) -> frozenset[str]:
    """The files the libraries the worker imports open as a matter of course, normalized.

    ``dill`` opens the null device when it is imported, to learn the type of a file object,
    ``mimetypes`` reads the system's MIME type maps (``mimetypes.knownfiles``) the first time
    anything asks for a type, which ``openpyxl`` does, and ``dateutil`` reads the local time
    zone from ``/etc/localtime``. None of them reads anything of a case. Each of
    ``directories`` is itself one too (not what is in it): ``NamedTemporaryFile`` opens the
    temporary directory it makes its file in, on every platform. The installer also passes
    the files of ``_owner_marker_files`` here: each name is one exact path, never a tree.
    """
    local_time = () if os.name == "nt" else ("/etc/localtime",)
    names = (os.devnull, *getattr(mimetypes, "knownfiles", ()), *local_time, *directories)
    return frozenset(_normalized_path(name) for name in names)


def _owner_marker_files(owner_pid: int | None, platform: str | None = None) -> tuple[str, ...]:
    """The files outside the workspace that writing the session's owner marker reads, as
    ``write_owner_marker`` (``core/session_dirs.py``) reads them in this worker.

    The marker records when its owner started, which on Linux is a field of
    ``/proc/<pid>/stat`` (``process_start_time``), so that a later server can tell a reused
    pid. A Sienna state writes the marker on every load and an ANDES worker's clone manager
    when it makes its scratch folder. The pid is the one the marker names: ``owner_pid``,
    the server's, as the worker was handed it, or the worker's own when it was handed none,
    which is the marker code's own default. Only that pid's ``stat``, never ``/proc`` as a
    whole: another process's file there (its ``environ``, its memory) is no part of it.
    Other systems read no file for it (Windows asks the kernel, macOS does not record it).
    """
    if not (platform or sys.platform).startswith("linux"):
        return ()
    pid = os.getpid() if owner_pid is None else owner_pid
    return (proc_stat_path(pid),)


def _routine_trees() -> tuple[str, ...]:
    """The directories whose files the libraries the worker imports read as a matter of course,
    normalized: the time zone database, where ``zoneinfo`` looks it up.

    ``dateutil``, which ``pandas`` imports, reads ``/usr/share/zoneinfo/UTC`` to make its UTC
    zone, and the database holds time zones and nothing of a case. A Python the distribution
    packages keeps it under the interpreter's own tree, where it was quiet already; a
    Python from a toolcache or a framework build does not.

    ``matplotlib``, which VeraGrid and pandapower import, keeps its list of the fonts of the
    machine in a cache folder of its own, where :func:`_matplotlib_folders` looks for it.
    """
    return tuple(
        _normalized_path(directory) for directory in (*zoneinfo.TZPATH, *_matplotlib_folders())
    )


def _matplotlib_folders() -> tuple[str, ...]:
    """The folders ``matplotlib`` keeps its settings and font list in, as it chooses them.

    Worked out here and not asked of the library, whose import takes seconds a worker of
    ANDES has no need to spend.
    """
    own = os.environ.get("MPLCONFIGDIR")
    if own:
        return (own,)
    home = os.path.expanduser("~")
    folders = [os.path.join(home, ".matplotlib")]
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            folders.append(os.path.join(local, "matplotlib"))
    elif sys.platform.startswith("linux"):
        for name, usual in (("XDG_CACHE_HOME", ".cache"), ("XDG_CONFIG_HOME", ".config")):
            folders.append(
                os.path.join(os.environ.get(name) or os.path.join(home, usual), "matplotlib")
            )
    return tuple(folders)


def _remember_temp_path(made: set[str], path: object) -> None:
    """Note a file or directory that ``tempfile`` created, as the hook sees it before the open.

    Never raises: an exception from an audit hook comes out of the call it audits, here
    ``tempfile.mkstemp`` itself.
    """
    if not isinstance(path, (str, bytes, os.PathLike)):
        return
    try:
        text = os.fsdecode(path)
        # As in ``_out_of_workspace_open``: no file name holds a NUL, ``realpath`` raises
        # ValueError for one on POSIX and returns it unchanged on Windows.
        if "\0" in text:
            return
        key = _normalized_path(text)
    except (OSError, ValueError):
        return
    if len(made) >= _MAX_REMEMBERED_TEMP_PATHS:
        made.clear()
    made.add(key)


def _is_routine_open(
    real: str,
    routine_files: frozenset[str],
    made: set[str],
    routine_trees: Sequence[str] = (),
) -> bool:
    """Whether an open outside the workspace is one the worker makes by design: a file the
    libraries it imports open (``routine_files``), or anything in a directory they read from
    (``routine_trees``), or a file or a directory this process made through ``tempfile``
    (``made``, from ``_remember_temp_path``), or something inside such a directory.

    ``real`` is what ``_out_of_workspace_open`` answered. Another file of the temporary
    directory, one the process did not make, is not routine.
    """
    key = os.path.normcase(real)
    if key in routine_files or any(_is_within(key, tree) for tree in routine_trees):
        return True
    while True:
        if key in made:
            return True
        parent = os.path.dirname(key)
        if parent == key:
            return False
        key = parent


def _out_of_workspace_open(
    path: object, workspace_root: str, interpreter_roots: Sequence[str]
) -> str | None:
    """The resolved path to warn about for an ``open`` audit event, or ``None``
    when the open is inside the workspace, inside the interpreter's own tree, a
    code file, or not a filesystem path at all (an fd).

    ``workspace_root`` and ``interpreter_roots`` are normalized.
    """
    # PEP 578 'open' event args: (path, mode, flags). path may be a str, bytes,
    # int (fd), or PathLike. Only string-like paths matter for the boundary.
    if not isinstance(path, (str, bytes, os.PathLike)):
        return None
    try:
        text = os.fsdecode(path)
        # No file name holds a NUL, and the open itself fails on one. On POSIX
        # ``realpath`` raises ValueError for it; on Windows it returns the path
        # unchanged, so refuse it here to answer the same everywhere.
        if "\0" in text:
            return None
        real = os.path.realpath(text)
    except (OSError, ValueError):
        return None
    key = os.path.normcase(real)
    if _is_within(key, workspace_root):
        return None
    if key.endswith(_QUIET_OPEN_SUFFIXES):
        return None
    if any(_is_within(key, root) for root in interpreter_roots):
        return None
    return real


def _install_strict_fs_audit_hook(
    workspace: str | None, engine: str = "andes", owner_pid: int | None = None
) -> None:
    """Install a Python ``sys.audit`` hook (PEP 578, Python 3.8+) that logs
    file opens occurring outside the configured workspace.

    An open that is a stray is a warning. One the worker makes by design (see
    ``_is_routine_open``) is logged at debug, so a run of a bundled case is quiet and a
    read of anything else still shows. A worker has no log handler of its own beyond
    Python's default, which prints warnings, so the debug lines are for a developer who
    configures one.

    ``engine`` names the engine the session runs. A Sienna worker's Julia
    opens ``lock.pid`` and ``pyjuliapkg/meta.json`` in the Sienna project
    folder when it starts, which is outside the workspace and routine for
    that engine, so the project folder is a routine tree then and only then.

    ``owner_pid`` is the pid the worker was handed for the owner marker of its
    scratch folders; on Linux the marker reads that pid's ``/proc/<pid>/stat``
    (``_owner_marker_files``), which is routine for every engine.

    Best-effort only — the hook fires for ``open()`` events that travel
    through the Python interpreter. Reads from C extensions
    (numpy/openpyxl/pandas/SymEngine) bypass the hook and are NOT caught.
    The trust-model docstring documents this gap. For an actual workspace
    boundary, kernel-level enforcement (Linux seccomp, Landlock) is
    required and is deferred to the SaaS phase.
    """
    if workspace is None:
        return
    import logging

    log = logging.getLogger("tensa.worker.audit")
    workspace_root = _normalized_path(workspace)
    interpreter_roots = _interpreter_roots()
    made: set[str] = set()
    # The standard library finds the temporary directory by creating a file with a random
    # name in a candidate directory the first time it is asked, which is an open outside the
    # workspace that ``tempfile`` does not announce. It is asked here, before the hook is in.
    marker_files = _owner_marker_files(owner_pid)
    try:
        routine_files = _routine_files(tempfile.gettempdir(), *marker_files)
    except OSError:  # no usable temporary directory: nothing is made in one
        routine_files = _routine_files(*marker_files)
    routine_trees = _routine_trees()
    if engine == "sienna":
        from tensa.engines.sienna.environment import sienna_project

        routine_trees = (*routine_trees, _normalized_path(str(sienna_project())))

    def _hook(event: str, args: tuple[Any, ...]) -> None:
        if event != "open":
            if event in _TEMPFILE_EVENTS and args:
                _remember_temp_path(made, args[0])
            return
        if not args:
            return
        real = _out_of_workspace_open(args[0], workspace_root, interpreter_roots)
        if real is None:
            return
        if _is_routine_open(real, routine_files, made, routine_trees):
            log.debug("strict-fs: routine open outside the workspace: %s", real)
        else:
            log.warning("strict-fs: out-of-workspace open: %s", real)

    sys.addaudithook(_hook)


def _run_eig_andes(wrapper: Any, args: dict[str, Any]) -> Any:
    """The ANDES ``run_eig`` handler: ``EIG.run()`` takes no public arguments,
    and ``load_model`` says what the loads are in it."""
    wrapper.set_load_model(args.get("load_model"))
    return wrapper.run_eig()


def _serialize_dataclass(obj: Any) -> Any:
    """Convert a dataclass (or list/dict thereof) to a plain Python object
    that can be pickled across the Pipe and re-built on the parent side.

    The payload shape is intentionally simple: nested dicts/lists/primitives.
    The parent reconstructs domain objects using the same dataclass classes
    when needed, or surfaces them directly to the API layer (which converts
    to Pydantic models in Unit 4 / Unit 5).
    """
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {k: _serialize_dataclass(v) for k, v in dataclasses.asdict(obj).items()}
    if isinstance(obj, list):
        return [_serialize_dataclass(item) for item in obj]
    if isinstance(obj, dict):
        return {k: _serialize_dataclass(v) for k, v in obj.items()}
    return obj


def _disturbance_from_dict(spec_dict: dict[str, Any]) -> FaultSpec | ToggleSpec | AlterSpec:
    """Reconstruct a DisturbanceSpec from a dict that crossed the Pipe."""
    kind = spec_dict.get("kind")
    if kind == "fault":
        return FaultSpec(**spec_dict)
    if kind == "toggle":
        return ToggleSpec(**spec_dict)
    if kind == "alter":
        return AlterSpec(**spec_dict)
    raise ValueError(f"unknown disturbance kind: {kind!r}")


# ---- per-op handlers --------------------------------------------------------


def _handle_load_case(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return _serialize_dataclass(
        wrapper.load_case(args["path"], addfiles=args.get("addfiles"))
    )


def _handle_reload_case(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return _serialize_dataclass(wrapper.reload_case())


def _handle_topology(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return _serialize_dataclass(wrapper.topology_snapshot())


def _handle_list_keys(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """The keys of the loaded case's elements, in assignment order, with the
    problems the assignment noted. A listing is a read: with no case loaded the
    truthful answer is empty lists."""
    try:
        book = wrapper.keys()
    except NoCaseLoadedError:
        return {"keys": [], "problems": []}
    return {
        "keys": [
            {
                "key": entry.key,
                "bucket": entry.bucket,
                "model": entry.model,
                "idx": entry.idx,
                "source": entry.source,
            }
            for entry in book.entries()
        ],
        "problems": list(book.problems),
    }


def _handle_operating_point(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return _serialize_dataclass(wrapper.operating_point())


def _handle_fidelity(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """The fidelity entries of the loaded case. The states are found by comparing
    with ANDES (spec section 8), whose reader reports no record it left out, so
    only a device whose data ANDES does not act on has an entry. The case must be
    loaded: with none the wrapper's :class:`NoCaseLoadedError` propagates, as the
    ``topology`` op's does."""
    from tensa.engines.andes.models import differing_devices
    from tensa.engines.fidelity import difference_entry

    wrapper.topology_snapshot()
    return [difference_entry(name, key) for name, key in differing_devices(wrapper)]


def _handle_export_exchange(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Write the exchange without setting up or otherwise changing the case."""
    from tensa.engines.andes.exchange import export_exchange

    return export_exchange(wrapper, str(args["directory"]))


def _handle_case_document(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """The neutral case document of the loaded case (spec section 5). With no
    case loaded the wrapper's :class:`NoCaseLoadedError` propagates, as the
    ``topology`` op's does."""
    from tensa.engines.andes.case_doc import build_case_document

    return build_case_document(wrapper).model_dump(mode="json", by_alias=True)


def _handle_add_disturbance(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    spec = _disturbance_from_dict(args["spec"])
    return wrapper.add_disturbance(spec)


def _handle_in_service_at(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return wrapper.in_service_at(str(args["model"]), args["dev_idx"], float(args["t"]))


def _handle_setpoint_target(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return wrapper.setpoint_target(str(args["key"]), str(args["signal"]))


def _handle_list_disturbances(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Return the current ``_disturbance_log`` as JSON-serialisable dicts.

    Each entry is a Pydantic ``DisturbanceSpec`` (FaultSpec / ToggleSpec /
    AlterSpec); ``model_dump()`` round-trips through the discriminator so
    the parent side can re-build them via ``_disturbance_from_dict`` when
    needed (Unit 7 snapshot replay).
    """
    return [spec.model_dump() for spec in wrapper.list_disturbances()]


def _handle_replay_disturbances(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Replay the recorded disturbance log onto the current pre-setup System.

    Returns the count of specs replayed. No-op when the System is post-setup
    (logs a warning wrapper-side and returns 0).
    """
    return int(wrapper.replay_disturbances())


def _handle_clear_disturbances(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Clear the disturbance replay log without touching the System."""
    wrapper.clear_disturbances()
    return None


def _handle_silence_events(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Switch off what the case's own file has happen in time, before a run is set up."""
    del args
    return {"silenced": wrapper.silence_events()}


def _handle_add_element(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return _serialize_dataclass(
        wrapper.add_element(args["model"], args["params"])
    )


def _handle_edit_element(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return _serialize_dataclass(
        wrapper.edit_element(args["model"], args["idx"], args["params"])
    )


def _handle_create_blank(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return _serialize_dataclass(wrapper.create_blank(replace=bool(args.get("replace", False))))


def _handle_save_case(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    from tensa.core.layout import carry_layout_sidecar
    from tensa.core.matpower_writer import bus_numbers

    path = wrapper.save_case(args["format"], args["filename"])
    # A case saved under a new name opens with the diagram the open one has.
    # (A client that shows the diagram writes its current layout afterwards;
    # this is what a save through the API alone gets.) A ``.raw`` or ``.m``
    # file keeps no device idx, so the system read back from it is numbered
    # afresh. A ``.m`` whose buses were numbered afresh as well (a bus idx that
    # is not a positive integer) keeps nothing a layout could be matched by, so
    # a copy gets none, and a stale one beside it is removed.
    source = wrapper._case_path  # noqa: SLF001
    if (
        args["format"] == "m"
        and bus_numbers(wrapper._require_loaded())[1]  # noqa: SLF001
        and not wrapper._is_open_case_file(path)  # noqa: SLF001
    ):
        source = None
    carry_layout_sidecar(source, path, renumbered=args["format"] in ("raw", "m"))
    return {"path": str(path), "notes": wrapper.save_notes}


def _handle_fill_values(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Fill values into the case. The reply is the new topology with, beside it, ``filled``
    (what each field was before) and ``reset`` (whether a run had set the system up)."""
    result = wrapper.fill_values(args["values"])
    payload: dict[str, Any] = _serialize_dataclass(result.topology)
    payload["filled"] = [_serialize_dataclass(entry) for entry in result.filled]
    payload["reset"] = result.reset
    return payload


def _handle_undo_last_edit(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return _serialize_dataclass(wrapper.undo_last_edit())


def _handle_redo_edit(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return _serialize_dataclass(wrapper.redo_edit())


def _handle_delete_element(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Delete one element. The reply is the new topology with, beside it,
    what went: ``deleted`` (the elements) and ``disturbances``."""
    result = wrapper.delete_element(
        args["model"], args["idx"], cascade=bool(args.get("cascade", False))
    )
    payload: dict[str, Any] = _serialize_dataclass(result.topology)
    payload["deleted"] = [_serialize_dataclass(entry) for entry in result.deleted]
    payload["disturbances"] = [_serialize_dataclass(d) for d in result.disturbances]
    return payload


def _handle_alterable_params(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return list(wrapper.alterable_params(args["model"]))


def _handle_supported_models(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Every model ANDES ships, grouped as ANDES groups them. A read that needs
    no case: the wrapper builds a fresh System of its own for it."""
    return {"groups": wrapper.supported_models()}


def _handle_model_doc(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """ANDES's documentation text for one model. ``ModelDocError`` (a name
    that is no model) and ``ModelDocUnavailableError`` reach the route as the
    other wrapper errors do."""
    model = str(args["model"])
    return {"model": model, "doc": wrapper.model_doc(model)}


# ---- clone-on-write (Unit 21) ----------------------------------------------


def _handle_init_clone(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return wrapper.init_clone()


def _handle_apply_clone_edit(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return wrapper.apply_clone_edit(
        args["model"], args["idx"], args["param"], args["value"]
    )


def _handle_undo_clone_edit(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return wrapper.undo_clone_edit()


def _handle_redo_clone_edit(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return wrapper.redo_clone_edit()


def _handle_save_clone_as(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return wrapper.save_clone_as(args["name"], overwrite=bool(args.get("overwrite", False)))


def _handle_reset_clone(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return wrapper.reset_clone()


def _handle_clone_diff(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return wrapper.clone_diff(args["model"], args["idx"])


def _handle_run_pflow(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    # Only the settings the request names are forwarded; the wrapper refuses a
    # value out of range, so the worker does not rely on the REST body's checks.
    options = {
        key: args[key]
        for key in (
            "tolerance",
            "max_iterations",
            "flat_start",
            "enforce_q_limits",
            "method",
            "n_factorize",
            "linesearch",
        )
        if args.get(key) is not None
    }
    result = wrapper.run_pflow(**options)
    if result.converged:
        # Two effects of a solved power flow that ANDES does not log (a generator held
        # at a reactive limit, a load turned into an impedance): say them as warnings.
        log_pflow_notices(wrapper._require_loaded())  # noqa: SLF001
    return _serialize_dataclass(result)


def _handle_generate_report(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Generate a routine report (Unit 4 of the v2.0 plan; Unit 6 added EIG).

    Routines: ``pflow``, ``tds``, ``eig``. The handler reaches into
    the wrapper's loaded System (private accessor) — the report
    generator does not mutate state, only reads + tempfile-roundtrips
    the ``ss.PFlow.report()`` / ``ss.EIG.report()`` output.

    ANDES writes the case file's full path into the report's header. It is
    taken out before the report leaves the worker, as the paths in the
    messages ANDES logs are: the workspace reads relative to itself.
    """
    from tensa.core.report import (
        EigReportPrerequisiteError,
        PflowNotConvergedError,
        ReportGenerationError,
        ReportRoutine,
        TdsNotRunError,
        generate_report,
        without_server_paths,
    )

    routine_raw = args.get("routine")
    if routine_raw not in ("pflow", "tds", "eig"):
        raise AndesAppError(
            f"unknown report routine: {routine_raw!r}; expected 'pflow', 'tds', or 'eig'"
        )
    routine: ReportRoutine = routine_raw

    ss = wrapper._require_loaded()  # noqa: SLF001 — internal access by design

    try:
        payload = generate_report(ss, routine)
    except (
        PflowNotConvergedError,
        TdsNotRunError,
        EigReportPrerequisiteError,
        ReportGenerationError,
    ):
        # Re-raise so AndesAppError handling at the worker boundary
        # forwards the subclass name as ``category`` for the routes
        # layer to map to the right HTTP status.
        raise
    payload = without_server_paths(payload, PathScrubber(wrapper._workspace))  # noqa: SLF001
    return _serialize_dataclass(payload)


def _handle_run_eig(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire ``Wrapper.run_eig`` for Unit 6.

    Returns the serialized :class:`EigResult` dict (eigenvalues split
    into ``{real, imag}`` pairs, damping ratios, frequencies, mode
    count, state names, ``tds_initialized`` flag).

    ``load_model`` says what the loads are in it (``impedance`` or ``power``).
    """
    wrapper.set_load_model(args.get("load_model"))
    return _serialize_dataclass(wrapper.run_eig())


def _handle_run_eig_sweep(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire ``Wrapper.run_eig_sweep``: the eigenvalues at each value of one
    parameter of one device, each on a System of its own.

    Returns the serialized :class:`EigSweepResult` dict. The wrapper validates
    the target and the values; the worker does not rely on the REST body's
    checks.
    """
    return _serialize_dataclass(
        wrapper.run_eig_sweep(
            model=args["model"],
            idx=args["idx"],
            param=args["param"],
            values=args["values"],
        )
    )


def _handle_eig_participation(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Slice ``EIG.pfactors[mode_idx]`` and return per-state participation.

    Returns ``{mode_idx, participation: [{state_name, factor}, ...]}``.
    """
    mode_idx = int(args["mode_idx"])
    return wrapper.eig_participation(mode_idx)


def _handle_eig_state_matrix(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Return ``EIG.As`` (and ``EIG.mu``) packed as a ``.mat`` blob."""
    return wrapper.get_eig_state_matrix()


def _handle_run_cpf(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire ``Wrapper.run_cpf`` for Unit 12.

    Forwards ``direction`` / ``step`` / ``max_iter`` and the settings of
    :mod:`tensa.core.cpf_options` (``load_increase``,
    ``generator_increase``, ``enforce_q_limits``, ``stop_at``,
    ``parameterization``, ``tol``, ``corrector_max_iter``, ``step_min``,
    ``step_max``) from the request body as they are; ``run_cpf`` checks
    them. Returns a serialized :class:`CpfResult` dict.
    """
    return _serialize_dataclass(
        wrapper.run_cpf(
            direction=args.get("direction", "load"),
            step=args.get("step"),
            max_iter=args.get("max_iter"),
            load_increase=args.get("load_increase"),
            generator_increase=args.get("generator_increase"),
            enforce_q_limits=args.get("enforce_q_limits"),
            stop_at=args.get("stop_at", "nose"),
            parameterization=args.get("parameterization"),
            tol=args.get("tol"),
            corrector_max_iter=args.get("corrector_max_iter"),
            step_min=args.get("step_min"),
            step_max=args.get("step_max"),
        )
    )


def _handle_run_cpf_qv(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire ``Wrapper.run_cpf_qv`` for Unit 12.

    The bus_idx is required; ``q_range`` is optional (default 5.0
    matches ANDES's own default), and so is ``enforce_q_limits``.
    """
    bus_idx = str(args["bus_idx"])
    q_range_raw = args.get("q_range")
    q_range = float(q_range_raw) if q_range_raw is not None else 5.0
    return _serialize_dataclass(
        wrapper.run_cpf_qv(
            bus_idx=bus_idx,
            q_range=q_range,
            enforce_q_limits=args.get("enforce_q_limits"),
        )
    )


def _handle_compute_connectivity(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire ``Wrapper.compute_connectivity`` for Unit 17.

    Returns a serialized :class:`ConnectivityResult` dict
    (``island_count``, ``islands``, ``islanded_bus_idxes``). Empty
    ``args`` — the routine takes no parameters.
    """
    return _serialize_dataclass(wrapper.compute_connectivity())


def _handle_bus_admittance_matrix(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire ``Wrapper.bus_admittance_matrix``.

    Returns the serialized :class:`YbusResult` dict (``n_bus``, ``bus_idx``
    and the nonzero ``entries`` as ``row`` / ``col`` / ``re`` / ``im``). A
    computed result, not a listing: with no case loaded the
    ``NoCaseLoadedError`` propagates like the other case-requiring handlers.
    """
    return _serialize_dataclass(wrapper.bus_admittance_matrix())


def _handle_generate_measurements_from_pflow(
    wrapper: Wrapper, args: dict[str, Any]
) -> Any:
    """Wire ``Wrapper.generate_measurements_from_pflow`` for Unit 13.

    Forwards ``noise_seed`` from the request body. Returns a serialized
    :class:`MeasurementsGenerated` dict (``{count: int}``).
    """
    seed_raw = args.get("noise_seed")
    seed = int(seed_raw) if seed_raw is not None else None
    return _serialize_dataclass(
        wrapper.generate_measurements_from_pflow(noise_seed=seed)
    )


def _handle_run_se(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire ``Wrapper.run_se`` for Unit 13.

    Forwards the per-run options (``algorithm``, ``tol``, ``max_iter``,
    ``noise_seed``) when the request names them; the wrapper checks them,
    so the worker does not rely on the REST body's validation. Returns the
    serialized :class:`SeResult` dict (converged, iterations, mismatch,
    residuals, measurement_count, flagged_indices, algorithm, settings,
    chi_squared).
    """
    options = {
        key: args[key]
        for key in ("algorithm", "tol", "max_iter", "noise_seed")
        if args.get(key) is not None
    }
    return _serialize_dataclass(wrapper.run_se(**options))


def _handle_add_pmu(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire ``Wrapper.add_pmu`` for Unit 14.

    Args: ``{"bus_idx": <int|str>, "Ta": float?, "Tv": float?}``.
    Returns the serialized ``TopologyEntry`` for the newly-added PMU.
    """
    bus_idx = args.get("bus_idx")
    if bus_idx is None:
        raise AndesAppError("'bus_idx' is required for add_pmu")
    Ta_raw = args.get("Ta")
    Tv_raw = args.get("Tv")
    Ta = float(Ta_raw) if Ta_raw is not None else 0.05
    Tv = float(Tv_raw) if Tv_raw is not None else 0.05
    return _serialize_dataclass(
        wrapper.add_pmu(bus_idx, Ta=Ta, Tv=Tv)
    )


def _handle_list_pmus(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire ``Wrapper.list_pmus`` for Unit 14.

    Returns a list of serialized ``TopologyEntry`` dicts (one per PMU);
    empty list when no PMUs have been placed yet.
    """
    return _serialize_dataclass(wrapper.list_pmus())


def _handle_delete_pmu(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire ``Wrapper.delete_pmu`` for Unit 14. Returns ``None``."""
    idx = args.get("idx")
    if idx is None:
        raise AndesAppError("'idx' is required for delete_pmu")
    wrapper.delete_pmu(idx)
    return None


def _handle_export_pmu_csv(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire ``Wrapper.export_pmu_csv`` for Unit 14.

    Returns the CSV text body verbatim (UTF-8 string). The route layer
    sets ``Content-Type: text/csv`` and a ``Content-Disposition``
    suggesting ``andes-pmu-<run_id>.csv``.
    """
    return wrapper.export_pmu_csv()


def _handle_upload_profile(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire ``Wrapper.upload_profile`` for Unit 15.

    Args: ``{"filename": str, "content_bytes": bytes}``. Returns the
    absolute path of the on-disk xlsx (string). The bytes payload
    crosses the worker Pipe; profiles are typically small (KB range
    for hourly data over 24 h) so this stays well within Pipe
    tolerance.
    """
    filename = args.get("filename")
    if not isinstance(filename, str):
        raise AndesAppError("'filename' is required for upload_profile")
    content_bytes = args.get("content_bytes")
    if not isinstance(content_bytes, (bytes, bytearray)):
        raise AndesAppError(
            "'content_bytes' is required for upload_profile (bytes)"
        )
    return wrapper.upload_profile(filename, bytes(content_bytes))


def _handle_add_timeseries(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire ``Wrapper.add_timeseries`` for Unit 15.

    Args: ``{"profile_path": str, "sheet": str, "fields": str,
    "model": str, "dev": str|int, "dests": str, "tkey": str?,
    "mode": int?}``. Returns the serialized ``TopologyEntry`` for the
    newly-added TimeSeries.
    """
    required = ("profile_path", "sheet", "fields", "model", "dev", "dests")
    for key in required:
        if args.get(key) is None:
            raise AndesAppError(f"{key!r} is required for add_timeseries")
    return _serialize_dataclass(
        wrapper.add_timeseries(
            profile_path=str(args["profile_path"]),
            sheet=str(args["sheet"]),
            fields=str(args["fields"]),
            model=str(args["model"]),
            dev=args["dev"],
            dests=str(args["dests"]),
            tkey=str(args.get("tkey", "t")),
            mode=int(args.get("mode", 1)),
        )
    )


def _handle_list_timeseries(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire ``Wrapper.list_timeseries`` for Unit 15.

    Returns a list of serialized ``TopologyEntry`` dicts (one per
    TimeSeries device); empty list when none have been added.
    """
    return _serialize_dataclass(wrapper.list_timeseries())


def _handle_delete_timeseries(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire ``Wrapper.delete_timeseries`` for Unit 15. Returns ``None``."""
    idx = args.get("idx")
    if idx is None:
        raise AndesAppError("'idx' is required for delete_timeseries")
    wrapper.delete_timeseries(idx)
    return None


def _handle_import_bundle(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire :meth:`Wrapper.import_bundle` for Unit 10.

    Args:
        ``zip_bytes``: required ``bytes`` payload of the .zip bundle.
        ``force_resolve``: optional bool, default False. When False
            and the bundle has conflicts, returns ``status="plan"``
            with the conflict list so the route layer can short-circuit
            with a 409. When True, the substrate proceeds with the
            extraction + replay using the resolution choices below.
        ``use_bundle_case``: optional bool, default True. Controls
            sha-mismatch resolution (True overwrites workspace; False
            preserves workspace + writes sibling).
        ``accept_version_mismatch``: optional bool, default True.
            Carried through for symmetry with the BundleResolveChoices
            dataclass; the substrate currently always proceeds on
            version-mismatch (warning surfaces in the plan).

    Returns the result dict from :meth:`Wrapper.import_bundle`.
    """
    zip_bytes = args.get("zip_bytes")
    if not isinstance(zip_bytes, (bytes, bytearray)):
        raise AndesAppError(
            "'zip_bytes' is required for import_bundle (bytes)"
        )
    force_resolve = bool(args.get("force_resolve", False))
    use_bundle_case = bool(args.get("use_bundle_case", True))
    accept_version_mismatch = bool(args.get("accept_version_mismatch", True))
    return wrapper.import_bundle(
        bytes(zip_bytes),
        force_resolve=force_resolve,
        use_bundle_case=use_bundle_case,
        accept_version_mismatch=accept_version_mismatch,
    )


def _handle_export_bundle(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Assemble a reproducibility-bundle ``.zip`` (Unit 3 of the v2.0 plan).

    The args carry the substrate-side knowledge that lives on the frontend
    today (per Unit 1a's finding that disturbance / sim-params / results
    state lives in the runs slice on the web side, not the substrate):

    - ``disturbances``: list of disturbance-spec dicts as the frontend
      committed them. Empty list when no disturbances were registered.
    - ``sim_params``: optional dict (``tf``, ``h``, ``vars``,
      ``decimation``, ``max_rate_hz``). ``None`` skips the file.
    - ``results_csv``: optional long-form CSV body (UTF-8 string).
      ``None`` skips the file.
    - ``run_id``: optional last run id, surfaced in the manifest.
    - ``layout``: optional layout of the diagram as the client shows it.
      Without it the layout saved beside the case file goes in the bundle,
      and a session with neither gets a bundle with no ``layout.json``.

    The substrate contributes:

    - The case file(s), read verbatim from the workspace when the
      wrapper's ``_edit_log`` is empty (no edits since load), or
      written via ``Wrapper.save_case('tensa', ...)`` when the case is
      dirty. ``case_canonical_export`` in the manifest reflects which
      path was taken.
    - The ANDES + ``tensa`` version strings.

    Returns the zip bytes (under a few MB for typical sessions —
    well within Pipe-send-tolerance).
    """
    from pathlib import Path

    # ANDES version is the only ANDES-side fact we need; lazy-import keeps
    # the worker startup cost paid by other handlers.
    import andes

    from tensa import __version__ as tensa_version
    from tensa.core.bundle import (
        BundleInputs,
        assemble_bundle,
        case_files_from_workspace,
        check_exportable_case_files,
        licence_notice,
    )
    from tensa.core.layout import (
        LayoutError,
        check_layout_size,
        parse_layout,
        read_layout_sidecar,
    )

    # _edit_log is the substrate-side signal of "case has been edited
    # since load". Length > 0 with a non-None case path means the user
    # added, changed or deleted elements on top of the loaded case — the
    # bundle must ship the canonical export, not the original file.
    edit_log = wrapper._edit_log  # noqa: SLF001 — internal access by design
    case_path = wrapper._case_path  # noqa: SLF001
    addfiles = wrapper._addfiles  # noqa: SLF001

    if case_path is None and not edit_log:
        raise NoCaseLoadedError(
            "no case loaded — load a case (or create a blank one) before exporting a bundle"
        )

    case_canonical_export = False
    case_files: tuple[tuple[str, bytes], ...]
    if case_path is None:
        # Blank session: write a canonical xlsx into a tempfile and read
        # it back. Keeps the bundle assembler ignorant of filesystem
        # plumbing.
        case_canonical_export = True
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "blank-system.xlsx"
            wrapper.save_case("tensa", str(target))
            case_files = ((target.name, target.read_bytes()),)
    elif edit_log:
        # Edited session: canonicalize via xlsx export. The original case
        # file is intentionally NOT included — the manifest's
        # ``case_canonical_export=True`` flag tells the consumer to expect
        # the xlsx.
        case_canonical_export = True
        with tempfile.TemporaryDirectory() as td:
            stem = case_path.stem
            target = Path(td) / f"{stem}.xlsx"
            wrapper.save_case("tensa", str(target))
            case_files = ((target.name, target.read_bytes()),)
    else:
        # Pristine session: ship the original case file (and any addfiles)
        # verbatim. ``case_canonical_export=False`` in the manifest.
        case_files = case_files_from_workspace(case_path, addfiles)

    # Import refuses names that are not portable file names (a device name,
    # ``:``, a leading dot). Say so now, naming the file, instead of handing
    # back a bundle that cannot be opened.
    check_exportable_case_files(case_files)

    raw_disturbances = args.get("disturbances") or []
    if not isinstance(raw_disturbances, list):
        raise AndesAppError(
            "'disturbances' must be a list of disturbance-spec dicts"
        )
    disturbances: tuple[dict[str, Any], ...] = tuple(
        d for d in raw_disturbances if isinstance(d, dict)
    )

    sim_params_raw = args.get("sim_params")
    sim_params: dict[str, Any] | None
    if sim_params_raw is None:
        sim_params = None
    elif isinstance(sim_params_raw, dict):
        sim_params = sim_params_raw
    else:
        raise AndesAppError("'sim_params' must be a dict or null")

    results_csv_raw = args.get("results_csv")
    results_csv: str | None
    if results_csv_raw is None:
        results_csv = None
    elif isinstance(results_csv_raw, str):
        results_csv = results_csv_raw
    else:
        raise AndesAppError("'results_csv' must be a string or null")

    run_id_raw = args.get("run_id")
    run_id: str | None
    if run_id_raw is None:
        run_id = None
    elif isinstance(run_id_raw, str):
        run_id = run_id_raw
    else:
        raise AndesAppError("'run_id' must be a string or null")

    layout_raw = args.get("layout")
    layout: dict[str, Any] | None = None
    if isinstance(layout_raw, dict):
        try:
            sent = parse_layout(layout_raw)
            check_layout_size(sent)
        except LayoutError as exc:
            raise AndesAppError(f"'layout' is not a valid layout: {exc}") from exc
        layout = sent.model_dump()
    elif layout_raw is not None:
        raise AndesAppError("'layout' must be a layout object or null")
    elif case_path is not None:
        stored = read_layout_sidecar(case_path)
        layout = stored.model_dump() if stored is not None else None

    inputs = BundleInputs(
        case_files=case_files,
        case_canonical_export=case_canonical_export,
        disturbances=disturbances,
        sim_params=sim_params,
        results_csv=results_csv,
        run_id=run_id,
        andes_version=str(getattr(andes, "__version__", "unknown")),
        tensa_version=str(tensa_version),
        layout=layout,
        notice=licence_notice(case_files, None if case_path is None else case_path.name),
    )
    return assemble_bundle(inputs)


def _handle_save_snapshot(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire ``Wrapper.save_snapshot`` for Unit 7.

    Args: ``{"name": str, "force": bool, "include_dill": bool, "layout":
    dict | None}``. Returns the metadata dict + file sizes so the route layer
    can echo them in the success response.
    """
    name = args.get("name")
    if not isinstance(name, str):
        raise AndesAppError("'name' must be a string")
    force = bool(args.get("force", False))
    include_dill = bool(args.get("include_dill", False))
    layout = args.get("layout")
    if layout is not None and not isinstance(layout, dict):
        raise AndesAppError("'layout' must be a layout object or null")
    return wrapper.save_snapshot(
        name, force=force, include_dill=include_dill, layout=layout
    )


def _handle_restore_snapshot(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire ``Wrapper.restore_snapshot`` for Unit 7.

    Args: ``{"name": str, "use_dill_optimization": bool}``. Returns the
    restore-result dict (``used_dill``, ``fallback_reason``,
    ``disturbances_replayed``, ``metadata``, ``layout``).
    """
    name = args.get("name")
    if not isinstance(name, str):
        raise AndesAppError("'name' must be a string")
    use_dill = bool(args.get("use_dill_optimization", False))
    return wrapper.restore_snapshot(name, use_dill_optimization=use_dill)


def _handle_list_snapshots(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire ``Wrapper.list_snapshots`` for Unit 7.

    Returns a list of snapshot-entry dicts; empty list when no
    snapshots have been saved against the current case.
    """
    return wrapper.list_snapshots()


def _handle_delete_snapshot(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Wire ``Wrapper.delete_snapshot`` for Unit 7."""
    name = args.get("name")
    if not isinstance(name, str):
        raise AndesAppError("'name' must be a string")
    wrapper.delete_snapshot(name)
    return None


def _handle_run_sweep(
    wrapper: Wrapper,
    args: dict[str, Any],
    abort_event: EventType,
    data_pipe: Connection | None = None,
    seq: int | None = None,
) -> Any:
    """Run a sensitivity sweep — Unit 18.

    Long-running, holds the per-session worker lock for the entire sweep.
    Per-iteration progress is emitted on the data_pipe as
    ``{"type": "sweep_progress", "seq": <run_seq>, "iteration": int,
    "value": float, "result": <iter_dict>}``.

    Args (validated by the route layer's Pydantic model before reaching
    here):
        - ``snapshot_name``: str
        - ``parameter_kind``: str (one of the SweepParamKind literals)
        - ``parameter_target``: int
        - ``values``: list[float]
        - ``tf``: float
        - ``h``: float | None
        - ``sweep_id``: str (route-assigned)
    """
    # Checked before the abort bridge starts: a refusal sets no ``abort_flag``,
    # so a bridge started first would keep polling until the session's next abort.
    h = validate_step_size(args.get("h"))

    abort_flag = threading.Event()
    if abort_event.is_set():
        abort_flag.set()

    def _bridge() -> None:
        # Same pattern as run_tds: a daemon thread mirrors the
        # multiprocessing event into a thread-local Event so the
        # wrapper's run_tds (which only knows threading.Event) can
        # cooperate.
        while not abort_flag.is_set():
            if abort_event.wait(timeout=0.1):
                abort_flag.set()
                return

    bridge_thread = threading.Thread(
        target=_bridge, name="sweep-abort-bridge", daemon=True
    )
    bridge_thread.start()

    snapshot_name = args.get("snapshot_name")
    if not isinstance(snapshot_name, str):
        raise AndesAppError("'snapshot_name' must be a string")
    parameter_kind = args.get("parameter_kind")
    if not isinstance(parameter_kind, str):
        raise AndesAppError("'parameter_kind' must be a string")
    parameter_target_raw = args.get("parameter_target")
    if not isinstance(parameter_target_raw, int) or parameter_target_raw < 0:
        raise AndesAppError("'parameter_target' must be a non-negative int")
    parameter_target = int(parameter_target_raw)
    values_raw = args.get("values")
    if not isinstance(values_raw, list) or not values_raw:
        raise AndesAppError("'values' must be a non-empty list of floats")
    try:
        values = [float(v) for v in values_raw]
    except (TypeError, ValueError) as exc:
        raise AndesAppError("'values' must contain float-coercible scalars") from exc
    tf_raw = args.get("tf")
    if not isinstance(tf_raw, (int, float)) or tf_raw <= 0:
        raise AndesAppError("'tf' must be a positive number")
    tf = float(tf_raw)
    sweep_id = args.get("sweep_id") or ""

    total = len(values)

    def _on_iteration(idx: int, value: float, iter_dict: dict[str, Any]) -> None:
        if data_pipe is None:
            return
        envelope = {
            "type": "sweep_progress",
            "seq": seq,
            "sweep_id": sweep_id,
            "iteration": idx,
            "total": total,
            "value": value,
            "result": iter_dict,
        }
        try:
            data_pipe.send(envelope)
        except (BrokenPipeError, OSError):
            abort_flag.set()

    try:
        result = wrapper.run_sweep(
            snapshot_name=snapshot_name,
            parameter_kind=parameter_kind,
            parameter_target=parameter_target,
            values=values,
            tf=tf,
            h=h,
            on_iteration=_on_iteration,
            abort_flag=abort_flag,
        )
    finally:
        abort_flag.set()

    abort_event.clear()

    # Augment the result with the sweep_id so the parent's eventual
    # ``done`` envelope carries it for the WS layer.
    result["sweep_id"] = sweep_id
    result["parameter_kind"] = parameter_kind
    result["parameter_target"] = parameter_target
    result["snapshot_name"] = snapshot_name
    return result


def _handle_sweep_plan(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Read and check a sweep's snapshot, for a sweep the server runs in parallel.

    Takes the first three arguments of ``run_sweep`` and returns what the
    sub-workers need (see ``Wrapper.sweep_plan``). Any problem raises, and the
    server then runs the sweep on this worker instead.
    """
    snapshot_name = args.get("snapshot_name")
    if not isinstance(snapshot_name, str):
        raise AndesAppError("'snapshot_name' must be a string")
    parameter_kind = args.get("parameter_kind")
    if not isinstance(parameter_kind, str):
        raise AndesAppError("'parameter_kind' must be a string")
    parameter_target = args.get("parameter_target")
    if not isinstance(parameter_target, int) or parameter_target < 0:
        raise AndesAppError("'parameter_target' must be a non-negative int")
    return wrapper.sweep_plan(
        snapshot_name=snapshot_name,
        parameter_kind=parameter_kind,
        parameter_target=parameter_target,
    )


def _handle_adopt_sweep_source(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Point a sub-worker of a parallel sweep at the session's case."""
    source = args.get("source")
    if not isinstance(source, dict):
        raise AndesAppError("'source' must be a dict")
    wrapper.adopt_sweep_source(source)
    return None


def _handle_run_sweep_iteration(
    wrapper: Wrapper,
    args: dict[str, Any],
    abort_event: EventType,
) -> Any:
    """Run ONE iteration of a parallel sweep on a sub-worker.

    Args (built by the server from the session's ``sweep_plan``):
        - ``index``: int, the iteration's position in the sweep
        - ``value``: float, the swept parameter's value
        - ``specs``: list of disturbance spec dicts (the snapshot's log)
        - ``parameter_kind``: str, ``parameter_target``: int
        - ``tf``: float, ``h``: float | None

    Returns the iteration's result dict (what ``run_sweep`` records), or
    ``{"skipped": True}`` when the abort event was already set, so nothing ran.

    A sub-worker's ``abort_event`` is not a ``multiprocessing.Event`` but a
    ``PipeAbortEvent`` (see ``core/sweep_pool.py``): the server sends on its pipe
    to stop the sweep. Only ``is_set`` and ``wait`` exist on it, and unlike
    ``_handle_run_sweep`` this never clears it, because once the sweep is aborted
    the server stops handing this worker iterations.
    """
    # Checked before the abort bridge starts: a refusal sets no ``abort_flag``,
    # so a bridge started first would keep polling until the session's next abort.
    h = validate_step_size(args.get("h"))

    index = args.get("index")
    if not isinstance(index, int) or index < 0:
        raise AndesAppError("'index' must be a non-negative int")
    parameter_kind = args.get("parameter_kind")
    if not isinstance(parameter_kind, str):
        raise AndesAppError("'parameter_kind' must be a string")
    parameter_target = args.get("parameter_target")
    if not isinstance(parameter_target, int) or parameter_target < 0:
        raise AndesAppError("'parameter_target' must be a non-negative int")
    try:
        value = float(args["value"])
    except (KeyError, TypeError, ValueError) as exc:
        raise AndesAppError("'value' must be a float-coercible scalar") from exc
    tf_raw = args.get("tf")
    if not isinstance(tf_raw, (int, float)) or tf_raw <= 0:
        raise AndesAppError("'tf' must be a positive number")
    specs_raw = args.get("specs")
    if not isinstance(specs_raw, list):
        raise AndesAppError("'specs' must be a list of disturbance specs")
    try:
        specs = [_disturbance_from_dict(raw) for raw in specs_raw]
    except (AttributeError, TypeError, ValueError) as exc:  # a pydantic error is a ValueError
        raise AndesAppError(f"'specs' holds a disturbance that cannot be read: {exc}") from exc

    if abort_event.is_set():
        return {"skipped": True}

    abort_flag = threading.Event()

    def _bridge() -> None:
        # Same pattern as run_tds: a daemon thread mirrors the abort event into a
        # thread-local Event, so the abort check in each TDS step is cheap.
        while not abort_flag.is_set():
            if abort_event.wait(timeout=0.1):
                abort_flag.set()
                return

    bridge_thread = threading.Thread(
        target=_bridge, name="sweep-abort-bridge", daemon=True
    )
    bridge_thread.start()
    try:
        return wrapper.run_sweep_iteration(
            index=index,
            value=value,
            specs=specs,
            parameter_kind=parameter_kind,
            parameter_target=parameter_target,
            tf=float(tf_raw),
            h=h,
            abort_flag=abort_flag,
        )
    finally:
        abort_flag.set()


@dataclasses.dataclass(frozen=True)
class _AndesStreamPrep:
    """What a streaming ANDES run is made of, worked out before anything is sent.

    ``plan`` is what the engine-neutral driver streams from; the handler keeps
    the rest (the controllers, the clock, the request's checked values) for the
    run itself and for the payload afterwards. ``names`` is the request's
    naming mode, ``"engine"`` or ``"neutral"`` (spec section 6.5).
    """

    plan: TdsStreamPlan
    controllers: ControllerBank | None
    clock: StepClock
    h: float | None
    integrator_raw: Any
    tds_config_overrides: dict[str, float] | None
    dae_names: list[str]
    names: str
    decimation: str
    max_rate_hz: float | None
    fixed_step: bool
    # The row of the step the run ended on, which no call of the hook saw.
    final_row: Callable[[], tuple[float, Any] | None]


def _check_names_arg(args: dict[str, Any]) -> str:
    """The request's ``names`` mode, ``"engine"`` (the default) or ``"neutral"``.

    The route layers hold the field to the two values; the worker does not rely
    on that, whoever sent the frame.
    """
    names_raw = args.get("names")
    if names_raw is None:
        return "engine"
    if names_raw not in ("engine", "neutral"):
        raise TdsRequestError(
            f"unknown names mode {short_repr(names_raw)}; expected 'engine' or 'neutral'"
        )
    return str(names_raw)


def _andes_tds_stream_prep(wrapper: Wrapper, args: dict[str, Any]) -> _AndesStreamPrep:
    """The ANDES engine's column plan for one streaming run: the groups' and
    ``dae_vars``' columns of the loaded System, and a ``collect`` that reads the
    step's values off the System under ``stored_step``.

    Everything the run would refuse for reasons known from the request and the
    System's state is checked here, before any stream metadata goes out and
    before the abort bridge starts: the step size, the integrator and overrides
    (``Wrapper.check_tds_request``), the ``dae_vars`` names against the case,
    the controllers against their devices, the ``vars`` selector, and, with
    ``names: "neutral"``, that every column has a neutral name. A refusal
    raises before the driver sends anything.
    """
    h = validate_step_size(args.get("h"))

    # Unit 16: integrator selection + adaptive-tolerance overrides.
    # ``integrator`` defaults to ``"trapezoidal"`` so a caller that names
    # none (the REST route and the WS ``start_tds`` frame both pass it on
    # when given) sees no behaviour change. The value is held to the literal
    # the REST body takes, here as in the wrapper, whoever sent it.
    integrator_raw = validate_integrator(args.get("integrator", "trapezoidal"))

    overrides_raw = args.get("tds_config_overrides")
    tds_config_overrides: dict[str, float] | None = None
    if overrides_raw is not None:
        if not isinstance(overrides_raw, dict):
            raise AndesAppError(
                "'tds_config_overrides' must be a dict of "
                "{string → float}; keys are canonical aliases "
                "(rtol/atol/max_step/min_step) or real ss.TDS.config field names"
            )
        coerced: dict[str, float] = {}
        for key, value in overrides_raw.items():
            if not isinstance(key, str):
                raise AndesAppError(
                    f"'tds_config_overrides' keys must be strings, got {type(key).__name__}"
                )
            try:
                coerced[key] = float(value)
            except (TypeError, ValueError, OverflowError) as exc:
                raise AndesAppError(
                    f"'tds_config_overrides[{short_repr(key)}]' must be a float-coercible value"
                ) from exc
        tds_config_overrides = coerced

    # QNDF on a System that has already stepped, an unknown override key, or an
    # override value that breaks its rule: the same refusals ``Wrapper.run_tds``
    # raises, asked for up front.
    wrapper.check_tds_request(integrator_raw, tds_config_overrides)

    # The ANDES variables the run records beyond the streamed groups: each must be
    # a variable of the loaded case, checked against the models' own definitions
    # (no setup needed), so a bad name is refused before anything is written.
    dae_vars_raw = args.get("dae_vars")
    if dae_vars_raw is None:
        dae_vars_raw = []
    if not isinstance(dae_vars_raw, list) or not all(isinstance(v, str) for v in dae_vars_raw):
        raise TdsRequestError("'dae_vars' must be a list of ANDES variable names")
    dae_names = [v.name for v in resolve_dae_vars(wrapper._require_loaded(), dae_vars_raw)]  # noqa: SLF001

    # The run's controllers (``tensa.core.tds_controllers``): each is checked and
    # bound to its device here, so one that names a device the case does not have
    # is refused like a bad variable name, before a stream starts.
    controllers = wrapper.tds_controllers(parse_controllers(args.get("controllers")))

    # Decimation config (validated at the WS layer; defaults match the
    # current behavior of "every step is its own one-row batch").
    decimation_raw = args.get("decimation") or "none"
    if decimation_raw not in ("none", "mean"):
        raise AndesAppError(
            f"unknown decimation mode: {decimation_raw!r}; expected 'none' or 'mean'"
        )
    max_rate_hz_raw = args.get("max_rate_hz")
    max_rate_hz = float(max_rate_hz_raw) if max_rate_hz_raw is not None else None

    # ``vars`` selects which variable groups appear in each Arrow batch.
    # The WS layer validates the literal set and rejects empty lists; the
    # worker still defends against missing/empty input (other code paths
    # may invoke streaming without the WS layer in tests).
    vars_raw = args.get("vars")
    if vars_raw is None:
        var_groups: list[VarGroup] = list(DEFAULT_VARS)
    elif isinstance(vars_raw, list) and all(
        isinstance(v, str) for v in vars_raw
    ):
        unknown = [v for v in vars_raw if v not in VAR_GROUPS]
        if unknown:
            raise AndesAppError(
                f"unknown var group(s): {unknown!r}; expected one of "
                f"{list(VAR_GROUPS)!r}"
            )
        if not vars_raw and not dae_names:
            raise AndesAppError(
                "'vars' must be a non-empty list when provided"
            )
        # Dedupe while preserving canonical ordering (``var_column_names``
        # also iterates VAR_GROUPS canonically, but normalize here so the
        # metadata's ``vars`` list is stable too).
        seen: set[str] = set()
        var_groups = []
        for g in VAR_GROUPS:
            if g in vars_raw and g not in seen:
                var_groups.append(g)
                seen.add(g)
    else:
        raise AndesAppError(
            "'vars' must be a list of variable-group names"
        )

    # Resolve the System ONCE (after load); we need its Bus model to list
    # the columns. If the wrapper has no System loaded the run will fail
    # later — surface the same error path as before.
    ss = wrapper._require_loaded()  # noqa: SLF001 — internal access by design
    # Ensure setup so Bus.v exists; the wrapper would do this anyway when
    # run_tds runs PF first.
    wrapper._ensure_setup()  # noqa: SLF001
    if not bool(getattr(ss.PFlow, "converged", False)):
        ss.PFlow.run()

    # Whether the run steps at a fixed size, so the algorithm label can be
    # honest: boxcar mean over adaptive-step samples is best-effort. Read
    # from the request, not from ``ss.TDS.config.fixt``, which ``run_tds``
    # has not set yet and which still holds an earlier run's value.
    fixed_step = tds_fixed_step(integrator_raw, tds_config_overrides)

    # Snapshot the topology ONCE per run so each callpert tick only reads
    # values: the collector resolves where each one lives now, and the
    # column names list the same devices, so column order and value order
    # line up.
    bus_idx_values = bus_idx_values_from_system(ss)
    syngen_idx_values = syngen_idx_values_from_system(ss)
    line_idx_values = line_idx_values_from_system(ss)
    pq_idx_values = pq_idx_values_from_system(ss)
    var_columns = var_column_names(var_groups, ss, dae_names)
    collector = StreamCollector(ss, var_groups, dae_names)

    # The request's naming mode (spec section 6.5): ``engine`` is the columns
    # as ANDES names them, byte for byte what the stream always sent;
    # ``neutral`` renames every column ``<quantity>|<key>`` and adds the two
    # relative quantities as extra columns after the renamed ones.
    names = _check_names_arg(args)
    rel: _AndesRelFrames | None = None
    if names == "neutral":
        var_columns, rel = _neutral_stream_columns(
            wrapper, ss, var_groups, var_columns, dae_names
        )
    # ``"names"`` is reported only when the request carried the field: a
    # request without it keeps the metadata's keys exactly as they were.
    names_extra: dict[str, str] = {"names": names} if args.get("names") is not None else {}

    # The hook is called before the step it names is solved, so a row is the
    # step before, under that step's time (``tensa.core.tds_steps``).
    clock = StepClock()

    def collect(t: float, values: Any) -> Any:  # noqa: ARG001 - ANDES reads the System
        solved = clock.hook(t, ss)
        if solved is None:
            return None  # no new solved step; the driver skips the row
        # As ANDES solved the step, not as an event at its time left it, and
        # under the time of that step.
        with stored_step(ss, solved):
            row = collector.collect()
            if rel is not None:
                row = rel.append(row)
            return solved, row

    def final_row() -> tuple[float, Any] | None:
        last = clock.end(ss)
        if last is None:
            return None
        with stored_step(ss, last):
            row = collector.collect()
            if rel is not None:
                row = rel.append(row)
            return last, row

    plan = TdsStreamPlan(
        var_columns=var_columns,
        # In the order the stream's metadata has always had.
        metadata_extra={
            "vars": list(var_groups),
            "dae_vars": dae_names,
            "var_columns": var_columns,
            "bus_idx_values": [str(idx) for idx in bus_idx_values],
            "syngen_idx_values": [str(idx) for idx in syngen_idx_values],
            "line_idx_values": [str(idx) for idx in line_idx_values],
            "pq_idx_values": [str(idx) for idx in pq_idx_values],
            # Last, and only when the request named a mode: the keys above are
            # the stream's byte-identity schema, which a request without
            # ``names`` keeps exactly.
            **names_extra,
        },
        collect=collect,
    )
    return _AndesStreamPrep(
        plan=plan,
        controllers=controllers,
        clock=clock,
        h=h,
        integrator_raw=integrator_raw,
        tds_config_overrides=tds_config_overrides,
        dae_names=dae_names,
        names=names,
        decimation=decimation_raw,
        max_rate_hz=max_rate_hz,
        fixed_step=fixed_step,
        final_row=final_row,
    )


def _neutral_stream_columns(
    wrapper: Wrapper,
    ss: Any,
    var_groups: list[VarGroup],
    var_columns: list[str],
    dae_names: list[str],
) -> tuple[list[str], _AndesRelFrames]:
    """The neutral names of a stream's columns, and the relative frames to add.

    Every column is renamed with ``tensa.engines.series_names``: a group
    column by ``neutral_name_andes``, a ``dae_vars`` column by
    ``state_name_andes`` (``state|<key>#<variable>``). A column that has no
    neutral name (an element the book does not key) raises
    :class:`TdsRequestError` naming the columns, before the run starts: never
    a stream with a column silently renamed or dropped.

    The relative quantities follow the renamed columns: ``angle_rel|<bus
    key>`` for every bus when the ``bus_v`` group is streamed, against the
    reference bus (the bus of the first ``Slack`` device), and
    ``rotor_angle_rel|<unit key>`` for every machine when the ``gen_state``
    group is streamed, weighted by ``H * Sn`` (ANDES's ``M`` is ``2H`` on the
    machine base ``Sn``, so ``M / 2 * Sn`` is the specification's inertia on a
    common base).
    """
    book = wrapper.keys()
    renamed: list[str] = []
    unnamed: list[str] = []
    for column in var_columns[: len(var_columns) - len(dae_names)]:
        neutral = neutral_name_andes(column, book)
        if neutral is None:
            unnamed.append(column)
        else:
            renamed.append(neutral)
    for name in dae_names:
        neutral = state_name_andes(name, book)
        if neutral is None:
            unnamed.append(name)
        else:
            renamed.append(neutral)
    if unnamed:
        raise TdsRequestError(
            f"no neutral name for column(s) {short_repr(unnamed, 80)}: the book "
            "does not key the element; run with names 'engine' to stream them "
            "as ANDES names them"
        )

    bus_angles: tuple[list[str], int] | None = None
    if "bus_v" in var_groups:
        bus_idx_values = bus_idx_values_from_system(ss)
        bus_keys: list[str] = []
        for idx in bus_idx_values:
            key = book.key_of("Bus", idx)
            if key is None:  # the columns above were renamed, so this cannot happen
                raise TdsRequestError(f"the book does not key Bus {short_repr(idx)}")
            bus_keys.append(key)
        slack = getattr(ss, "Slack", None)
        # The bus of the first Slack device, not its idx: ANDES's PSS/E and
        # MATPOWER readers number generators by a running count (IEEE 39's
        # Slack is device 10 on bus 39).
        slack_idx = list(getattr(getattr(slack, "bus", None), "v", []))
        if not slack_idx:
            raise TdsRequestError(
                "names 'neutral' streams angle_rel against the reference bus, "
                "and the case has no Slack device to take it from"
            )
        try:
            reference = bus_idx_values.index(slack_idx[0])
        except ValueError as exc:
            raise TdsRequestError(
                f"the reference bus {short_repr(slack_idx[0])} of the first Slack "
                "device is not a bus of the case"
            ) from exc
        bus_angles = (bus_keys, reference)
        renamed += [build_name("angle_rel", key) for key in bus_keys]

    rotor: tuple[list[str], Any] | None = None
    if "gen_state" in var_groups:
        syngen_idx_values = syngen_idx_values_from_system(ss)
        unit_keys: list[str] = []
        weights: list[float] = []
        for idx in syngen_idx_values:
            model = ss.SynGen.idx2model(idx)
            entry = next(
                (
                    e
                    for e in book.entries()
                    if e.bucket == "dynamic" and e.model == model.class_name and str(e.idx) == str(idx)
                ),
                None,
            )
            if entry is None:  # the columns above were renamed, so this cannot happen
                raise TdsRequestError(
                    f"the book does not key {model.class_name} {short_repr(idx)}"
                )
            unit_keys.append(entry.key.partition("/")[0])
            # ANDES's M is 2H on the machine base Sn; the weight is H * Sn.
            # ANDES's M is 2H on the machine base Sn as the case gives it
            # (``vin``); ``setup()`` puts ``v`` on the system base, so the
            # weight H * Sn is read from ``vin``.
            uid = model.idx2uid(idx)
            weights.append(float(model.M.vin[uid]) / 2.0 * float(model.Sn.v[uid]))
        import numpy as np

        rotor = (unit_keys, np.asarray(weights, dtype=np.float64))
        renamed += [build_name("rotor_angle_rel", key) for key in unit_keys]

    return renamed, _AndesRelFrames(ss, bus_angles, rotor)


class _AndesRelFrames:
    """Computes the relative quantities of one neutral-named stream's rows.

    Reads the bus angles (``Bus.a.v``) and the machine rotor angles and
    in-service flags (``delta`` and ``u`` of each SynGen member's model) off
    the System at each step, under the same ``stored_step`` as the rest of the
    row, so the relative values cross the pipe in the same row as the angles
    they come from. One row is a ``(1, n)`` array for the ``frames``
    functions.
    """

    def __init__(
        self,
        ss: Any,
        bus_angles: tuple[list[str], int] | None,
        rotor: tuple[list[str], Any] | None,
    ) -> None:
        self._bus = getattr(ss, "Bus", None) if bus_angles is not None else None
        self._reference = bus_angles[1] if bus_angles is not None else 0
        self._n_buses = len(bus_angles[0]) if bus_angles is not None else 0
        self._rotor_parts: list[tuple[Any, Any]] = []
        self._weights: Any = None
        if rotor is not None:
            unit_keys, weights = rotor
            self._weights = weights
            syngen = ss.SynGen
            for idx in syngen.get_all_idxes():
                model = syngen.idx2model(idx)
                self._rotor_parts.append((model, model.idx2uid(idx)))
            self._n_machines = len(unit_keys)
        else:
            self._n_machines = 0

    def append(self, row: Any) -> Any:
        """``row`` with the relative quantities of this step appended."""
        import numpy as np

        extra: list[float] = []
        if self._bus is not None:
            angles = np.asarray(self._bus.a.v, dtype=np.float64).reshape(1, self._n_buses)
            extra.extend(float(v) for v in frames.angle_rel(angles, self._reference)[0])
        if self._rotor_parts:
            import numpy as np

            angles = np.asarray(
                [np.asarray(m.delta.v, dtype=np.float64)[uid] for m, uid in self._rotor_parts],
                dtype=np.float64,
            ).reshape(1, self._n_machines)
            in_service = np.asarray(
                [bool(np.asarray(m.u.v)[uid]) for m, uid in self._rotor_parts],
                dtype=np.bool_,
            ).reshape(1, self._n_machines)
            rel = frames.rotor_angle_rel(angles, self._weights, in_service)[0]
            extra.extend(float(v) for v in rel)
        if not extra:
            return row
        return np.concatenate([row, np.asarray(extra, dtype=np.float64)])


def _handle_run_tds(
    wrapper: Wrapper,
    args: dict[str, Any],
    abort_event: EventType,
    data_pipe: Connection | None = None,
    seq: int | None = None,
) -> Any:
    """Run TDS in batch or streaming mode.

    Streaming mode is selected by ``args["stream"] == True``. When streaming,
    each per-step state snapshot is encoded as an Arrow IPC batch and sent on
    the data Pipe as ``{"type": "stream_frame", "seq": <run_seq>, "payload":
    <bytes>}``. The first frame of a run is preceded by a JSON-text-shaped
    ``{"type": "stream_start", ...}`` message carrying the column names, which
    the frames leave out (see ``tensa.core.stream`` for the frame layout).
    The final ``{"type": "result", ...}`` message lands as usual at end of run.
    """
    # Everything the run would refuse for reasons known from the request and the
    # System's state is checked here, before any stream metadata goes out and
    # before the abort bridge starts: a refused run must not start a stream the
    # client then sees fail, nor leave a bridge thread polling (a refusal sets
    # no ``abort_flag``). The route layers validate ``h`` and the integrator
    # too; the worker does not rely on that.
    wrapper.set_load_model(args.get("load_model"))
    stream = bool(args.get("stream"))
    prep: _AndesStreamPrep | None = None
    if stream:
        if data_pipe is None or seq is None:
            raise AndesAppError(
                "streaming mode requires data_pipe + seq context (worker bug)"
            )
        prep = _andes_tds_stream_prep(wrapper, args)
        h = prep.h
        integrator_raw = prep.integrator_raw
        tds_config_overrides = prep.tds_config_overrides
        dae_names = prep.dae_names
        controllers = prep.controllers
        trace_names: list[str] | None = None
    else:
        h = validate_step_size(args.get("h"))

        # Unit 16: integrator selection + adaptive-tolerance overrides.
        integrator_raw = validate_integrator(args.get("integrator", "trapezoidal"))

        overrides_raw = args.get("tds_config_overrides")
        tds_config_overrides = None
        if overrides_raw is not None:
            if not isinstance(overrides_raw, dict):
                raise AndesAppError(
                    "'tds_config_overrides' must be a dict of "
                    "{string → float}; keys are canonical aliases "
                    "(rtol/atol/max_step/min_step) or real ss.TDS.config field names"
                )
            coerced: dict[str, float] = {}
            for key, value in overrides_raw.items():
                if not isinstance(key, str):
                    raise AndesAppError(
                        f"'tds_config_overrides' keys must be strings, got {type(key).__name__}"
                    )
                try:
                    coerced[key] = float(value)
                except (TypeError, ValueError, OverflowError) as exc:
                    raise AndesAppError(
                        f"'tds_config_overrides[{short_repr(key)}]' must be a float-coercible value"
                    ) from exc
            tds_config_overrides = coerced

        # QNDF on a System that has already stepped, an unknown override key, or an
        # override value that breaks its rule: the same refusals ``Wrapper.run_tds``
        # raises, asked for up front.
        wrapper.check_tds_request(integrator_raw, tds_config_overrides)

        # The ANDES variables the run records beyond the streamed groups.
        dae_vars_raw = args.get("dae_vars")
        if dae_vars_raw is None:
            dae_vars_raw = []
        if not isinstance(dae_vars_raw, list) or not all(isinstance(v, str) for v in dae_vars_raw):
            raise TdsRequestError("'dae_vars' must be a list of ANDES variable names")
        dae_names = [v.name for v in resolve_dae_vars(wrapper._require_loaded(), dae_vars_raw)]  # noqa: SLF001

        # The run's controllers (``tensa.core.tds_controllers``).
        controllers = wrapper.tds_controllers(parse_controllers(args.get("controllers")))

        # The names the recorded traces carry: with ``names: "neutral"`` each
        # variable is renamed ``state|<key>#<variable>``, and a name that
        # cannot be renamed fails the request before the run, as the stream's
        # rule 3 does. No relative quantities are added to the batch traces.
        names = _check_names_arg(args)
        if names == "neutral":
            book = wrapper.keys()
            renamed_traces: list[str] = []
            unnamed = []
            for name in dae_names:
                neutral = state_name_andes(name, book)
                if neutral is None:
                    unnamed.append(name)
                else:
                    renamed_traces.append(neutral)
            if unnamed:
                raise TdsRequestError(
                    f"no neutral name for variable(s) {short_repr(unnamed, 80)}: "
                    "the book does not key the device; run with names 'engine' "
                    "to record them as ANDES names them"
                )
            trace_names = renamed_traces
        else:
            trace_names = None

    abort_flag = threading.Event()
    if abort_event.is_set():
        abort_flag.set()

    # A batch run has no frames to carry the values it was asked to record, so it
    # keeps them and returns them with its summary.
    recorder: TraceRecorder | None = None
    record_step: Callable[[float], None] | None = None
    if not stream and dae_names:
        loaded = wrapper._require_loaded()  # noqa: SLF001
        recorder = TraceRecorder(
            StreamCollector(loaded, [], dae_names),
            trace_names if trace_names is not None else dae_names,
        )
        kept = recorder

        def _keep(t: float) -> None:
            with stored_step(loaded, t):
                kept.record(t)

        record_step = _keep

    # The hook is called before the step it names is solved, so a row is the
    # step before, under that step's time (``tensa.core.tds_steps``).
    clock = StepClock() if prep is None else prep.clock
    on_step: Callable[[float, Any], None] | None = None
    if record_step is not None:

        def _on_step(t: float, system: Any) -> None:
            solved = clock.hook(t, system)
            if solved is not None:
                record_step(solved)

        on_step = _on_step

    # Started last, once nothing ahead of the run can refuse: only the run's
    # ``finally`` below sets ``abort_flag``, so a bridge started any earlier
    # would keep polling after a refusal.
    def _bridge() -> None:
        while not abort_flag.is_set():
            if abort_event.wait(timeout=0.1):
                abort_flag.set()
                return

    bridge_thread = threading.Thread(target=_bridge, name="abort-bridge", daemon=True)
    bridge_thread.start()

    try:
        if prep is not None:
            # The streaming branch hands the run to the engine-neutral driver
            # (``tensa.core.stream.run_tds_stream``), which sends stream_start,
            # encodes the frames, applies the decimation and checks the abort
            # event. The wrapper's abort channel stays ``abort_flag`` (the
            # bridge above mirrors the event into it), so the driver's callback
            # only collects rows and never returns a stop to the wrapper.
            def _run(on_step_bool: Callable[[float, Any], bool]) -> Any:
                def _collect(t: float, system: Any) -> None:  # noqa: ARG001
                    on_step_bool(t, None)

                return wrapper.run_tds(
                    tf=args["tf"],
                    h=prep.h,
                    on_step=_collect,
                    abort_flag=abort_flag,
                    integrator=prep.integrator_raw,
                    tds_config_overrides=prep.tds_config_overrides,
                    controllers=prep.controllers,
                )

            try:
                result = run_tds_stream(
                    plan=prep.plan,
                    run=_run,
                    abort_event=abort_event,
                    data_pipe=data_pipe,
                    seq=seq,
                    decimation=prep.decimation,  # type: ignore[arg-type]
                    max_rate_hz=prep.max_rate_hz,
                    fixed_step=prep.fixed_step,
                    final_row=prep.final_row,
                )
            except ValueError as exc:
                raise AndesAppError(str(exc)) from exc
        else:
            result = wrapper.run_tds(
                tf=args["tf"],
                h=h,
                on_step=on_step,
                abort_flag=abort_flag,
                integrator=integrator_raw,
                tds_config_overrides=tds_config_overrides,
                controllers=controllers,
            )
    finally:
        abort_flag.set()

    # The step the run ended on, which no call of the hook saw: at ``tf`` when
    # the run got there. A streamed run emits it through the driver's
    # ``final_step``; a batch run records it here.
    if record_step is not None:
        last = clock.end(wrapper._require_loaded())  # noqa: SLF001
        if last is not None:
            record_step(last)

    abort_event.clear()
    payload = _serialize_dataclass(result)
    if recorder is not None:
        payload["traces"] = recorder.result()
    if controllers is not None:
        # What each controller did goes into the session's messages, and into the
        # result: with its samples for a batch run, which has no stream to plot
        # them from, and without for a streamed one, whose ``done`` frame is small.
        log_controller_notices(controllers)
        payload["controllers"] = controllers.results(traces=not stream)
    return payload


def _handle_init_tds(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """Initialise TDS without stepping and report the diagnostics. A run, not a
    read: with no case loaded it raises the same no-case error as ``run_tds``."""
    # Passed on as sent: the wrapper refuses a value that is not a bool.
    return _serialize_dataclass(wrapper.init_tds(test_init=args.get("test_init", True)))


def _handle_list_tds_controllers(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """The kinds of controller a run takes and the devices of the loaded case
    they can command (see ``tensa.core.tds_controllers``). A listing is a read:
    with no case loaded there are no devices."""
    return wrapper.tds_controller_catalogue()


def _handle_list_dae_variables(wrapper: Wrapper, args: dict[str, Any]) -> Any:
    """The ANDES variables of the loaded case (see ``tensa.core.dae_vars``), one
    page of those matching ``q`` / ``kind`` / ``model``, with the total that match."""
    try:
        catalogue = dae_variables(wrapper._require_loaded())  # noqa: SLF001
    except NoCaseLoadedError:
        # A listing is a read: with no case loaded the truthful answer is none.
        catalogue = []
    matches = search_dae_variables(
        catalogue,
        query=args.get("q"),
        kind=args.get("kind"),
        model=args.get("model"),
    )
    offset = int(args.get("offset") or 0)
    limit = int(args.get("limit") or 100)
    return {
        "total": len(matches),
        "items": [as_dict(v) for v in matches[offset : offset + limit]],
    }


HANDLERS: dict[str, Callable[..., Any]] = {
    "load_case": _handle_load_case,
    "reload_case": _handle_reload_case,
    "topology": _handle_topology,
    "list_keys": _handle_list_keys,
    "operating_point": _handle_operating_point,
    "fidelity": _handle_fidelity,
    "case_document": _handle_case_document,
    "export_exchange": _handle_export_exchange,
    "add_disturbance": _handle_add_disturbance,
    "in_service_at": _handle_in_service_at,
    "setpoint_target": _handle_setpoint_target,
    "list_disturbances": _handle_list_disturbances,
    "replay_disturbances": _handle_replay_disturbances,
    "clear_disturbances": _handle_clear_disturbances,
    "silence_events": _handle_silence_events,
    "add_element": _handle_add_element,
    "edit_element": _handle_edit_element,
    "create_blank": _handle_create_blank,
    "save_case": _handle_save_case,
    "fill_values": _handle_fill_values,
    "undo_last_edit": _handle_undo_last_edit,
    "redo_edit": _handle_redo_edit,
    "delete_element": _handle_delete_element,
    "run_pflow": _handle_run_pflow,
    "init_tds": _handle_init_tds,
    "alterable_params": _handle_alterable_params,
    "supported_models": _handle_supported_models,
    "model_doc": _handle_model_doc,
    "list_dae_variables": _handle_list_dae_variables,
    "list_tds_controllers": _handle_list_tds_controllers,
    # Unit 21 — clone-on-write file edits (init / edit / undo / redo / save-as / reset).
    "init_clone": _handle_init_clone,
    "apply_clone_edit": _handle_apply_clone_edit,
    "undo_clone_edit": _handle_undo_clone_edit,
    "redo_clone_edit": _handle_redo_clone_edit,
    "save_clone_as": _handle_save_clone_as,
    "reset_clone": _handle_reset_clone,
    "clone_diff": _handle_clone_diff,
    "export_bundle": _handle_export_bundle,
    # Unit 10 — bundle import + conflict resolution.
    "import_bundle": _handle_import_bundle,
    "generate_report": _handle_generate_report,
    "run_eig": _handle_run_eig,
    "run_eig_sweep": _handle_run_eig_sweep,
    "eig_participation": _handle_eig_participation,
    "eig_state_matrix": _handle_eig_state_matrix,
    # Unit 12 — CPF (continuation power flow): full PV-curve sweep + per-bus QV.
    "run_cpf": _handle_run_cpf,
    "run_cpf_qv": _handle_run_cpf_qv,
    # Unit 13 — SE (state estimation): two-step (generate measurements, run SE).
    "generate_measurements_from_pflow": _handle_generate_measurements_from_pflow,
    "run_se": _handle_run_se,
    # Unit 14 — PMU placement + post-run CSV export.
    "add_pmu": _handle_add_pmu,
    "list_pmus": _handle_list_pmus,
    "delete_pmu": _handle_delete_pmu,
    "export_pmu_csv": _handle_export_pmu_csv,
    # Unit 15 — TimeSeries profile import + assignment.
    "upload_profile": _handle_upload_profile,
    "add_timeseries": _handle_add_timeseries,
    "list_timeseries": _handle_list_timeseries,
    "delete_timeseries": _handle_delete_timeseries,
    # Unit 17 — connectivity / island detection (post-run only; no per-frame
    # streaming integration per the plan's auto-fix).
    "compute_connectivity": _handle_compute_connectivity,
    "bus_admittance_matrix": _handle_bus_admittance_matrix,
    # Unit 7 — snapshot save / restore / list / delete.
    "save_snapshot": _handle_save_snapshot,
    "restore_snapshot": _handle_restore_snapshot,
    "list_snapshots": _handle_list_snapshots,
    "delete_snapshot": _handle_delete_snapshot,
    # Parallel sweeps: the session's worker answers ``sweep_plan``; the sub-workers
    # the server spawns for the sweep answer ``adopt_sweep_source`` and (special-cased
    # below, it needs the abort event) ``run_sweep_iteration``.
    "sweep_plan": _handle_sweep_plan,
    "adopt_sweep_source": _handle_adopt_sweep_source,
    # A study that every engine answers in one shape (engines/routines.py).
    "run_routine": lambda state, args: run_routine("andes", state, args),
    # run_tds is special-cased — it needs the abort_event. Dispatched separately.
}


# ---- the ANDES runtime ------------------------------------------------------


def _dispatch_andes(
    state: Any,
    op: str,
    args: dict[str, Any],
    abort_event: Any,
    data: Any,
    seq: Any,
) -> Any:
    """Answer one op on a ``Wrapper``: the branch of ``_serve_commands`` as a function.

    ``run_tds``, ``run_sweep`` and ``run_sweep_iteration`` are special-cased (they
    need the abort event and the data pipe); every other op goes to ``HANDLERS``.
    """
    if op == "run_tds":
        return _handle_run_tds(state, args, abort_event, data, seq)
    if op == "run_sweep":
        # Sweep is also long-running + uses the data pipe for progress events +
        # needs the abort event for cancellation. Same special-cased dispatch.
        return _handle_run_sweep(state, args, abort_event, data, seq)
    if op == "run_sweep_iteration":
        return _handle_run_sweep_iteration(state, args, abort_event)
    return HANDLERS[op](state, args)


def andes_runtime() -> EngineRuntime:
    """The ANDES engine: a ``Wrapper`` per session, the existing handlers, ``_warm_andes``."""
    return EngineRuntime(
        name="andes",
        make_state=lambda workspace, session_id, owner_pid: Wrapper(
            workspace=workspace, session_id=session_id, owner_pid=owner_pid
        ),
        dispatch=_dispatch_andes,
        warm_up=_warm_andes,
    )


# ---- main entry point -------------------------------------------------------


def worker_main(
    ctrl: Connection,
    data: Connection,
    abort_event: EventType,
    workspace: str | None = None,
    session_id: str | None = None,
    owner_pid: int | None = None,
    engine: str = "andes",
) -> int:
    """Subprocess entry. Runs until a ``shutdown`` command arrives, the parent
    dies, or an unrecoverable error occurs.

    ``workspace``, when provided, enables the best-effort ``sys.audit`` hook
    that warns on out-of-workspace file opens (see
    ``_install_strict_fs_audit_hook`` for caveats).

    ``session_id`` (Unit 21) is forwarded so the wrapper's clone-on-write
    manager can name its per-session scratch dir
    ``<workspace>/.sessions/<session_id>/clone/`` — the same id the parent
    SessionManager uses to clean up the dir on session reap.

    ``owner_pid`` is the parent server's pid. It goes into the scratch dir's
    owner marker so a later server can tell the dir was abandoned (see
    ``core/session_dirs.py``).

    ``engine`` names the engine the session runs (``tensa.engines``); the worker
    loads its runtime and warms up only it. The default is ``andes``, and an ANDES
    worker behaves exactly as before.

    Unless a command is already waiting, the worker imports ANDES before it reads
    the first one (``_warm_andes``), so the first case load does not pay for it.

    ``abort_event`` is the session's ``multiprocessing.Event``. A sub-worker of
    a parallel sweep gets a ``PipeAbortEvent`` instead, which has only the
    ``is_set`` and ``wait`` that ``run_sweep_iteration`` uses (see
    ``core/sweep_pool.py`` for why it is not an ``Event``).

    Returns the process exit code (0 = clean shutdown).
    """
    _enable_faulthandler()
    _ignore_sigint()
    _set_parent_death_signal()
    _spawn_orphan_detector()
    # What ANDES logs while a command runs goes back with its reply (see
    # ``tensa.core.messages``). Installed before anything imports ANDES, and taken
    # off again when the loop ends so a worker run in-process leaves no handler. The
    # workspace is the root its paths are written relative to, so none is sent in full.
    install_capture(workspace)
    try:
        runtime = load_runtime(engine)
        # Import ANDES now, before the first ``recv``, so the first load does not. This
        # runs ahead of the audit hook on purpose: it reads only library files, and the
        # hook would log some of them (the system's ``mime.types``) as strays.
        warmed = _warm_up_if_idle(ctrl, runtime.warm_up)
        if warmed is not None and engine == "sienna":
            # The warm-up ran before any command existed, so the line rides on the
            # first reply through the same log capture every op's messages use:
            # the notice logger, which the capture listens to (``tensa.worker``
            # is not captured, and a line logged there never reaches the user).
            import logging

            from tensa.core.messages import NOTICE_LOGGER

            logging.getLogger(NOTICE_LOGGER).info(
                "The Sienna engine was started and warmed up in %d s.",
                round(warmed),
            )
        _install_strict_fs_audit_hook(workspace, engine, owner_pid)
        return _serve_commands(ctrl, data, abort_event, workspace, session_id, owner_pid, engine)
    finally:
        uninstall_capture()


def _serve_commands(
    ctrl: Connection,
    data: Connection,
    abort_event: EventType,
    workspace: str | None,
    session_id: str | None,
    owner_pid: int | None,
    engine: str = "andes",
) -> int:
    """The command loop of :func:`worker_main`: read a command, run it, send the
    reply (with what ANDES logged while it ran), until ``shutdown`` or a closed pipe."""

    runtime = load_runtime(engine)
    # ``workspace`` is forwarded so the wrapper's snapshot methods
    # (Unit 7) can resolve ``<workspace>/snapshots/<case>/<name>.{dill,json}``
    # without re-deriving the directory from the FastAPI app state (which
    # the worker subprocess can't read).
    state = runtime.make_state(workspace, session_id, owner_pid)

    def reply(message: dict[str, Any]) -> None:
        data.send(attach_log(message))

    while True:
        try:
            command = ctrl.recv()
        except (EOFError, OSError):
            # Parent closed the pipe; exit cleanly.
            return 0

        op = command.get("op")
        seq = command.get("seq")
        args = command.get("args") or {}

        if op == "shutdown":
            with contextlib.suppress(BrokenPipeError, OSError):
                data.send({"type": "result", "seq": seq, "payload": None})
            return 0

        begin_command(str(op))
        try:
            if op not in ENGINE_OPS[engine]:
                others = engines_with_op(str(op))
                if others:
                    raise EngineUnsupportedError(str(op), engine, others)
                raise AndesAppError(f"unknown op: {op!r}")
            payload = runtime.dispatch(state, str(op), args, abort_event, data, seq)
            reply({"type": "result", "seq": seq, "payload": payload})
        except DisturbanceCommitError as exc:
            reply(
                {
                    "type": "error",
                    "seq": seq,
                    "category": "disturbance-commit",
                    "detail": str(exc),
                }
            )
        except NoCaseLoadedError as exc:
            reply(
                {
                    "type": "error",
                    "seq": seq,
                    "category": "no-case-loaded",
                    "detail": str(exc),
                }
            )
        except ElementHasDependentsError as exc:
            # Carry the (capped) dependents and disturbances lists + their
            # total counts over the Pipe so the routes layer can build a typed
            # ``DeleteBlockedResponse`` body. ``extra`` is the worker
            # side's structured-extra escape hatch; the parent's
            # ``WorkerError`` exposes it via ``exc.extra``.
            reply(
                {
                    "type": "error",
                    "seq": seq,
                    "category": exc.__class__.__name__,
                    "detail": str(exc),
                    "extra": {
                        "dependents": exc.dependents,
                        "total": exc.total,
                        "disturbances": exc.disturbances,
                        "disturbances_total": exc.disturbances_total,
                    },
                }
            )
        except AndesAppError as exc:
            # Bundle-validation errors carry a domain-level ``category``
            # field (e.g., ``corrupt-zip``, ``manifest-malformed``) that
            # the route layer maps to specific HTTP statuses. Surface it
            # via the wire's ``category`` channel so the router doesn't
            # have to peek into ``detail`` strings.
            wire_category = exc.__class__.__name__
            extra: dict[str, Any] | None = None
            if isinstance(exc, EngineUnsupportedError):
                extra = {
                    "op": exc.op,
                    "engine": exc.engine,
                    "engines_with_op": list(exc.engines_with_op),
                }
            if isinstance(exc, UnsupportedModelsError):
                extra = {"unsupported": exc.models}
            if isinstance(exc, FillError):
                extra = {"problems": [dataclasses.asdict(problem) for problem in exc.problems]}
            bundle_category = getattr(exc, "category", None)
            if isinstance(bundle_category, str) and exc.__class__.__name__ == "BundleValidationError":
                wire_category = f"BundleValidationError:{bundle_category}"
                missing_fields = getattr(exc, "missing_fields", None)
                if missing_fields:
                    extra = {"missing_fields": list(missing_fields)}
            error_payload: dict[str, Any] = {
                "type": "error",
                "seq": seq,
                "category": wire_category,
                "detail": str(exc),
            }
            if extra is not None:
                error_payload["extra"] = extra
            reply(error_payload)
        except Exception as exc:  # noqa: BLE001 — last-resort
            reply(
                {
                    "type": "error",
                    "seq": seq,
                    "category": "internal-error",
                    "detail": f"{exc.__class__.__name__}: {exc}",
                }
            )
