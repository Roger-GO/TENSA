"""Unit tests for the worker-side hygiene helpers in ``tensa.core.worker``:
the path test behind the ``sys.audit`` hook, SIGINT handling and ``faulthandler``.
"""

from __future__ import annotations

import faulthandler
import mimetypes
import os
import signal
import subprocess
import sys
import tempfile
import textwrap
import threading
import zoneinfo
from pathlib import Path
from typing import Any

import pytest

from tensa.core import worker
from tests._crash import NO_CORE_DUMP_CODE

# ---- the open() audit hook's path test --------------------------------------


def _root(path: Path) -> str:
    return worker._normalized_path(str(path))


def _verdict(
    path: Any, workspace: Path, interpreter_roots: tuple[str, ...] = ()
) -> str | None:
    return worker._out_of_workspace_open(path, _root(workspace), interpreter_roots)


@pytest.fixture
def layout(tmp_path: Path) -> dict[str, Path]:
    """``cases`` is the workspace; ``cases2`` shares its name as a prefix."""
    dirs = {name: tmp_path / name for name in ("cases", "cases2", "venv", "venv2", "other")}
    for path in dirs.values():
        path.mkdir()
    return dirs


def test_a_file_inside_the_workspace_is_fine(layout: dict[str, Path]) -> None:
    assert _verdict(layout["cases"] / "ieee14.raw", layout["cases"]) is None
    assert _verdict(layout["cases"] / "deep" / "er" / "x.dat", layout["cases"]) is None
    assert _verdict(layout["cases"], layout["cases"]) is None


def test_a_sibling_that_shares_the_workspace_name_as_a_prefix_is_outside(
    layout: dict[str, Path],
) -> None:
    """``startswith`` called ``cases2`` part of ``cases``."""
    target = layout["cases2"] / "secret.dat"
    assert _verdict(target, layout["cases"]) == os.path.realpath(target)


def test_dot_dot_out_of_the_workspace_is_outside(layout: dict[str, Path]) -> None:
    target = layout["cases"] / ".." / "other" / "x.dat"
    assert _verdict(target, layout["cases"]) == os.path.realpath(target)


@pytest.mark.skipif(sys.platform == "win32", reason="creating symlinks needs privileges there")
def test_a_symlink_that_leaves_the_workspace_is_outside(layout: dict[str, Path]) -> None:
    secret = layout["other"] / "secret.dat"
    secret.write_text("x", encoding="utf-8")
    link = layout["cases"] / "innocent.dat"
    link.symlink_to(secret)
    assert _verdict(link, layout["cases"]) == os.path.realpath(secret)


def test_case_differences_do_not_matter_where_the_platform_ignores_case(
    layout: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os.path, "normcase", str.lower)
    opened = Path(str(layout["cases"] / "X.RAW").upper())
    assert _verdict(opened, layout["cases"]) is None


def test_is_within_compares_whole_components_of_normalized_paths(
    layout: dict[str, Path],
) -> None:
    root = _root(layout["cases"])
    assert worker._is_within(_root(layout["cases"] / "x"), root) is True
    assert worker._is_within(_root(layout["cases2"]), root) is False
    assert worker._is_within(root, root) is True
    assert worker._is_within(_root(layout["other"]), _root(Path(layout["other"].anchor))) is True
    assert worker._is_within("relative/x", root) is False


@pytest.mark.skipif(sys.platform != "win32", reason="drive letters exist only on Windows")
def test_a_path_on_another_drive_is_not_inside(layout: dict[str, Path]) -> None:
    here = _root(layout["cases"])
    other_drive = "z:" if not here.lower().startswith("z:") else "y:"
    assert worker._is_within(other_drive + "\\cases\\x", here) is False


def test_the_interpreters_own_tree_is_fine_but_not_its_neighbours(
    layout: dict[str, Path],
) -> None:
    roots = (_root(layout["venv"]),)
    assert _verdict(layout["venv"] / "lib" / "andes" / "data.json", layout["cases"], roots) is None
    target = layout["venv2"] / "data.json"
    assert _verdict(target, layout["cases"], roots) == os.path.realpath(target)


def test_python_code_is_never_worth_a_warning(layout: dict[str, Path]) -> None:
    for name in ("mod.py", "mod.pyc", "ext.so", "ext.pyd", "x.pth"):
        assert _verdict(layout["other"] / name, layout["cases"]) is None
    assert _verdict(layout["other"] / "mod.json", layout["cases"]) is not None


def test_an_fd_or_a_non_path_is_ignored(layout: dict[str, Path]) -> None:
    assert _verdict(3, layout["cases"]) is None
    assert _verdict(None, layout["cases"]) is None
    assert _verdict(1.5, layout["cases"]) is None


def test_a_bytes_path_is_checked_like_a_str_path(layout: dict[str, Path]) -> None:
    target = layout["other"] / "x.dat"
    assert _verdict(os.fsencode(target), layout["cases"]) == os.path.realpath(target)
    assert _verdict(os.fsencode(layout["cases"] / "x.dat"), layout["cases"]) is None


def test_a_path_that_cannot_be_resolved_is_ignored(layout: dict[str, Path]) -> None:
    assert _verdict("bad\0path", layout["cases"]) is None
    assert _verdict(b"bad\0path", layout["cases"]) is None
    assert _verdict(layout["other"] / "bad\0path", layout["cases"]) is None


def test_a_nul_is_refused_before_resolving_the_path(
    layout: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows' ``realpath`` keeps an embedded NUL where POSIX raises, so the
    check cannot rely on the platform to reject it."""

    def keep_the_nul(path: str) -> str:
        return path

    monkeypatch.setattr(os.path, "realpath", keep_the_nul)
    assert _verdict("bad\0path", layout["cases"]) is None
    assert _verdict(layout["other"] / "ok.dat", layout["cases"]) is not None


def test_the_interpreter_roots_cover_this_interpreter() -> None:
    import sysconfig

    roots = worker._interpreter_roots()
    prefix = worker._normalized_path(sys.prefix)
    assert any(worker._is_within(prefix, root) for root in roots)
    purelib = worker._normalized_path(sysconfig.get_paths()["purelib"])
    assert any(worker._is_within(purelib, root) for root in roots)
    assert roots == tuple(sorted(set(roots)))


def test_a_filesystem_root_is_never_a_trusted_root(monkeypatch: pytest.MonkeyPatch) -> None:
    anchor = Path(sys.prefix).anchor
    monkeypatch.setattr(sys, "prefix", anchor)
    monkeypatch.setattr(sys, "exec_prefix", anchor)
    monkeypatch.setattr(sys, "base_prefix", anchor)
    monkeypatch.setattr(sys, "base_exec_prefix", anchor)
    roots = worker._interpreter_roots()
    assert worker._normalized_path(anchor) not in roots
    assert all(os.path.dirname(r) != r for r in roots)


def test_the_installed_hook_logs_only_opens_outside_the_workspace(
    layout: dict[str, Path], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Wire the real installer to a captured hook (a real one cannot be removed)."""
    hooks: list[Any] = []
    monkeypatch.setattr(sys, "addaudithook", hooks.append)
    caplog.set_level("WARNING", logger="tensa.worker.audit")

    worker._install_strict_fs_audit_hook(None)
    assert hooks == []

    worker._install_strict_fs_audit_hook(str(layout["cases"]))
    assert len(hooks) == 1
    hook = hooks[0]

    hook("open", (str(layout["cases"] / "ieee14.raw"), "r", 0))
    hook("open", (str(layout["cases2"] / "stolen.dat"), "r", 0))
    hook("socket.connect", (str(layout["cases2"] / "ignored.dat"),))
    hook("open", ())

    messages = [r.getMessage() for r in caplog.records]
    assert len(messages) == 1
    assert "stolen.dat" in messages[0]


# ---- opens the worker makes by design ---------------------------------------


def _routine(
    path: Path | str,
    made: set[str] | None = None,
    directories: tuple[str, ...] = (),
    trees: tuple[str, ...] = (),
) -> bool:
    return worker._is_routine_open(
        os.path.realpath(path),
        worker._routine_files(*directories),
        set() if made is None else made,
        tuple(worker._normalized_path(tree) for tree in trees),
    )


def test_the_null_device_and_the_system_mime_maps_are_routine_opens(
    layout: dict[str, Path],
) -> None:
    """``dill`` opens the null device when it is imported and ``mimetypes`` reads the
    system's maps when ``openpyxl`` first asks for a type: about a hundred warnings a run."""
    assert _routine(os.devnull)
    assert _routine(mimetypes.knownfiles[0])
    assert not _routine(layout["other"] / "x.dat")
    # A file named like a map is not one: the list holds whole paths.
    assert not _routine(layout["other"] / Path(mimetypes.knownfiles[0]).name)


def test_the_temporary_directory_itself_is_a_routine_open_and_what_is_in_it_is_not(
    layout: dict[str, Path],
) -> None:
    """``NamedTemporaryFile`` opens the directory it makes its file in, on every platform."""
    temp = str(layout["other"])
    assert _routine(layout["other"], directories=(temp,))
    assert not _routine(layout["other"], directories=())
    assert not _routine(layout["other"] / "x.dat", directories=(temp,))


def test_what_this_process_made_through_tempfile_is_routine_with_everything_in_it(
    layout: dict[str, Path],
) -> None:
    """xlsxwriter saves a workbook from files it makes in the temporary directory and a
    report is written into a directory made for it: 66 warnings for one saved case."""
    made: set[str] = set()
    worker._remember_temp_path(made, layout["other"] / "scratch")
    worker._remember_temp_path(made, os.fsencode(layout["other"] / "tmpab12cd34"))

    assert _routine(layout["other"] / "scratch", made)
    assert _routine(layout["other"] / "scratch" / "report.txt", made)
    assert _routine(layout["other"] / "scratch" / "deep" / "er.txt", made)
    assert _routine(layout["other"] / "tmpab12cd34", made)
    # Only what was made: a neighbour, a name that merely starts alike, a parent, and a file
    # another process left in the same directory are strays.
    assert not _routine(layout["other"] / "scratch2" / "x.txt", made)
    assert not _routine(layout["other"] / "tmpab12cd35", made)
    assert not _routine(layout["other"] / "x.dat", made)
    assert not _routine(layout["other"], made)
    assert not _routine(layout["cases2"] / "scratch" / "x.txt", made)


def test_remembering_a_temporary_path_never_raises_and_stays_bounded(
    layout: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An exception from an audit hook comes out of the call it audits, so a path the hook
    cannot read must not break ``tempfile.mkstemp``."""
    made: set[str] = set()
    for odd in (None, 3, 1.5, "bad\0path", b"bad\0path"):
        worker._remember_temp_path(made, odd)
    assert made == set()

    monkeypatch.setattr(worker, "_MAX_REMEMBERED_TEMP_PATHS", 3)
    for number in range(8):
        worker._remember_temp_path(made, layout["other"] / f"t{number}")
    assert 1 <= len(made) <= 3
    # The newest is always remembered, whatever was dropped to make room.
    assert _routine(layout["other"] / "t7" / "x", made)


def test_a_nul_is_not_remembered_where_realpath_accepts_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On Windows ``realpath`` returns a path with a NUL unchanged instead of raising, so the
    refusal has to be the function's own: the test failed there, and only there."""
    monkeypatch.setattr(worker, "_normalized_path", lambda path: path)
    made: set[str] = set()
    for odd in ("bad\0path", b"bad\0path", Path("a") / "b\0c"):
        worker._remember_temp_path(made, odd)
    assert made == set()
    worker._remember_temp_path(made, "fine")
    assert made == {"fine"}


def _install_with_captured_hook(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Run the real installer against a stand-in for ``sys.addaudithook`` (a real hook
    cannot be removed)."""
    hooks: list[Any] = []
    monkeypatch.setattr(sys, "addaudithook", hooks.append)
    worker._install_strict_fs_audit_hook(str(workspace))
    (hook,) = hooks
    return hook


def test_the_hook_logs_a_routine_open_at_debug_and_a_stray_as_a_warning(
    layout: dict[str, Path], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    hook = _install_with_captured_hook(layout["cases"], monkeypatch)
    caplog.set_level("DEBUG", logger="tensa.worker.audit")
    scratch = layout["other"] / "scratch"

    # ``tempfile`` announces what it makes before it opens it.
    hook("tempfile.mkdtemp", (str(scratch),))
    for opened in (
        os.devnull,
        mimetypes.knownfiles[0],
        scratch / "report.txt",
        layout["cases"] / "ieee14.raw",
    ):
        hook("open", (str(opened), "r", 0))
    hook("open", (str(layout["other"] / "stolen.dat"), "r", 0))
    hook("open", (str(layout["cases2"] / "secret.dat"), "r", 0))
    hook("tempfile.mkstemp", ())  # an event with no argument is ignored

    seen = [(r.levelname, r.getMessage()) for r in caplog.records]
    debug = [text for level, text in seen if level == "DEBUG"]
    warnings = [text for level, text in seen if level == "WARNING"]
    # Three routine opens, nothing for the one inside the workspace, and two strays.
    assert len(debug) == 3
    assert len(warnings) == 2
    assert "stolen.dat" in warnings[0] and "secret.dat" in warnings[1]
    assert all(text.startswith("strict-fs: out-of-workspace open:") for text in warnings)


def test_the_hook_asks_for_the_temporary_directory_before_it_goes_in(
    layout: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The standard library finds that directory by creating a file in it, an open the hook
    would report and ``tempfile`` does not announce, so it must have been asked for already."""
    order: list[str] = []
    monkeypatch.setattr(
        tempfile, "gettempdir", lambda: order.append("tempdir") or str(layout["other"])
    )
    monkeypatch.setattr(sys, "addaudithook", lambda _hook: order.append("hook"))

    worker._install_strict_fs_audit_hook(str(layout["cases"]))

    assert order == ["tempdir", "hook"]


def test_a_missing_temporary_directory_does_not_keep_the_hook_out(
    layout: dict[str, Path], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def no_directory() -> str:
        raise FileNotFoundError("No usable temporary directory found")

    monkeypatch.setattr(tempfile, "gettempdir", no_directory)
    hook = _install_with_captured_hook(layout["cases"], monkeypatch)
    caplog.set_level("DEBUG", logger="tensa.worker.audit")

    hook("open", (str(layout["other"] / "x.dat"), "r", 0))
    hook("open", (os.devnull, "r", 0))
    assert [r.levelname for r in caplog.records] == ["WARNING", "DEBUG"]


def test_the_time_zone_database_is_routine_wherever_the_interpreter_keeps_its_own_tree(
    layout: dict[str, Path], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """``dateutil`` reads ``/usr/share/zoneinfo/UTC`` when ``pandas`` is imported. Under a
    Python the distribution packages that is inside the interpreter's tree and was quiet; under
    a hosted toolcache Python it was a warning from every worker, which failed CI on Linux."""
    database = layout["other"] / "zoneinfo"
    (database / "Etc").mkdir(parents=True)
    (database / "Etc" / "UTC").write_bytes(b"TZif")
    monkeypatch.setattr(zoneinfo, "TZPATH", (str(database),))
    monkeypatch.setattr(worker, "_matplotlib_folders", lambda: ())
    assert worker._routine_trees() == (_root(database),)
    assert _routine(database / "Etc" / "UTC", trees=worker._routine_trees())
    assert not _routine(layout["other"] / "x.dat", trees=worker._routine_trees())
    # A directory that merely starts alike is not in it.
    assert not _routine(layout["other"] / "zoneinfo2" / "UTC", trees=worker._routine_trees())

    monkeypatch.setattr(worker, "_interpreter_roots", lambda: ())
    hook = _install_with_captured_hook(layout["cases"], monkeypatch)
    caplog.set_level("DEBUG", logger="tensa.worker.audit")
    hook("open", (str(database / "Etc" / "UTC"), "rb", 0))
    hook("open", (str(layout["other"] / "stolen.dat"), "r", 0))
    assert [r.levelname for r in caplog.records] == ["DEBUG", "WARNING"]


def test_a_system_with_no_time_zone_database_has_no_routine_tree(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Windows has none (``zoneinfo.TZPATH`` is empty there, and ``tzdata`` is in site-packages)."""
    monkeypatch.setattr(zoneinfo, "TZPATH", ())
    monkeypatch.setattr(worker, "_matplotlib_folders", lambda: ())
    assert worker._routine_trees() == ()


def test_the_font_list_of_matplotlib_is_a_routine_open_where_it_keeps_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """pandapower and VeraGrid import matplotlib, which reads the list and writes it the first
    time. The folder is where the library itself says it is."""
    monkeypatch.setattr(zoneinfo, "TZPATH", ())
    matplotlib = pytest.importorskip("matplotlib")
    chosen = worker._normalized_path(matplotlib.get_cachedir())
    assert any(
        chosen == tree or chosen.startswith(tree + os.sep) for tree in worker._routine_trees()
    )
    monkeypatch.setenv("MPLCONFIGDIR", str(tmp_path / "mpl"))
    assert worker._routine_trees() == (worker._normalized_path(str(tmp_path / "mpl")),)


def test_the_local_time_zone_file_is_a_routine_open_on_posix() -> None:
    if os.name == "nt":
        assert worker._normalized_path("/etc/localtime") not in worker._routine_files()
    else:
        assert worker._normalized_path("/etc/localtime") in worker._routine_files()


def test_the_stat_file_of_the_owner_markers_pid_is_a_routine_open_on_linux() -> None:
    """Writing the owner marker of a scratch folder reads ``/proc/<pid>/stat`` on Linux for
    the start time of the pid it names. A Sienna state writes one on every load, so every
    Sienna worker warned of it and failed its hygiene test on Linux only."""
    on_linux = worker._owner_marker_files(2648, platform="linux")
    assert on_linux == ("/proc/2648/stat",)
    assert _routine("/proc/2648/stat", directories=on_linux)
    # Handed no owner pid, the marker names the worker itself, and so does the rule.
    assert worker._owner_marker_files(None, platform="linux") == (f"/proc/{os.getpid()}/stat",)
    # Only that file of only that pid: the rest of ``/proc`` and the rest of the system are not.
    for stray in (
        "/proc/2648/environ",
        "/proc/2648/mem",
        "/proc/2648",
        "/proc/2649/stat",
        "/proc/self/stat",
        "/proc/26480/stat",
        "/etc/passwd",
    ):
        assert not _routine(stray, directories=on_linux), stray
    # Windows asks the kernel and macOS records no start time: no file is read there.
    assert worker._owner_marker_files(2648, platform="win32") == ()
    assert worker._owner_marker_files(2648, platform="darwin") == ()


def test_the_hook_takes_the_owner_pid_it_is_handed(
    layout: dict[str, Path], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The installer counts the marker's file routine for the pid the worker was handed, and
    warns of another file of that process. Run as on Linux on every platform."""
    as_on_linux = worker._owner_marker_files
    monkeypatch.setattr(
        worker, "_owner_marker_files", lambda pid: as_on_linux(pid, platform="linux")
    )
    hooks: list[Any] = []
    monkeypatch.setattr(sys, "addaudithook", hooks.append)
    worker._install_strict_fs_audit_hook(str(layout["cases"]), "sienna", 2648)
    (hook,) = hooks
    caplog.set_level("DEBUG", logger="tensa.worker.audit")
    hook("open", ("/proc/2648/stat", "r", 0))
    hook("open", ("/proc/2648/environ", "r", 0))
    hook("open", (f"/proc/{os.getpid()}/stat", "r", 0))
    assert [r.levelname for r in caplog.records] == ["DEBUG", "WARNING", "WARNING"]


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="only Linux reads /proc for it")
def test_a_real_hook_is_quiet_when_a_worker_writes_its_owner_marker_on_linux(
    tmp_path: Path,
) -> None:
    """In a fresh interpreter with the real hook, ``write_owner_marker`` reads the owner's
    ``stat`` and prints nothing; a read of its ``environ`` still warns."""
    workspace = tmp_path / "ws"
    (workspace / ".sessions" / "s1").mkdir(parents=True)
    code = textwrap.dedent(
        """
        import os, sys
        from pathlib import Path
        from tensa.core import worker
        from tensa.core.session_dirs import read_owner_marker, write_owner_marker

        owner = os.getppid()
        worker._install_strict_fs_audit_hook(sys.argv[1], "andes", owner)
        root = Path(sys.argv[1]) / ".sessions" / "s1"
        write_owner_marker(root, owner)
        assert read_owner_marker(root).start is not None
        open(f"/proc/{owner}/environ", "rb").close()
        """
    )
    done = subprocess.run(
        [sys.executable, "-c", code, str(workspace)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    lines = [line for line in done.stderr.splitlines() if "strict-fs" in line]
    assert len(lines) == 1, lines
    assert lines[0].endswith("/environ")


def test_what_tensa_ships_is_read_by_its_worker_without_a_warning_even_from_a_checkout(
    layout: dict[str, Path],
) -> None:
    """The worker reads the example catalog (the bundle of an edited case names the cases whose
    notice it carries). In a checkout installed for development it sits outside site-packages,
    where the hook warned of it: the example of worker hygiene failed in CI and here."""
    import tensa

    catalog = Path(tensa.__file__).resolve().parent / "examples" / "catalog.json"
    assert catalog.is_file()
    assert _verdict(catalog, layout["cases"], worker._interpreter_roots()) is None
    # A file of the same name anywhere else is a stray.
    stray = layout["other"] / "catalog.json"
    assert _verdict(stray, layout["cases"], worker._interpreter_roots()) is not None


def test_a_real_worker_hook_is_quiet_about_what_the_libraries_open_and_says_what_else_is(
    tmp_path: Path,
) -> None:
    """In a fresh interpreter with the real hook: the null device, the MIME maps, the search
    for a temporary directory, a file and a directory made through ``tempfile`` and read
    again are what ``dill``, ``openpyxl``, ``tempfile`` and xlsxwriter do, and the only line
    the process prints is the one for the file that is none of them."""
    pytest.importorskip("dill")
    workspace = tmp_path / "ws"
    workspace.mkdir()
    stray = tmp_path / "stray.dat"
    stray.write_text("x", encoding="utf-8")
    code = textwrap.dedent(
        """
        import os, sys, tempfile
        from pathlib import Path
        from tensa.core import worker

        worker._install_strict_fs_audit_hook(sys.argv[1])
        tempfile.gettempdir()
        import mimetypes
        mimetypes.init()
        import dill
        fd, name = tempfile.mkstemp()
        os.close(fd)
        Path(name).read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "report.txt").write_text("x", encoding="utf-8")
            (Path(td) / "report.txt").read_text(encoding="utf-8")
        with tempfile.NamedTemporaryFile() as handle:
            handle.write(b"x")  # this opens the temporary directory itself
        with tempfile.NamedTemporaryFile(delete=False) as handle:
            pass
        Path(handle.name).read_text(encoding="utf-8")
        os.unlink(handle.name)
        os.unlink(name)
        Path(sys.argv[2]).read_text(encoding="utf-8")
        """
    )
    done = subprocess.run(
        [sys.executable, "-c", code, str(workspace), str(stray)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    lines = [line for line in done.stderr.splitlines() if "strict-fs" in line]
    assert lines == [f"strict-fs: out-of-workspace open: {os.path.realpath(stray)}"]


# ---- SIGINT -----------------------------------------------------------------


@pytest.fixture
def restore_sigint() -> Any:
    previous = signal.getsignal(signal.SIGINT)
    yield
    signal.signal(signal.SIGINT, previous)


def test_ctrl_c_is_ignored(restore_sigint: None) -> None:
    signal.signal(signal.SIGINT, signal.default_int_handler)
    worker._ignore_sigint()
    assert signal.getsignal(signal.SIGINT) == signal.SIG_IGN


def test_ignoring_ctrl_c_off_the_main_thread_is_harmless(restore_sigint: None) -> None:
    """``signal.signal`` raises ``ValueError`` outside the main thread."""
    errors: list[BaseException] = []

    def run() -> None:
        try:
            worker._ignore_sigint()
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    thread.join()
    assert errors == []


# ---- faulthandler -----------------------------------------------------------


@pytest.fixture
def fault_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Stand-ins for ``faulthandler``, so no test changes what the interpreter's
    crash handler does. Starts as if none were installed."""
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(faulthandler, "is_enabled", lambda: False)
    monkeypatch.setattr(faulthandler, "enable", lambda **kw: calls.append(kw))
    return calls


def test_the_worker_asks_for_the_stacks_of_every_thread(
    fault_calls: list[dict[str, Any]],
) -> None:
    worker._enable_faulthandler()
    assert fault_calls == [{"all_threads": True}]


def test_a_handler_that_is_already_installed_is_left_alone(
    fault_calls: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """pytest installs its own, and a test may run the worker in its process."""
    monkeypatch.setattr(faulthandler, "is_enabled", lambda: True)
    worker._enable_faulthandler()
    assert fault_calls == []


@pytest.mark.parametrize(
    "error",
    [RuntimeError("sys.stderr is None"), ValueError("closed"), OSError("no fileno")],
)
def test_a_worker_with_no_usable_stderr_runs_without_it(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def refuse(**kwargs: Any) -> None:
        raise error

    monkeypatch.setattr(faulthandler, "is_enabled", lambda: False)
    monkeypatch.setattr(faulthandler, "enable", refuse)
    worker._enable_faulthandler()  # does not raise


@pytest.mark.skipif(sys.platform == "win32", reason="os.kill cannot deliver SIGSEGV on Windows")
def test_a_native_crash_prints_the_python_stack() -> None:
    """A real process killed the way a crashing C extension dies: without the
    handler the interpreter says nothing at all."""
    code = (
        "import os, signal\n"
        "from tensa.core import worker\n"
        # The signal is real: without this its core dump would be filed as a
        # crash report on the machine that runs the suite.
        f"{NO_CORE_DUMP_CODE}"
        "worker._enable_faulthandler()\n"
        "os.kill(os.getpid(), signal.SIGSEGV)\n"
    )
    env = {k: v for k, v in os.environ.items() if k != "PYTHONFAULTHANDLER"}
    proc = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert proc.returncode == -signal.SIGSEGV
    assert "Fatal Python error: Segmentation fault" in proc.stderr
    assert "most recent call first" in proc.stderr
