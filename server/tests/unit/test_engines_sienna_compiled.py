"""The compiled image of the Sienna engine's Julia modules, without Julia.

What is held here: which modules a worker takes from the image and when it goes back to the
files, that nothing is ever compiled in a worker, what the setup asks Julia for, and that the
work done while the image is made is of the kinds a session has. The image itself is held by
``tests/integration/test_sienna_compiled.py``.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tensa.engines.capabilities import engine_capabilities
from tensa.engines.language import kinds
from tensa.engines.sienna import compiled, environment, setup, workload
from tensa.engines.sienna.bridge import JuliaBridge
from tensa.engines.sienna.compiled import PACKAGES, Stamp
from tensa.engines.sienna.dyr_models import DYR_MODELS

pytestmark = pytest.mark.unit

NAMES = tuple(package.name for package in PACKAGES)
SOURCES = "digest of these files"


@pytest.fixture(autouse=True)
def _known_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(compiled, "sources_digest", lambda: SOURCES)


def _stamped(project: Path, *names: str, sources: str = SOURCES) -> Path:
    compiled.write_stamp(project, Stamp(sources, "work", names))
    return project


# --- which modules come from the image --------------------------------------------------------


def test_julia_finds_the_packages_beside_the_project_and_nothing_of_the_user() -> None:
    assert compiled.load_path().split(os.pathsep) == ["@", str(compiled.folder()), "@stdlib"]
    assert {path.name for path in compiled.folder().iterdir() if path.is_dir()} == set(NAMES)


def test_every_module_a_worker_loads_has_a_package(tmp_path: Path) -> None:
    project = _stamped(tmp_path, *NAMES)
    files = [*environment.module_path().parent.glob("*.jl"), environment.powermodels_module_path()]
    assert len(files) == 6
    for file in files:
        package, why = compiled.package_of(file.stem, project)
        assert package is not None and file.stem in package.modules, why
    assert compiled.slow_reason(project) is None


def test_without_a_stamp_or_with_another_one_no_package_is_used(tmp_path: Path) -> None:
    assert compiled.package_of("TensaSienna", tmp_path)[0] is None
    (tmp_path / compiled.STAMP).write_text("not a stamp", encoding="utf-8")
    assert compiled.package_of("TensaSienna", tmp_path)[0] is None
    _stamped(tmp_path, *NAMES, sources="other files")
    package, why = compiled.package_of("TensaSienna", tmp_path)
    assert package is None and "another version or copy of TENSA" in why
    assert "tensa warm-cache --engine sienna" in str(compiled.slow_reason(tmp_path))


def test_a_package_needs_the_one_it_takes_modules_from(tmp_path: Path) -> None:
    _stamped(tmp_path, "TensaCompiledDyn", "TensaCompiledPowerModels")
    assert compiled.package_of("TensaSiennaDyn", tmp_path)[0] is None
    assert compiled.package_of("TensaPowerModels", tmp_path)[0] is not None
    assert compiled.slow_reason(tmp_path) is not None


def test_the_stamp_is_read_as_it_was_written(tmp_path: Path) -> None:
    stamp = Stamp("a", "b", ("One", "Two"), {"One": ("x.ji", "x.dll"), "Two": ()})
    compiled.write_stamp(tmp_path, stamp)
    assert compiled.read_stamp(tmp_path) == stamp


def test_the_digest_follows_what_is_compiled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    file = tmp_path / "a.jl"
    file.write_bytes(b"x = 1\ny = 2\n")
    before = compiled._digest([file])
    file.write_bytes(b"x = 1\r\ny = 2\r\n")
    assert compiled._digest([file]) == before
    file.write_bytes(b"x = 1\ny = 3\n")
    assert compiled._digest([file]) != before


def test_each_package_names_itself_and_what_it_uses_from_the_manifest() -> None:
    manifest = tomllib.loads(
        (setup.packaged_project() / "Manifest.toml").read_text(encoding="utf-8")
    )
    known = {name: rows[0].get("uuid") for name, rows in manifest["deps"].items()}
    known |= {package.name: package.uuid for package in PACKAGES}
    assert len({package.uuid for package in PACKAGES}) == len(PACKAGES)
    for package in PACKAGES:
        folder = compiled.folder() / package.name
        project = tomllib.loads((folder / "Project.toml").read_text(encoding="utf-8"))
        assert project["name"] == package.name
        for name, uuid in project["deps"].items():
            assert known[name] == uuid, (package.name, name)
        assert set(package.needs) <= project["deps"].keys()
        source = (folder / "src" / f"{package.name}.jl").read_text(encoding="utf-8")
        for module in package.modules:
            assert f'"{module}.jl"' in source


def test_get_engines_says_how_to_make_the_first_run_quick(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(environment, "sienna_unavailable_reason", lambda: None)
    monkeypatch.setattr("tensa.engines.capabilities.engine_unavailable_reason", lambda name: None)
    monkeypatch.setattr(environment, "sienna_project", lambda: tmp_path)
    said = engine_capabilities("sienna")["slow_reason"]
    assert said.endswith("tensa warm-cache --engine sienna")
    _stamped(tmp_path, *NAMES)
    assert engine_capabilities("sienna")["slow_reason"] is None


# --- what a worker does with it ---------------------------------------------------------------


class _Julia:
    """The ``Main`` of a Julia that has a compiled image, or one that does not fit."""

    def __init__(self, failure: str | None = None) -> None:
        self.failure = failure
        self.ran: list[str] = []

    def seval(self, code: str) -> Any:
        if code.startswith("isdefined"):
            return False
        self.ran.append(code)
        return ("", self.failure if "Base.require" in code else None)


def _load(julia: _Julia, project: Path, monkeypatch: pytest.MonkeyPatch, module: str) -> None:
    monkeypatch.setattr(environment, "sienna_project", lambda: project)
    JuliaBridge()._load(julia, module, Path(f"/somewhere/{module}.jl"))


def test_a_worker_loads_the_image_and_includes_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    julia = _Julia()
    with caplog.at_level(logging.INFO, logger="tensa.sienna"):
        _load(julia, _stamped(tmp_path, *NAMES), monkeypatch, "TensaSiennaDyn")
    (work,) = julia.ran
    assert "include(" not in work
    assert 'split("TensaCompiledCase")' in work and 'split("TensaSiennaDyn")' in work
    # Julia compiles a package that does not fit when it is asked for it, so it is asked first.
    assert work.index("Base.isprecompiled(id) || error") < work.index("Base.require(id)")
    assert caplog.records == []


def test_a_worker_includes_the_files_where_the_image_does_not_fit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    julia = _Julia("it does not fit this Julia")
    with caplog.at_level(logging.INFO, logger="tensa.sienna"):
        _load(julia, _stamped(tmp_path, *NAMES), monkeypatch, "TensaSienna")
    assert len(julia.ran) == 2 and "TensaSienna.jl" in julia.ran[1]
    (said,) = caplog.messages
    assert "it does not fit this Julia" in said and "takes minutes" in said


def test_a_worker_does_not_ask_for_an_image_that_was_never_made(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    julia = _Julia()
    _load(julia, tmp_path, monkeypatch, "TensaSienna")
    (work,) = julia.ran
    assert "Base.require" not in work and "TensaSienna.jl" in work


# --- what the setup does ----------------------------------------------------------------------

Run = Callable[..., subprocess.CompletedProcess[str]]


def _compile(project: Path, run: Run) -> tuple[bool, list[str]]:
    said: list[str] = []
    made = setup.compile_modules(julia=Path("/julia"), project=project, echo=said.append, run=run)
    return made, said


def _julia(
    seen: list[tuple[list[str], dict[str, Any]]],
    *lines: str,
    stderr: str = "",
    report: str = "",
) -> Run:
    def run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen.append((command, kwargs))
        env = kwargs["env"]
        json.loads(Path(env["TENSA_SIENNA_WORKLOAD"]).read_text(encoding="utf-8"))
        Path(env["TENSA_SIENNA_WORKLOAD_REPORT"]).write_text(report, encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "\n".join(lines), stderr)

    return run


def test_the_same_files_in_another_folder_are_another_image(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Julia takes no image whose files are in another place, however alike they are."""
    monkeypatch.undo()
    compiled.sources_digest.cache_clear()
    here = compiled.sources_digest()
    copy = tmp_path / "compiled"
    shutil.copytree(compiled.folder(), copy)
    monkeypatch.setattr(compiled, "folder", lambda: copy)
    compiled.sources_digest.cache_clear()
    there = compiled.sources_digest()
    compiled.sources_digest.cache_clear()
    assert here != there


def test_the_setup_compiles_every_package_and_stamps_what_was_made(tmp_path: Path) -> None:
    files = {name: tmp_path / "depot" / name / "new.ji" for name in NAMES}
    for file in files.values():
        file.parent.mkdir(parents=True)
        file.write_bytes(b"x" * 1000)
    seen: list[tuple[list[str], dict[str, Any]]] = []
    lines = [f"made\t{name}\t{file}" for name, file in files.items()]
    made, said = _compile(tmp_path, _julia(seen, "noise", *lines))
    assert made
    (command, kwargs) = seen[0]
    assert command[-5:] == ["again", *(f"{p.name}={p.uuid}" for p in PACKAGES)]
    assert kwargs["env"]["JULIA_LOAD_PATH"] == compiled.load_path()
    # The work and its scratch folder are gone with the setup.
    assert not Path(kwargs["env"]["TENSA_SIENNA_WORKLOAD"]).parent.exists()
    assert compiled.slow_reason(tmp_path) is None
    assert "nothing is downloaded" in said[0] and "MB on disk" in said[-1]

    # The next setup keeps what fits, and one that makes a file again removes the one before.
    again = tmp_path / "depot" / NAMES[0] / "newer.ji"
    again.write_bytes(b"y")
    kept = [f"kept\t{name}" for name in NAMES[1:]]
    made, _ = _compile(tmp_path, _julia(seen, f"made\t{NAMES[0]}\t{again}", *kept))
    assert made and seen[1][0][-5] == "keep"
    assert [file.exists() for file in files.values()] == [False, True, True, True]
    stamp = compiled.read_stamp(tmp_path)
    assert stamp is not None and stamp.files[NAMES[1]] == (str(files[NAMES[1]]),)


def test_a_package_that_fails_is_named_and_the_rest_is_used(tmp_path: Path) -> None:
    lines = [f"made\t{name}\t/x/{name}.ji" for name in NAMES if name != "TensaCompiledOps"]
    failure = "TensaCompiledOps could not be compiled: no memory\n"
    report = json.dumps({"part": "the stabilisers", "seconds": 1.0, "failure": "it broke"})
    made, said = _compile(tmp_path, _julia([], *lines, stderr=failure, report=report + "\n"))
    assert not made
    assert any("TensaCompiledOps could not be compiled: no memory." in line for line in said)
    assert any("left out: the stabilisers (it broke)" in line for line in said)
    assert compiled.package_of("TensaSiennaDyn", tmp_path)[0] is not None
    assert compiled.package_of("TensaSiennaOps", tmp_path)[0] is None


def test_a_julia_that_does_not_start_fails_nothing(tmp_path: Path) -> None:
    def run(*_: Any, **__: Any) -> subprocess.CompletedProcess[str]:
        raise PermissionError("access denied")

    _stamped(tmp_path, *NAMES)
    made, said = _compile(tmp_path, run)
    assert not made and "access denied" in said[-1] and "takes minutes" in said[-1]
    # What was there may be half replaced, so nothing says that it is good.
    assert compiled.read_stamp(tmp_path) is None


# --- the work that is done meanwhile ----------------------------------------------------------


@pytest.fixture(scope="module")
def parts() -> list[workload.Part]:
    return workload.parts(Path("scratch"))


def test_the_work_calls_functions_the_modules_have(parts: list[workload.Part]) -> None:
    sources = {
        file.stem: file.read_text(encoding="utf-8")
        for file in (
            *environment.module_path().parent.glob("*.jl"),
            environment.powermodels_module_path(),
        )
    }
    modules_of = {p.name: {m for q in (p.name, *p.needs) for m in _modules(q)} for p in PACKAGES}
    assert {part.package for part in parts} == set(NAMES)
    for part in parts:
        assert part.calls
        for call in part.calls:
            assert call["module"] in modules_of[part.package], part.name
            defined = rf"^(function )?{re.escape(call['function'])}\("
            assert re.search(defined, sources[call["module"]], re.MULTILINE), call["function"]
    assert json.loads(workload.workload_json(Path("scratch")))


def _modules(name: str) -> tuple[str, ...]:
    return next(package.modules for package in PACKAGES if package.name == name)


def test_every_kind_of_work_of_a_bridge_is_among_it(parts: list[workload.Part]) -> None:
    source = Path(__file__).parents[2] / "src/tensa/engines/sienna/bridge.py"
    known = set(re.findall(r'_call\(\s*"([\w!]+)"', source.read_text("utf-8")))
    done = {call["function"] for part in parts for call in part.calls}
    # Nothing of TENSA calls this one.
    assert known - done == {"apply_series!"}


def test_every_dynamic_model_sienna_has_is_among_it() -> None:
    devices = [
        device
        for _, units in workload.networks_of_units()
        for device in workload.dynamic_network(units).devices
    ]
    used = {device.kind for device in devices}
    machines = {
        kind for kind in DYR_MODELS if {"machine", "avr", "prime_mover", "pss"} & kinds()[kind]["sienna"].keys()
    }  # fmt: skip
    assert machines <= used
    # A parameter without a value has the model left out of the System, and it is not compiled.
    base = {"u", "Sn", "Vn", "fn", "Tn"}
    for device in devices:
        named = {
            name
            for name, spec in kinds()[device.kind]["params"].items()
            if spec["type"] == "number" and name not in base
        }
        assert named <= device.params.keys() | device.refs.keys(), device.kind


def test_the_studies_of_powermodels_are_those_of_the_routine() -> None:
    opf_aims = pytest.importorskip("tensa.engines.pandapower.routines.opf_aims")
    assert set(workload.AIMS) == set(opf_aims._AIMS)
    assert set(workload.FORMULATIONS) == set(opf_aims._FORMULATIONS)


def test_the_digest_of_the_work_is_the_same_wherever_it_is_done(tmp_path: Path) -> None:
    assert workload.digest() == workload.digest()
    assert workload.workload_json(tmp_path) != workload.workload_json(Path("scratch"))
