"""The embedded Julia of one worker process, behind a small Python surface.

``juliacall`` embeds Julia in the Python process. It is imported inside
:meth:`JuliaHost.start`, never at module import, so a worker that never runs
Sienna pays nothing for it and importing this module imports no Julia. Before
the import, the environment decides what ``juliacall`` starts:

- ``PYTHON_JULIAPKG_EXE``, ``PYTHON_JULIAPKG_PROJECT`` and
  ``PYTHON_JULIAPKG_OFFLINE=yes``: the Julia executable, the folder holding the
  instantiated Sienna environment, and never download. ``juliapkg`` then uses
  the project as it is: it writes a ``pyjuliapkg`` folder and a ``lock.pid``
  file beside ``Project.toml`` and leaves ``Project.toml`` and
  ``Manifest.toml`` alone, so the folder must be writable.
- ``PYTHON_JULIACALL_EXE``, ``_PROJECT``, ``_BINDIR``, ``_LIB`` and ``_INIT``
  are removed: each would make ``juliacall`` start another Julia or project
  than the one TENSA found, or none.
- ``PYTHON_JULIACALL_THREADS=1`` and ``PYTHON_JULIACALL_HANDLE_SIGNALS=no``:
  one Julia thread, whatever ``JULIA_NUM_THREADS`` says, and Julia installs no
  signal handlers. The worker leaves Ctrl+C to the server and is stopped by it,
  and ``faulthandler`` keeps the crash signals; PythonCall needs Julia's own
  handlers only when Julia runs more than one thread, which it does not here.
  Julia must then be called from the worker's main thread only.
- ``JULIA_LOAD_PATH`` is set to the active project, the engine's own compiled packages
  (``compiled.py``) and the standard library, so nothing of the user's default Julia
  environment is loaded.

``juliapkg`` prints ``[juliapkg]`` lines when it resolves, and a worker's
streams must stay clean, so both Python streams are redirected for the import
and what was printed is logged at debug level on ``tensa.sienna``. Julia
writes to the process's file descriptors, which no Python redirect reaches, so
a module is loaded with Julia's own streams sent to a temporary file, whose text
is logged the same way. What Julia itself might
print while ``juliacall`` starts it (``using PythonCall``, which precompiles
only when its cache is stale) is not caught: redirecting the descriptors there
would bind Julia's ``stdout`` and ``stderr`` to the redirect target for the
life of the process.

A module comes from the compiled package that has it, made by ``tensa warm-cache
--engine sienna`` (``compiled.py``), so what its calls run is native code already. Where
there is none that fits, the module's file is included and Julia compiles each function
as it is first called, which takes minutes and gives the same answers.

``juliacall`` is one Julia per process, so a second bridge in the same process
shares the module the first loaded instead of loading it again. The
dynamics module (``TensaSiennaDyn.jl``) is loaded the same way, but only
when a session first needs dynamics, so a session that only solves power flows
never loads PowerSimulationsDynamics.

Every call into Julia goes through :meth:`JuliaHost._call`, which turns a
``juliacall.JuliaError`` into :class:`~tensa.core.errors.SiennaError`: the
first line of Julia's message, without the ``ArgumentError: `` or
``ErrorException: `` prefix the module puts on its own messages for the user,
scrubbed of the server's paths. A call with arguments the Julia function has
no method for (a session that is ``None``, say) is the caller's mistake and
stays a ``TypeError``, with the first line of Julia's message only. Everything
logged goes through the same scrubber, at debug level.

The dynamics functions answer JSON documents and report a failure a user can
cause as ``{"ok": false, "stage", "error", "notes"}`` instead of throwing.
Each such answer becomes one :class:`~tensa.core.errors.SiennaError` whose
message is the answer's ``error`` and whose ``stage`` attribute carries the
answer's ``stage`` as Julia gave it; the bridge does not classify stages. Only
a Julia exception (not an answer) is an engine failure, mapped as above.
"""

from __future__ import annotations

import contextlib
import io
import json
import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy

from tensa.core.errors import EngineUnavailableError, JuliaUnavailableError, SiennaError
from tensa.core.messages import PathScrubber
from tensa.engines.left_without import KEEPS_DOWN_TO
from tensa.engines.sienna import compiled, environment

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

log = logging.getLogger("tensa.sienna")

# Prefixes of the Julia module's own messages, which are written for the user;
# another exception type's first line is kept whole.
_OWN_PREFIXES = ("ArgumentError: ", "ErrorException: ")

# The prefix juliacall puts on a Julia error it raises as a Python built-in
# exception, such as the ``TypeError`` of a ``MethodError`` on the called function.
_PYTHONCALL_PREFIX = "Julia: "

# What juliacall reads that would start another Julia or project, or none.
_FOREIGN_JULIACALL = (
    "PYTHON_JULIACALL_EXE",
    "PYTHON_JULIACALL_PROJECT",
    "PYTHON_JULIACALL_BINDIR",
    "PYTHON_JULIACALL_LIB",
    "PYTHON_JULIACALL_INIT",
)

# Runs {work} with Julia's streams sent to a temporary file and answers
# what was printed and the error, if any, as text. Every module is loaded through it.
# Removing the file is best effort: on Windows another handle on it (a virus
# scanner, a process started during the include that inherited the redirected
# streams) makes `rm` fail with EBUSY even with `force`, which forgives only a
# file that is not there. `tempname` has registered the path with Julia's own
# cleanup, which removes it later or at exit, so a file left behind does not
# fail the include. The streams are set and put back by hand: `open` and
# `redirect_stdio` with a block are compiled for each block, a second or more each time.
_QUIETLY = """\
let path = tempname(), failure = nothing, streams = (stdout, stderr), io = open(path, "w")
    try
        redirect_stdout(io)
        redirect_stderr(io)
        try
            {work}
        catch err
            failure = sprint(showerror, err)
        finally
            redirect_stdout(streams[1])
            redirect_stderr(streams[2])
            close(io)
        end
        (read(path, String), failure)
    finally
        try
            rm(path; force=true)
        catch
        end
    end
end"""

# Includes the file of a module.
_INCLUDE = 'include(raw"{path}")'

# Loads the compiled package that has a module, and gives its modules the names in Main they
# have when their files are included. Julia compiles a package whose code on disk does not fit,
# which takes minutes, so it is asked first and an answer of no is an error. A package whose
# modules use those of another is of no use where that one was included from its files, since
# the two would not be the same modules.
_LOAD = """\
let id = Base.PkgId(Base.UUID("{uuid}"), "{name}")
    for needed in split("{needs}")
        any(there -> there.name == needed, keys(Base.loaded_modules)) ||
            error("$(needed) is not in use in this process")
    end
    Base.isprecompiled(id) || error("it does not fit this Julia and these packages")
    package = Base.require(id)
    for name in Symbol.(split("{modules}"))
        Core.eval(Main, :(const $name = $(getfield(package, name))))
    end
end"""


def _first_line(text: str, fallback: str) -> str:
    """The first line of ``text``, or ``fallback`` when there is none."""
    lines = text.splitlines()
    return lines[0] if lines and lines[0] else fallback


def _float_array(values: Any) -> Any:
    """The Julia vector as a numpy array of floats, in one crossing.

    The array wrapper PythonCall hands a Python callable for a Julia
    ``Vector{Float64}`` supports ``__array__``, so numpy copies the whole
    buffer at once; indexing the wrapper element by element would be a Julia
    call per element. The list comprehension is the fallback for a wrapper
    that does not.
    """
    try:
        return numpy.asarray(values, dtype=float)
    except Exception:
        return numpy.asarray([float(v) for v in values], dtype=float)


class _StepHook:
    """Wraps the user's ``on_step`` so it can cross into Julia and back.

    Julia calls the instance with ``t`` and a Julia ``Vector{Float64}``. A
    return of exactly ``False`` from the user's callable stops the run;
    anything else continues. An exception is stored and ``False`` is returned,
    so Julia ends the run and reports it, and the bridge re-raises the stored
    exception in Python after Julia has returned; a Python exception never
    unwinds through Julia's frames.
    """

    def __init__(self, on_step: Callable[[float, Any], bool]) -> None:
        self._on_step = on_step
        self.error: BaseException | None = None

    def __call__(self, t: Any, values: Any) -> bool:
        if self.error is not None:
            return False
        try:
            result = self._on_step(float(t), _float_array(values))
        except BaseException as exc:  # stored, never raised into Julia
            self.error = exc
            return False
        return result is not False


class JuliaHost:
    """The embedded Julia of one worker process, and one module of TENSA's in it.

    Nothing happens at construction. :meth:`start` finds Julia, sets the
    environment ``juliacall`` reads, imports it and loads the module;
    :meth:`_call` calls a function of it, and the JSON strings the modules
    answer are read by :meth:`_json`. ``scrub`` takes the server's paths out of
    a message the way the worker scrubs ANDES's messages; without one, a
    :class:`~tensa.core.messages.PathScrubber` with no workspace is used, which
    leaves no absolute path in a message.

    :class:`JuliaBridge` is the Sienna engine's; a study of another engine that
    runs in Julia has a subclass with its own module, and shares the Julia
    project, the start and the errors.
    """

    #: The engine whose study or session this Julia runs.
    engine = "sienna"
    #: The first module's name in Julia.
    module = "TensaSienna"
    #: What a refusal of the Julia side is raised as.
    refusal: type[SiennaError] = SiennaError

    def __init__(self, scrub: Callable[[str], str] | None = None) -> None:
        self._scrub: Callable[[str], str] = PathScrubber() if scrub is None else scrub
        self._jl: Any = None
        self._ts: Any = None
        self._julia_error: type[Exception] | None = None

    def _module_path(self) -> Path:
        """The file of the first module."""
        return environment.module_path()

    def _unavailable(self, reason: str) -> EngineUnavailableError:
        """The error for a Julia that is not there: the study cannot run, though its
        engine, which is not a Julia package, is available."""
        return JuliaUnavailableError(self.engine, reason)

    @property
    def started(self) -> bool:
        """Whether :meth:`start` has run to the end."""
        return self._ts is not None

    def start(self) -> None:
        """Start Julia and load the first module. Safe to call again.

        Raises :class:`EngineUnavailableError` when the environment check
        finds a reason Julia cannot start, or when the import of ``juliacall``
        or the loading of the module fails.
        """
        if self.started:
            return
        reason = environment.sienna_unavailable_reason()
        if reason is not None:
            raise self._unavailable(reason)
        executable = environment.julia_executable()
        if executable is None:
            # The check above already covers this; it is here for the type.
            raise self._unavailable("Julia was not found")
        self._set_environment(executable, environment.sienna_project())
        out, err = io.StringIO(), io.StringIO()
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                # juliacall ships no type stubs and is not installed where the
                # type check runs in CI; the mypy override for it in
                # pyproject.toml covers both, so everything it hands back is
                # Any and every use of it stays inside this module.
                import juliacall

                jl = juliacall.Main
                self._load(jl, self.module, self._module_path())
        except Exception as exc:
            self._log_printed(out.getvalue() + err.getvalue())
            text = self._scrub(str(exc))
            log.debug("Julia could not start: %s", text)
            first = _first_line(text, type(exc).__name__)
            if isinstance(exc, PermissionError):
                # juliapkg writes its lock and its state beside Project.toml.
                name = Path(os.path.abspath(environment.sienna_project())).name
                first = (
                    f"the Sienna Julia environment at {name} cannot be written to, "
                    f"and juliapkg keeps its lock and state there ({first})"
                )
            raise self._unavailable(f"Julia could not start: {first}") from exc
        self._log_printed(out.getvalue() + err.getvalue())
        self._jl = jl
        self._ts = getattr(jl, self.module)
        self._julia_error = juliacall.JuliaError

    def _load(self, jl: Any, module: str, path: Path) -> None:
        """Bring a module into this process's Julia, once: from the image that ``tensa
        warm-cache --engine sienna`` compiled, or from its file where there is no image that fits.
        A failure of the include is a ``RuntimeError`` with Julia's message."""
        if bool(jl.seval(f"isdefined(Main, :{module})")):
            return
        package, why = compiled.package_of(module, environment.sienna_project())
        if package is not None:
            work = (
                _LOAD.replace("{uuid}", package.uuid)
                .replace("{name}", package.name)
                .replace("{needs}", " ".join(package.needs))
                .replace("{modules}", " ".join(package.modules))
            )
            failure = self._quietly(jl, work)
            if failure is None:
                log.debug("%s was loaded from the compiled %s", module, package.name)
                return
            why = f"the compiled {package.name} was not used: {_first_line(failure, 'no reason')}"
        log.info(
            "%s is compiled as it is used, which takes minutes, because %s", module, self._scrub(why)
        )
        failure = self._quietly(jl, _INCLUDE.replace("{path}", str(path)))
        if failure is not None:
            raise RuntimeError(failure)

    def _quietly(self, jl: Any, work: str) -> str | None:
        """Run ``work`` in Julia, log what it prints, and answer its error."""
        printed, failure = jl.seval(_QUIETLY.replace("{work}", work))
        self._log_printed(str(printed))
        return None if failure is None else str(failure)

    def _start_module(self, module: str, path: Path, what: str) -> Any:
        """The Julia module ``module``, loaded the first time it is asked for.

        Starts Julia first when it is not started. Raises
        :class:`EngineUnavailableError` when Julia cannot start or the loading
        fails; ``what`` names the module in the message.
        """
        self.start()
        out, err = io.StringIO(), io.StringIO()
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self._load(self._jl, module, path)
        except Exception as exc:
            self._log_printed(out.getvalue() + err.getvalue())
            text = self._scrub(str(exc))
            log.debug("Julia could not load the %s module: %s", what, text)
            first = _first_line(text, type(exc).__name__)
            raise self._unavailable(
                f"Julia could not load the {what} module: {first}"
            ) from exc
        self._log_printed(out.getvalue() + err.getvalue())
        return getattr(self._jl, module)

    @staticmethod
    def _set_environment(executable: Path, project: Path) -> None:
        """Set what ``juliacall`` and ``juliapkg`` read when they are imported."""
        for name in _FOREIGN_JULIACALL:
            if os.environ.pop(name, None) is not None:
                log.debug("%s was set; it is removed so TENSA's Julia starts", name)
        os.environ["PYTHON_JULIAPKG_EXE"] = str(executable)
        os.environ["PYTHON_JULIAPKG_PROJECT"] = str(project)
        os.environ["PYTHON_JULIAPKG_OFFLINE"] = "yes"
        os.environ["PYTHON_JULIACALL_THREADS"] = "1"
        os.environ["PYTHON_JULIACALL_HANDLE_SIGNALS"] = "no"
        os.environ["JULIA_LOAD_PATH"] = compiled.load_path()

    def _log_printed(self, text: str) -> None:
        """Log what ``juliapkg`` or Julia printed, a line at a time."""
        for line in self._scrub(text).splitlines():
            if line.strip():
                log.debug("julia: %s", line)

    @staticmethod
    def _json(answer: Any) -> dict[str, Any]:
        """Parse the JSON text the Julia side answered (a Julia string becomes a
        Python ``str`` with ``str(...)``)."""
        parsed: dict[str, Any] = json.loads(str(answer))
        return parsed

    def _call(self, name: str, *args: Any, _module: Any = None, **kwargs: Any) -> Any:
        """Call the module's function ``name`` and turn a Julia error into
        :class:`SiennaError`. Every call into Julia goes through here.

        ``_module`` is the Julia module object to call on; it defaults to the
        first module and is the dynamics module for the dynamics functions.
        The keyword is named with a leading underscore so it can never collide
        with a Julia keyword argument.
        """
        module = self._ts if _module is None else _module
        if module is None:
            raise self._unavailable("Julia has not been started")
        try:
            return getattr(module, name)(*args, **kwargs)
        except TypeError as exc:
            text = str(exc)
            if not text.startswith(_PYTHONCALL_PREFIX):
                raise
            # No method of the function takes these arguments: the caller's
            # mistake, not the case's, so it stays a TypeError.
            text = self._scrub(text[len(_PYTHONCALL_PREFIX) :])
            log.debug("Julia refused the arguments of %s: %s", name, text)
            raise TypeError(f"{name}: {_first_line(text, 'MethodError')}") from None
        except Exception as exc:
            if self._julia_error is None or not isinstance(exc, self._julia_error):
                raise
            text = self._scrub(str(exc))
            log.debug("Julia error in %s: %s", name, text)
            first = _first_line(text, type(exc).__name__)
            for prefix in _OWN_PREFIXES:
                if first.startswith(prefix):
                    first = first[len(prefix) :]
                    break
            raise self.refusal(first) from exc


class JuliaBridge(JuliaHost):
    """The Sienna engine's Julia: the engine's modules and their functions.

    :meth:`start` loads the first module; the dynamics, network matrix and
    operations modules are loaded the first time a session needs each.
    """

    def __init__(self, scrub: Callable[[str], str] | None = None) -> None:
        super().__init__(scrub)
        self._ts_dyn: Any = None
        self._ts_net: Any = None
        self._ts_ops: Any = None
        self._ts_case: Any = None

    def _unavailable(self, reason: str) -> EngineUnavailableError:
        """The Sienna engine is this Julia, so without it the engine is unavailable."""
        return EngineUnavailableError(self.engine, reason)

    @property
    def dynamics_started(self) -> bool:
        """Whether :meth:`start_dynamics` has run to the end."""
        return self._ts_dyn is not None

    @property
    def network_started(self) -> bool:
        """Whether :meth:`start_network` has run to the end."""
        return self._ts_net is not None

    @property
    def ops_started(self) -> bool:
        """Whether :meth:`start_ops` has run to the end."""
        return self._ts_ops is not None

    def start_dynamics(self) -> None:
        """Include the dynamics module. Safe to call again."""
        if not self.dynamics_started:
            self._ts_dyn = self._start_module(
                "TensaSiennaDyn", environment.dynamics_module_path(), "dynamics"
            )
            self._ts_dyn.keep_power_down_to(KEEPS_DOWN_TO)

    def start_network(self) -> None:
        """Include the network matrix module. Safe to call again."""
        if not self.network_started:
            self._ts_net = self._start_module(
                "TensaSiennaNet", environment.network_module_path(), "network"
            )

    def start_ops(self) -> None:
        """Include the operations module. Safe to call again. Its packages
        (PowerSimulations and HiGHS) are in the same shipped environment."""
        if not self.ops_started:
            self._ts_ops = self._start_module(
                "TensaSiennaOps", environment.ops_module_path(), "operations"
            )

    @property
    def case_started(self) -> bool:
        """Whether :meth:`start_case` has run to the end."""
        return self._ts_case is not None

    def start_case(self) -> None:
        """Include the module that builds a System from a document. Safe to call again."""
        if not self.case_started:
            self._ts_case = self._start_module(
                "TensaSiennaCase", environment.case_module_path(), "case builder"
            )

    def build_case(
        self, document_json: str, rules_json: str, scratch: Path, unsimulated: str
    ) -> tuple[Any, dict[str, Any]]:
        """Build a System from a case document (its JSON text) and the units that hold a voltage.

        The answer is the Julia session object and what the
        build says: ``names``, ``notes``, ``left_out`` and ``unsupported``. ``unsimulated``
        is what becomes of a unit whose machine Sienna has no model of: ``"leave_out"`` or
        ``"keep"`` it without a dynamic model."""
        self.start_case()
        built = self._call(
            "build_case",
            document_json,
            rules_json,
            _module=self._ts_case,
            scratch=str(scratch),
            unsimulated=unsimulated,
        )
        return built[0], self._json(built[1])

    def export_case(
        self, document_json: str, rules_json: str, path: Path, scratch: Path
    ) -> dict[str, Any]:
        """Write the System of a case document to ``path`` with PowerSystems' ``to_json``,
        and answer what the build says."""
        self.start_case()
        return self._json(
            self._call(
                "export_case",
                document_json,
                rules_json,
                str(path),
                _module=self._ts_case,
                scratch=str(scratch),
            )
        )

    def report(self, session: Any) -> dict[str, Any]:
        """What the build says of the case."""
        return self._json(self._call("report_json", session))

    def topology(self, session: Any) -> dict[str, Any]:
        """The System in TENSA's terms."""
        return self._json(self._call("topology_json", session))

    def pflow(
        self,
        session: Any,
        tolerance: float | None = None,
        max_iterations: int | None = None,
        method: str = "newton",
        enforce_q_limits: bool = False,
        start: Mapping[int, tuple[float, float]] | None = None,
    ) -> dict[str, Any]:
        """Solve the AC power flow; only the keywords that differ from the
        Julia function's own defaults are passed. ``start`` has the magnitude and
        the angle in degrees each bus starts at, in place of the case's."""
        keywords: dict[str, Any] = {}
        if start is not None:
            keywords["start"] = json.dumps({str(number): at for number, at in start.items()})
        if method != "newton":
            keywords["method"] = method
        if enforce_q_limits:
            keywords["enforce_q_limits"] = True
        if tolerance is not None:
            keywords["tolerance"] = tolerance
        if max_iterations is not None:
            keywords["max_iterations"] = max_iterations
        return self._json(self._call("pflow_json", session, **keywords))

    def set_fields(self, session: Any, rows: str) -> dict[str, Any]:
        """Set fields of elements in the System of a study's copy; what was refused
        comes back in the answer (``set_fields_json``)."""
        return self._json(self._call("set_fields_json", session, rows))

    def dc_pflow(self, session: Any, method: str) -> dict[str, Any]:
        """Solve the DC power flow by ``method`` (``"dc"`` or ``"ptdf-dc"``)."""
        self.start_network()
        return self._json(
            self._call("dc_pflow_json", session, _module=self._ts_net, method=method)
        )

    def versions(self) -> dict[str, Any]:
        """The Julia and Sienna package versions of the environment."""
        return self._json(self._call("versions_json"))

    def network_matrix(self, session: Any, kind: str, file: Path) -> dict[str, Any]:
        """Build the matrix and write it to ``file``; answer the JSON descriptor."""
        self.start_network()
        return self._json(
            self._call(
                "network_matrix_json",
                session,
                _module=self._ts_net,
                kind=kind,
                file=str(file),
            )
        )

    def dispatch(
        self,
        session: Any,
        network_model: str,
        duals: bool = False,
        voltage_limits: Mapping[int, tuple[float, float]] | None = None,
    ) -> dict[str, Any]:
        """Solve the one-period economic dispatch; loads the ops module on first call.

        ``voltage_limits`` are the lowest and highest voltage of every bus by its
        number, which an AC network is held to."""
        self.start_ops()
        limits = {}
        if voltage_limits is not None:
            rows = [[bus, low, high] for bus, (low, high) in voltage_limits.items()]
            limits["voltage_limits_json"] = json.dumps(rows)
        return self._json(
            self._call(
                "dispatch_json",
                session,
                _module=self._ts_ops,
                network_model=network_model,
                duals=duals,
                **limits,
            )
        )

    def uc(
        self,
        session: Any,
        network_model: str,
        horizon_h: int,
        resolution_min: int,
        series: Sequence[float],
        overrides: Mapping[str, Mapping[str, Any]],
        curves: Sequence[Mapping[str, Any]] = (),
        before: Sequence[Mapping[str, Any]] = (),
    ) -> dict[str, Any]:
        """Solve the unit commitment; loads the ops module on first call.

        ``curves`` is the cost of the units whose own is not one straight line, in pieces, and
        ``before`` the output in MW of each that runs before the first period."""
        self.start_ops()
        return self._json(
            self._call(
                "uc_json",
                session,
                _module=self._ts_ops,
                network_model=network_model,
                horizon_h=horizon_h,
                resolution_min=resolution_min,
                series_json=json.dumps(list(series)),
                overrides_json=json.dumps(dict(overrides)),
                curves_json=json.dumps(list(curves) or None),
                before_json=json.dumps(list(before) or None),
            )
        )

    def sim(
        self,
        session: Any,
        load_profile: Sequence[float],
        network_model: str,
        curves: Sequence[Mapping[str, Any]] = (),
        before: Sequence[Mapping[str, Any]] = (),
    ) -> dict[str, Any]:
        """Run the two-stage simulation; loads the ops module on first call."""
        self.start_ops()
        return self._json(
            self._call(
                "sim_json",
                session,
                _module=self._ts_ops,
                load_profile=[float(v) for v in load_profile],
                network_model=network_model,
                curves_json=json.dumps(list(curves) or None),
                before_json=json.dumps(list(before) or None),
            )
        )

    def apply_series(
        self,
        session: Any,
        payload_json: str,
    ) -> None:
        """Apply a series block's load profiles to the session's system.

        The payload is a JSON string with ``start``, ``resolution_s``, ``steps``,
        and ``loads`` (a list of ``name`` plus ``factors``). The Julia side
        resolves names to components and applies the time series.
        """
        self.start_ops()
        self._call(
            "apply_series!",
            session,
            payload_json,
            _module=self._ts_ops,
        )

    def dyn_plan(self, session: Any, load_model: str = "as-case") -> dict[str, Any]:
        """What a dynamic run of this session would be made of.

        A ``ready: false`` answer (no power flow solved, no dynamic models) is
        returned, not raised: it is an ``ok: true`` document with a ``reason``.
        """
        self.start_dynamics()
        return self._checked(
            "dyn_plan_json",
            self._call("dyn_plan_json", session, _module=self._ts_dyn, load_model=load_model),
        )

    def eig(
        self,
        session: Any,
        load_model: str = "as-case",
        matrix_file: Path | None = None,
    ) -> dict[str, Any]:
        """Small-signal analysis at the solved operating point.

        ``matrix_file`` names a file inside the session's scratch folder the
        reduced state matrix is written to; only the keywords given are passed.
        """
        self.start_dynamics()
        keywords: dict[str, Any] = {"load_model": load_model}
        if matrix_file is not None:
            keywords["matrix_file"] = str(matrix_file)
        return self._checked(
            "eig_json", self._call("eig_json", session, _module=self._ts_dyn, **keywords)
        )

    def tds_init(self, session: Any, load_model: str = "as-case") -> dict[str, Any]:
        """Build the simulation and report the initialisation without stepping.

        An ``initialized: false`` answer is returned, not raised: it is an
        ``ok: true`` document with PSID's reason in ``notes``.
        """
        self.start_dynamics()
        return self._checked(
            "tds_init_json",
            self._call("tds_init_json", session, _module=self._ts_dyn, load_model=load_model),
        )

    def tds_run(
        self,
        session: Any,
        tf: float,
        step: float | None = None,
        disturbances: Sequence[Mapping[str, Any]] | None = None,
        load_model: str = "as-case",
        ext: Mapping[str, Any] | None = None,
        on_step: Callable[[float, Any], bool] | None = None,
    ) -> dict[str, Any]:
        """A time-domain run from 0 to ``tf`` seconds.

        ``disturbances`` is a list of disturbance documents, sent to Julia as
        one JSON string. ``ext`` is the validated ``ext.sienna`` document,
        sent to Julia as one JSON string; the Julia side applies it to the
        copy of the System the run is built from. ``on_step`` is called once
        for the initial point and once after every accepted step with
        ``(t, values)``, the values a numpy array of floats in the column
        plan's order; returning exactly ``False`` stops the run. An exception
        it raises stops the run and is raised again here after Julia has
        returned; it never unwinds through Julia's frames. A
        ``status: "failed"`` answer is returned, not raised: the rows up to
        there are a result.
        """
        self.start_dynamics()
        keywords: dict[str, Any] = {"load_model": load_model}
        if step is not None:
            keywords["step"] = step
        if disturbances is not None:
            keywords["disturbances"] = json.dumps(list(disturbances))
        if ext is not None:
            keywords["ext"] = json.dumps(dict(ext))
        hook = _StepHook(on_step) if on_step is not None else None
        if hook is not None:
            keywords["on_step"] = hook
        answer: Any = None
        try:
            answer = self._call("tds_run_json", session, _module=self._ts_dyn, tf=tf, **keywords)
        finally:
            # The user's own exception comes out however the Julia call ended,
            # and the Julia answer or error is discarded for it.
            if hook is not None and hook.error is not None:
                raise hook.error from None
        return self._checked("tds_run_json", answer)

    def _checked(self, name: str, answer: Any) -> dict[str, Any]:
        """Parse a dynamics answer and raise on ``ok: false``.

        The Julia side answers ``{"ok": false, "stage", "error", "notes"}``
        for a failure a user can cause. It becomes one
        :class:`~tensa.core.errors.SiennaError` with the answer's ``error`` as
        the message and the answer's ``stage`` carried as an attribute, as
        Julia gave it; the bridge does not classify stages.
        """
        parsed = self._json(answer)
        if parsed.get("ok", True):
            return parsed
        stage = str(parsed.get("stage", ""))
        message = self._scrub(str(parsed.get("error", "the dynamics call failed")))
        log.debug("Julia dynamics %s refused at stage %s: %s", name, stage, message)
        raise SiennaError(message, stage=stage)
