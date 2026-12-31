"""Parent-side hygiene around spawning a worker subprocess.

Two things have to be arranged by the server, because the worker cannot do them
for itself in time:

- **BLAS thread caps.** Every worker imports numpy, and numpy's BLAS starts one
  thread per core unless told otherwise. A few workers on a many-core machine
  then fight over the cores. ``worker_spawn_env`` puts a cap in the environment
  of a worker as it starts. It has to be there from the child's first
  instruction: the child reads these variables when numpy loads, and under the
  ``spawn`` start method numpy loads while the child is still re-importing the
  parent's modules, before ``worker_main`` runs.
- **A Windows Job Object.** On Linux a worker asks the kernel to SIGTERM it when
  the server dies (``PR_SET_PDEATHSIG``) and on macOS it polls its parent. Windows
  has neither, so a server that is killed leaves its workers running.
  ``attach_kill_on_close_job`` puts each worker in a Job Object that Windows
  tears down, workers included, when the server process goes away.

Capping threads
---------------
Each of ``OMP_NUM_THREADS``, ``OPENBLAS_NUM_THREADS``, ``MKL_NUM_THREADS``,
``VECLIB_MAXIMUM_THREADS`` and ``NUMEXPR_NUM_THREADS`` defaults to 4 in the
worker. A variable already set in the server's environment is left as it is.
The libraries do not read these independently: OpenBLAS, MKL and numexpr each
prefer their own variable but fall back to ``OMP_NUM_THREADS``, so a user who set
only ``OMP_NUM_THREADS=1`` has pinned all of them. The variables left unset
therefore take that value (a positive integer) instead of 4. OpenBLAS also
honours the legacy ``GOTO_NUM_THREADS`` ahead of ``OMP_NUM_THREADS``, so when it
is set ``OPENBLAS_NUM_THREADS`` is left for OpenBLAS to resolve itself.
``TENSA_WORKER_THREADS=N`` sets all five to ``N`` whatever else is set.

The environment is edited process-wide
--------------------------------------
``multiprocessing`` gives a spawned child the parent's environment and offers no
per-child hook, so ``worker_spawn_env`` edits ``os.environ`` around
``Process.start()`` and restores it afterwards. For that moment the server's own
environment carries the caps. Two consequences: the lock only keeps worker spawns
from interleaving, so a subprocess another thread launches in the window inherits
the caps; and glibc's ``setenv`` is not safe against a concurrent ``getenv`` in
another thread. CPython itself reads ``os.environ``, not ``getenv``, and the window
lasts only as long as ``start()`` takes, so the risk is small. A bootstrap target
that sets the variables before numpy loads would not avoid it: under ``spawn`` the
child re-imports the parent's ``__main__`` (the ``tensa`` entry point, which
imports numpy) before it unpickles the target, so the variables must already be in
the environment the child is exec'd with.
"""

from __future__ import annotations

import contextlib
import ctypes
import logging
import os
import pickle
import sys
import threading
from collections.abc import Callable, Iterator, Mapping
from multiprocessing.connection import Connection, wait
from multiprocessing.process import BaseProcess
from typing import Any

from tensa.core.win32 import last_error, load_kernel32

# ``_load_kernel32`` and ``_last_error`` stay module names so tests (and callers
# that inject fakes) can replace them here.
_load_kernel32 = load_kernel32
_last_error = last_error

log = logging.getLogger("tensa.worker_spawn")

THREAD_ENV_VARS = (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "NUMEXPR_NUM_THREADS",
)
DEFAULT_WORKER_THREADS = 4
WORKER_THREADS_ENV = "TENSA_WORKER_THREADS"

# ``os.environ`` is process-wide, so two spawns must not interleave their edits.
_spawn_env_lock = threading.Lock()


#: What a pipe takes with nobody reading it, with room to spare (Windows gives it 8 KiB).
_FITS_UNREAD = 4096


class AnswerPipe:
    """The server's end of the pipe a worker answers on.

    The pipe alone does not say that the worker is gone: Windows copies the worker's end for
    it, and the copy of a worker that died before it took it stays open here. So a read
    watches the process as well.
    """

    def __init__(self, conn: Connection, process: BaseProcess) -> None:
        self._conn = conn
        self._process = process

    def recv(self) -> Any:
        """The next message. ``EOFError`` once the worker is gone and has left none."""
        if self._conn not in wait([self._conn, self._process.sentinel]) and not self._conn.poll():
            raise EOFError("the worker process has ended")
        return self._conn.recv()

    def close(self) -> None:
        self._conn.close()


class CommandPipe:
    """The server's end of the pipe a worker takes its commands from.

    A long command to a worker that died before it took its end would wait for a reader for
    good, so when the first command is long the worker is asked whether it is there.
    """

    def __init__(self, conn: Connection, answers: AnswerPipe) -> None:
        self._conn = conn
        self._answers = answers
        self._used = False

    def send(self, message: dict[str, Any]) -> None:
        if not self._used and len(pickle.dumps(message)) > _FITS_UNREAD:
            self._conn.send({"op": "hello", "args": {}, "seq": 0})
            self._answers.recv()
        self._used = True
        self._conn.send(message)

    def close(self) -> None:
        self._conn.close()


def _positive_int(raw: str | None) -> int | None:
    """``raw`` as a positive integer, or ``None``."""
    if raw is None:
        return None
    try:
        count = int(raw)
    except ValueError:
        return None
    return count if count >= 1 else None


def _omp_threads(raw: str | None) -> int | None:
    """The count in ``OMP_NUM_THREADS``, or ``None`` when it holds none.

    OpenMP lets the variable hold a comma-separated list, one count per nesting
    level. The first is the outermost level, and the one OpenBLAS reads.
    """
    return None if raw is None else _positive_int(raw.split(",")[0])


def worker_thread_env(environ: Mapping[str, str]) -> dict[str, str]:
    """The variables to add to ``environ`` for a new worker.

    ``TENSA_WORKER_THREADS`` (a positive integer) wins over everything and
    returns all five variables. Without it, only the variables ``environ`` does
    not already set are added, each with the count from ``OMP_NUM_THREADS`` when
    that is set to a positive integer (the other libraries follow it, so the user
    has already chosen their count) and with the default otherwise. A bad
    ``TENSA_WORKER_THREADS`` is logged and ignored.
    """
    raw = environ.get(WORKER_THREADS_ENV)
    if raw is not None:
        threads = _positive_int(raw)
        if threads is not None:
            return dict.fromkeys(THREAD_ENV_VARS, str(threads))
        log.warning(
            "ignoring %s=%r: expected a positive integer",
            WORKER_THREADS_ENV,
            raw,
        )
    inherited = _omp_threads(environ.get("OMP_NUM_THREADS"))
    fill = str(inherited if inherited is not None else DEFAULT_WORKER_THREADS)
    added = {name: fill for name in THREAD_ENV_VARS if name not in environ}
    if "GOTO_NUM_THREADS" in environ:
        # OpenBLAS reads this before OMP_NUM_THREADS; an OPENBLAS_NUM_THREADS of
        # ours would override the user's choice.
        added.pop("OPENBLAS_NUM_THREADS", None)
    return added


@contextlib.contextmanager
def worker_spawn_env() -> Iterator[None]:
    """Start a worker inside this block and it gets the thread caps.

    ``multiprocessing`` copies ``os.environ`` when ``Process.start()`` runs. The
    block adds the caps to ``os.environ`` and restores it on exit, so the server's
    own environment is unchanged afterwards (its numpy is long loaded, and nothing
    else it spawns should inherit a cap meant for workers).
    """
    with _spawn_env_lock:
        added = worker_thread_env(os.environ)
        previous = {name: os.environ.get(name) for name in added}
        os.environ.update(added)
        try:
            yield
        finally:
            for name, value in previous.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value


# ---- Windows Job Object -----------------------------------------------------

_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9
_PROCESS_TERMINATE = 0x0001
_PROCESS_SET_QUOTA = 0x0100


class _JobObjectBasicLimitInformation(ctypes.Structure):
    # Fixed-width integers rather than ``wintypes``: ``DWORD`` is ``c_ulong``, which
    # is 8 bytes on LP64 and would make this layout differ from the Windows one.
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", ctypes.c_uint32),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", ctypes.c_uint32),
        ("SchedulingClass", ctypes.c_uint32),
    ]


class _IoCounters(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
    ]


class _JobObjectExtendedLimitInformation(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _JobObjectBasicLimitInformation),
        ("IoInfo", _IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class KillOnCloseJob:
    """A Windows Job Object that kills every process in it when its last handle
    closes.

    The handle is held for the life of the server and never closed explicitly:
    when the server process ends, however it ends, Windows closes the handle and
    kills the workers. ``kernel32`` and ``get_last_error`` are injectable so the
    call sequence can be tested on any OS.
    """

    def __init__(
        self,
        kernel32: Any,
        get_last_error: Callable[[], int] = _last_error,
    ) -> None:
        self._kernel32 = kernel32
        self._get_last_error = get_last_error
        handle = kernel32.CreateJobObjectW(None, None)
        if not handle:
            raise OSError(f"CreateJobObjectW failed (Windows error {get_last_error()})")
        info = _JobObjectExtendedLimitInformation()
        info.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel32.SetInformationJobObject(
            handle,
            _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
            ctypes.byref(info),
            ctypes.sizeof(info),
        ):
            error = get_last_error()
            kernel32.CloseHandle(handle)
            raise OSError(f"SetInformationJobObject failed (Windows error {error})")
        self._handle = handle

    def assign(self, pid: int) -> None:
        """Put the process ``pid`` in the job. Raises ``OSError`` on failure."""
        kernel32 = self._kernel32
        process = kernel32.OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, pid)
        if not process:
            raise OSError(f"OpenProcess({pid}) failed (Windows error {self._get_last_error()})")
        try:
            if not kernel32.AssignProcessToJobObject(self._handle, process):
                raise OSError(
                    f"AssignProcessToJobObject({pid}) failed "
                    f"(Windows error {self._get_last_error()})"
                )
        finally:
            kernel32.CloseHandle(process)


_job_lock = threading.Lock()
_shared_job: KillOnCloseJob | None = None


def attach_kill_on_close_job(pid: int) -> bool:
    """Make the worker ``pid`` die with the server (Windows only).

    Every worker joins one job shared by the whole server. Returns whether the
    worker was attached. Anywhere but Windows that is ``False`` and nothing
    happens. On Windows any failure (no permission, the server already inside a
    job that forbids nesting) is logged and swallowed: the worker then just lacks
    the safety net, and a failure here must never stop a session from starting.
    """
    if sys.platform != "win32":
        return False
    global _shared_job
    try:
        with _job_lock:
            if _shared_job is None:
                _shared_job = KillOnCloseJob(_load_kernel32(), _last_error)
            job = _shared_job
        job.assign(pid)
    except Exception as exc:  # noqa: BLE001 — never block a session on this
        log.warning(
            "could not put worker %s in a Job Object (%s); it will not be "
            "killed automatically if the server is killed",
            pid,
            exc,
        )
        return False
    return True
