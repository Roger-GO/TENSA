"""Install the Sienna engine's Julia environment (``tensa warm-cache --engine sienna``).

Sienna needs three things on the machine: the Python package
``juliacall``, a Julia executable, and a Julia project folder in which the
Sienna packages are installed. This module installs the third: it copies the
``Project.toml`` and ``Manifest.toml`` the package ships (the exact versions
the engine was verified with) into the project folder and asks Julia to
instantiate and precompile them, which downloads the packages from Julia's
registry and takes several minutes the first time. It then checks that the
engine's Julia module loads there, and writes a stamp that
``environment.sienna_unavailable_reason`` reads.

The last step compiles the engine's own Julia modules (:func:`compile_modules`), which takes
several minutes more and makes the first run of a session take seconds in the place of minutes.
The engine runs without it, so a failure there is told and does not fail the setup.

The stamp holds the SHA-256 of the packaged Manifest, so it says which TENSA
environment was installed in the folder. A TENSA that ships another Manifest
finds the stamp stale and asks for the setup again; a change to the Julia
module alone does not, since the worker includes the module from the package
by its path and nothing about it is installed.

The Julia children run with ``JULIA_LOAD_PATH`` holding the project, the engine's compiled
packages and the standard library only, as the worker's Julia does (``bridge.py``), so the
check does not pass on a package found in the user's default environment.
Paths reach Julia as arguments (``--project=`` and ``ARGS``), never inside the
code string, so no file name needs quoting.

Nothing here imports ``juliacall``, and nothing runs at import time.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from tensa.engines.sienna import compiled, environment

# Written into the project folder when a setup finished.
STAMP = ".tensa-sienna-ready"

# What the first child runs: install every package of the Manifest, then
# precompile them (``JULIA_PKG_PRECOMPILE_AUTO=0`` keeps ``instantiate`` from
# precompiling on its own, so it happens once, in the step that says so).
INSTALL_CODE = "using Pkg; Pkg.instantiate(); Pkg.precompile()"
# What the second runs: include each module named by the arguments, in order
# (the first is TensaSienna, which the other Sienna modules import), and print
# the versions it reports, as one line of JSON. Every module is loaded, the one
# of the pandapower engine's optimisation studies too, so a stamp is never
# written where one of them would fail at its first use.
CHECK_CODE = "foreach(include, ARGS); print(TensaSienna.versions_json())"

# What the last one runs: compile the packages the arguments name, as name=uuid, in order. One
# that fits what is installed is kept, unless the first argument asks for all of them again. A
# package that fails is told, and the ones after it are still tried. Every line it prints that
# begins with "kept" or "made" is for `compile_modules`: a package, and a file made for it.
COMPILE_CODE = """\
for (name, uuid) in split.(ARGS[2:end], '=')
    id = Base.PkgId(Base.UUID(uuid), String(name))
    try
        if ARGS[1] == "keep" && Base.isprecompiled(id)
            println("kept\\t", name)
            continue
        end
        made = Base.compilecache(id)
        made isa Exception && throw(made)
        Base.isprecompiled(id) || error("Julia does not take what it compiled")
        for file in (made isa Tuple ? made : (made,))
            file isa AbstractString && println("made\\t", name, "\\t", file)
        end
    catch err
        println(stderr, name, " could not be compiled: ", first(split(sprint(showerror, err), '\\n')))
    end
end
"""

_JULIA_VERSION_LINE = re.compile(r'^\s*julia_version\s*=\s*"(\d+)\.(\d+)(?:\.\d+)?')
_JULIA_VERSION_OUT = re.compile(r"^julia version (\d+)\.(\d+)\.(\d+)", re.MULTILINE)


def packaged_project() -> Path:
    """The folder of the ``Project.toml`` and ``Manifest.toml`` this package ships."""
    return Path(__file__).resolve().parent / "envs" / "dyn"


def manifest_julia_version(manifest: Path) -> tuple[int, int] | None:
    """The major and minor of the Julia the Manifest was resolved for.

    The version is the ``julia_version = "..."`` line near the top of the
    file; ``None`` when there is none or the file cannot be read.
    """
    try:
        text = manifest.read_text(encoding="utf-8")
    except OSError:
        return None
    for line in text.splitlines()[:20]:
        match = _JULIA_VERSION_LINE.match(line)
        if match is not None:
            return int(match.group(1)), int(match.group(2))
    return None


def julia_version(executable: Path) -> tuple[int, int, int] | None:
    """The version of the Julia at ``executable``, or ``None`` when it cannot be read.

    ``julia --version`` prints ``julia version 1.13.4``; a release candidate
    (``1.11.0-rc1``) or a development build (``1.14.0-DEV.123``) gives its
    three numbers.
    """
    try:
        out = subprocess.run(
            [str(executable), "--version"],
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    match = _JULIA_VERSION_OUT.search(out.stdout or "")
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def stamp_text(manifest: Path) -> str:
    """The one line a stamp holds: the SHA-256 of the Manifest's bytes."""
    return hashlib.sha256(manifest.read_bytes()).hexdigest()


def is_ready(project: Path, manifest: Path) -> bool:
    """Whether the project holds the stamp of a setup run from this Manifest.

    ``manifest`` is the packaged one, not the copy in the project, which Julia
    may rewrite: the question is whether this TENSA's environment was
    installed here.
    """
    try:
        return (project / STAMP).read_text(encoding="utf-8").strip() == stamp_text(manifest)
    except OSError:
        return False


#: About how long the compiling takes, which the setup says before it starts.
_MINUTES = "10 to 20"


class SetupError(Exception):
    """A step of the setup failed; the message is written for the user."""


def _child_environment() -> dict[str, str]:
    """The environment of the Julia children: the caller's, with Julia's own
    precompilation left to the install step, the load path of the worker, and for PythonCall,
    which the compiled modules are loaded beside, this Python and no conda environment."""
    return {
        **os.environ,
        "JULIA_PKG_PRECOMPILE_AUTO": "0",
        "JULIA_LOAD_PATH": compiled.load_path(),
        "JULIA_PYTHONCALL_EXE": sys.executable,
        "JULIA_CONDAPKG_BACKEND": "Null",
    }


def compile_modules(
    *,
    julia: Path,
    project: Path,
    echo: Callable[[str], None],
    run: Callable[..., subprocess.CompletedProcess[str]],
) -> bool:
    """Compile the engine's Julia modules (``compiled.py``) and say whether all of them are.

    Julia writes what it compiles into its own depot, and goes meanwhile through the work of
    ``workload.py``, whose files are in a temporary folder. The stamp in ``project`` says what
    was compiled, and is what a worker goes by. Whatever fails is told through ``echo``.
    """
    from tensa.engines.sienna import workload

    sources = compiled.sources_digest()
    before = compiled.read_stamp(project)
    names = tuple(package.name for package in compiled.PACKAGES)
    started = time.monotonic()
    # A temporary folder on Windows can hold a file a scanner has open; what is left of it is
    # not this setup's failure.
    with tempfile.TemporaryDirectory(
        prefix="tensa-sienna-", ignore_cleanup_errors=True
    ) as temporary:
        folder = Path(temporary)
        scratch = folder / "scratch"
        scratch.mkdir()
        try:
            digest = workload.digest()
            (folder / "workload.json").write_text(
                workload.workload_json(scratch), encoding="utf-8"
            )
            same = before is not None and (before.sources, before.workload) == (sources, digest)
            if same and before is not None and before.packages == names:
                echo("Looking whether the engine's Julia modules are compiled")
            else:
                echo(
                    "Compiling the engine's own Julia modules, so that the first run of an "
                    "analysis in a session takes seconds and not minutes. This takes about "
                    f"{_MINUTES} minutes and nothing is downloaded."
                )
            (project / compiled.STAMP).unlink(missing_ok=True)
            done = run(
                [
                    str(julia),
                    f"--project={project}",
                    "--startup-file=no",
                    "-e",
                    COMPILE_CODE,
                    "keep" if same else "again",
                    *(f"{package.name}={package.uuid}" for package in compiled.PACKAGES),
                ],
                check=False,
                text=True,
                capture_output=True,
                env={
                    **_child_environment(),
                    "TENSA_SIENNA_WORKLOAD": str(folder / "workload.json"),
                    "TENSA_SIENNA_WORKLOAD_REPORT": str(folder / "report.txt"),
                },
            )
            files = _files_of(done.stdout or "", before)
            made = tuple(name for name in names if name in files)
            for line in _left_out(folder / "report.txt"):
                echo(f"  {line}")
            if len(made) < len(names):
                missing = ", ".join(name for name in names if name not in made)
                echo(
                    f"warning: {missing} could not be compiled: {_reason_of(done)} "
                    "Sienna runs without, and the first run of an analysis takes minutes."
                )
            if made:
                compiled.write_stamp(project, compiled.Stamp(sources, digest, made, files))
                _remove_replaced(before, files)
        except Exception as exc:  # noqa: BLE001 - the engine runs without what is made here
            echo(
                f"warning: the engine's Julia modules could not be compiled: {exc}. Sienna runs "
                "without, and the first run of an analysis takes minutes."
            )
            return False
    if made:
        minutes = (time.monotonic() - started) / 60
        megabytes = sum(map(_size, (file for name in made for file in files[name]))) / 1e6
        echo(f"  done in {minutes:.0f} min; the compiled modules take {megabytes:.0f} MB on disk")
    return len(made) == len(names)


def _files_of(printed: str, before: compiled.Stamp | None) -> dict[str, tuple[str, ...]]:
    """The files of every package Julia made or kept, from the lines ``COMPILE_CODE`` prints."""
    files: dict[str, tuple[str, ...]] = {}
    for line in printed.splitlines():
        what, _, rest = line.partition("\t")
        name, _, file = rest.partition("\t")
        if what == "made":
            files[name] = (*files.get(name, ()), file)
        elif what == "kept":
            files[name] = before.files.get(name, ()) if before is not None else ()
    return files


def _remove_replaced(before: compiled.Stamp | None, files: dict[str, tuple[str, ...]]) -> None:
    """Delete what an earlier setup of this project compiled and this one replaced.

    Julia keeps up to ten versions of what it compiles of a package, a few hundred megabytes
    each here. A file a running worker has open stays, which Windows sees to.
    """
    if before is None:
        return
    kept = {file for of_package in files.values() for file in of_package}
    for name in files:
        for file in before.files.get(name, ()):
            path = Path(file)
            if file not in kept and path.parent.name == name:
                with contextlib.suppress(OSError):
                    path.unlink()


def _size(file: str) -> int:
    try:
        return Path(file).stat().st_size
    except OSError:
        return 0


def _left_out(report: Path) -> list[str]:
    """What the replay says of the parts of the work that failed, a sentence each."""
    try:
        lines = report.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    told = [json.loads(line) for line in lines]
    return [
        f"left out: {row['part']} ({row['failure']}); its first run in a session takes longer"
        for row in told
        if row["failure"] is not None
    ]


def _reason_of(done: subprocess.CompletedProcess[str]) -> str:
    """What Julia says of the first package it could not compile."""
    lines = [line for line in (done.stderr or "").splitlines() if "could not be compiled" in line]
    if lines:
        return lines[0].partition("could not be compiled: ")[2].rstrip(".") + "."
    return f"Julia exited with {done.returncode}."


def _version_text(version: tuple[int, ...]) -> str:
    return ".".join(str(part) for part in version)


def setup_sienna(
    *,
    julia: Path | None = None,
    project: Path | None = None,
    allow_julia_mismatch: bool = False,
    compile_image: bool = True,
    echo: Callable[[str], None] = print,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> Path:
    """Install the Sienna Julia environment and return the project folder.

    ``julia`` is the executable to run (default: the one
    ``environment.julia_executable`` finds) and ``project`` the folder to
    install into (default: ``environment.sienna_project``). ``compile_image`` is
    whether :func:`compile_modules` follows. Each step is
    announced through ``echo`` in one plain line before it starts; Julia's own
    output of the install goes straight to the console. A step that fails
    raises ``SetupError``. The stamp is removed before anything is copied and
    written only once every step passed, so a setup that fails half way never
    looks finished.
    """
    if importlib.util.find_spec("juliacall") is None:
        raise SetupError(
            "juliacall is not installed; install TENSA with the sienna extra: "
            'pip install "tensa[sienna]"'
        )
    if julia is None:
        julia = environment.julia_executable()
    if julia is None:
        raise SetupError(
            "Julia was not found. Install it (https://julialang.org/install/) or point "
            "TENSA_JULIA at the julia executable, then run this again."
        )
    if project is None:
        project = environment.sienna_project()

    packaged = packaged_project()
    packaged_manifest = packaged / "Manifest.toml"
    modules = [
        environment.module_path(),
        environment.dynamics_module_path(),
        environment.network_module_path(),
        environment.ops_module_path(),
        environment.powermodels_module_path(),
    ]

    resolved = manifest_julia_version(packaged_manifest)
    resolved_text = _version_text(resolved) if resolved is not None else "an unknown version"
    found = julia_version(julia)
    if found is None:
        echo(
            f"warning: could not read the version of {julia}; going on "
            f"(the Sienna environment was resolved for Julia {resolved_text})"
        )
    elif resolved is not None and found[:2] != resolved:
        if not allow_julia_mismatch:
            raise SetupError(
                f"Julia is {_version_text(found)}, but the Sienna environment was resolved "
                f"for Julia {resolved_text}. Install Julia {resolved_text} (or point "
                "TENSA_JULIA at one), or run again with --allow-julia-mismatch to try anyway."
            )
        echo(
            f"warning: Julia is {_version_text(found)}, but the Sienna environment was "
            f"resolved for Julia {resolved_text}; trying anyway (--allow-julia-mismatch)"
        )
    else:
        echo(f"Using Julia {_version_text(found)} at {julia}")

    echo(f"Copying Project.toml and Manifest.toml into {project}")
    stamp = project / STAMP
    try:
        project.mkdir(parents=True, exist_ok=True)
        stamp.unlink(missing_ok=True)
        shutil.copyfile(packaged / "Project.toml", project / "Project.toml")
        shutil.copyfile(packaged_manifest, project / "Manifest.toml")
    except OSError as exc:
        raise SetupError(f"could not write the project folder {project}: {exc}") from exc

    echo(
        "Installing and precompiling the Sienna packages with Julia. The first time, "
        "this downloads them and takes several minutes; Julia's output follows."
    )
    env = _child_environment()
    try:
        install = run(
            [str(julia), f"--project={project}", "--startup-file=no", "-e", INSTALL_CODE],
            check=False,
            text=True,
            env=env,
        )
    except OSError as exc:
        raise SetupError(f"Julia could not be started: {exc}") from exc
    if install.returncode != 0:
        raise SetupError(
            f"Julia could not install the Sienna packages (exit {install.returncode}); "
            "see its output above."
        )

    echo("Checking that the engine's Julia modules load in the project")
    try:
        check = run(
            [
                str(julia),
                f"--project={project}",
                "--startup-file=no",
                "-e",
                CHECK_CODE,
                *(str(module) for module in modules),
            ],
            check=False,
            text=True,
            capture_output=True,
            env=env,
        )
    except OSError as exc:
        raise SetupError(f"Julia could not be started: {exc}") from exc
    if check.returncode != 0:
        lines = (check.stderr or "").strip().splitlines()
        detail = lines[0] if lines else f"Julia exited with {check.returncode}"
        raise SetupError(f"the engine's Julia module did not load: {detail}")
    lines = (check.stdout or "").strip().splitlines()
    try:
        versions = json.loads(lines[-1]) if lines else None
    except ValueError:
        versions = None
    if not isinstance(versions, dict):
        raise SetupError(
            "the engine's Julia module loaded but did not report its package versions"
        )
    for name, version in versions.items():
        echo(f"  {name} {version}")

    try:
        stamp.write_text(stamp_text(packaged_manifest) + "\n", encoding="utf-8")
    except OSError as exc:
        raise SetupError(f"could not write {stamp}: {exc}") from exc
    if compile_image:
        compile_modules(julia=julia, project=project, echo=echo, run=run)
    echo(f"The Sienna environment is ready in {project}; Sienna can run now.")
    return project
