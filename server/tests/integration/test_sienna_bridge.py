"""Integration tests for the Sienna bridge against the real Julia runtime.

Starting Julia takes over a minute, so one module-scoped bridge serves every
test. Skipped when the environment check finds a reason Julia cannot start.
The dynamics tests run against the packaged ``TensaSiennaDyn.jl``.
"""

from __future__ import annotations

import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy
import pytest
import yaml

from tensa.core.errors import CaseLoadError, SiennaError
from tensa.core.examples import _andes_cases_dir
from tensa.core.messages import PathScrubber
from tensa.engines.language.plain import plain_document
from tensa.engines.open_file import read_case_file
from tensa.engines.sienna import environment
from tensa.engines.sienna.bridge import JuliaBridge
from tensa.engines.sienna.case_builder import build_session, document_json

pytestmark = [
    pytest.mark.integration,
    pytest.mark.sienna,
    pytest.mark.skipif(
        environment.sienna_unavailable_reason() is not None,
        reason="Sienna's Julia runtime is not available",
    ),
]


def _built(bridge: JuliaBridge, scratch: Path, *files: Path) -> object:
    """The Julia session of the case in ``files``: a case file and its dynamic data files."""
    document = plain_document(read_case_file(files[0], files[1:]).held.document)
    session, _said = build_session(bridge, document, scratch)
    return session


@pytest.fixture(scope="module")
def bridge() -> JuliaBridge:
    started = JuliaBridge(scrub=PathScrubber(_andes_cases_dir()))
    started.start()
    return started


@pytest.fixture(scope="module")
def kundur_raw() -> Path:
    return _andes_cases_dir() / "kundur" / "kundur.raw"


@pytest.fixture(scope="module")
def session(
    bridge: JuliaBridge, kundur_raw: Path, tmp_path_factory: pytest.TempPathFactory
) -> object:
    scratch = tmp_path_factory.mktemp("sienna-scratch")
    return _built(bridge, scratch, kundur_raw)


def test_versions_names_julia_and_the_sienna_packages(bridge: JuliaBridge) -> None:
    versions = bridge.versions()
    for name in (
        "julia",
        "PowerSystems",
        "PowerFlows",
        "PowerNetworkMatrices",
        "PowerSimulationsDynamics",
    ):
        assert versions[name], name


def test_the_models_refused_without_julia_are_those_sienna_cannot_simulate(
    bridge: JuliaBridge,
) -> None:
    """``DYR_MODELS`` against the mapping file of the installed PowerSystems, less what the
    installed PowerSimulationsDynamics has no method to initialise."""
    from juliacall import Main  # type: ignore[import-untyped]

    from tensa.engines.sienna.dyr_models import DYR_MODELS

    bridge.start_dynamics()
    path = str(Main.seval("Main.TensaSienna.PSY.PSSE_DYR_MAPPING_FILE"))
    mapping = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    named = {
        model
        for part in ("generator_mapping", "inverter_mapping", "additional_mapping")
        for model in mapping[part][0]
    }
    steps = {
        "AVR": "initialize_avr!",
        "TurbineGov": "initialize_tg!",
        "PSS": "initialize_pss!",
        "Machine": "initialize_mach_shaft!",
    }
    unsimulated = {
        model
        for model, parts in mapping["generator_mapping"][0].items()
        for part, kind in parts.items()
        if part in steps
        and not Main.seval(
            # By the type's own name, since some names of the mapping are aliases.
            f'let name = nameof(getfield(Main.TensaSienna.PSY, Symbol("{kind}")));'
            ' any(m -> occursin(Regex("(?<![A-Za-z0-9])$(name)(?![A-Za-z0-9])"), string(m.sig)),'
            f' methods(getfield(Main.TensaSiennaDyn.PSID, Symbol("{steps[part]}")))) end'
        )
    }
    assert set(Main.seval("collect(Main.TensaSienna.UNSIMULATED)")) == unsimulated
    assert named - unsimulated == DYR_MODELS


def test_report_topology_and_pflow_parse(bridge: JuliaBridge, session: object) -> None:
    report = bridge.report(session)
    assert report["unsupported"] == []
    assert all(note.keys() == {"level", "text"} for note in report["notes"])
    topology = bridge.topology(session)
    assert len(topology["buses"]) == 10
    assert len(topology["branches"]) == 15
    pflow = bridge.pflow(session)
    assert pflow["converged"] is True
    assert len(pflow["buses"]) == 10


def test_pflow_with_tolerance_and_limit_reports_them(bridge: JuliaBridge, session: object) -> None:
    pflow = bridge.pflow(session, tolerance=1e-10, max_iterations=20)
    assert pflow["converged"] is True
    assert pflow["tolerance"] == 1e-10
    assert pflow["max_iterations"] == 20


def test_a_document_that_is_no_case_raises_sienna_error_with_no_path(
    bridge: JuliaBridge, tmp_path: Path
) -> None:
    """Python reads the files, so what Julia can be handed that is wrong is a document."""
    with pytest.raises(SiennaError) as caught:
        bridge.build_case("this is not a case", "{}", tmp_path, "leave_out")
    message = str(caught.value)
    assert message
    assert tmp_path.name not in message and not re.search(r"[A-Za-z]:[\\/]|/(?:home|tmp)/", message)


def test_what_is_beside_a_matpower_case_never_reaches_julia(
    kundur_raw: Path, tmp_path: Path
) -> None:
    case = tmp_path / "case.m"
    case.write_text("function mpc = case\n")
    with pytest.raises(CaseLoadError, match=r"goes with a PSS/E \.raw file only"):
        read_case_file(case, [kundur_raw.with_name("kundur_full.dyr")])


def test_no_session_is_a_type_error_with_no_path(bridge: JuliaBridge) -> None:
    with pytest.raises(TypeError) as caught:
        bridge.report(None)
    assert not isinstance(caught.value, SiennaError)
    assert str(caught.value).startswith("report_json: MethodError: no method matching")
    assert "\\" not in str(caught.value)
    assert "/" not in str(caught.value)


def test_a_second_bridge_shares_the_module(
    bridge: JuliaBridge, session: object, kundur_raw: Path, tmp_path: Path
) -> None:
    second = JuliaBridge()
    second.start()
    # A session the first bridge made is a session of the module the second uses.
    assert len(second.topology(session)["buses"]) == 10
    other = _built(second, tmp_path, kundur_raw)
    assert bridge.pflow(other)["converged"] is True


def _in_a_process(start: str, runs: str, scratch: Path, *files: Path) -> subprocess.CompletedProcess[str]:
    """Build the case in ``files`` and run it in a process of its own. The document is handed to
    it: reading a file is not Julia's, and ANDES prints while it reads one."""
    document = plain_document(read_case_file(files[0], files[1:]).held.document)
    text = scratch / "document.json"
    text.write_text(document_json(document), encoding="utf-8")
    script = (
        "import json;"
        "from pathlib import Path;"
        "from tensa.engines.case_doc import validate_case_document;"
        "from tensa.engines.sienna.bridge import JuliaBridge;"
        "from tensa.engines.sienna.case_builder import build_session;"
        f"scratch = Path({str(scratch)!r});"
        "document = validate_case_document("
        "json.loads((scratch / 'document.json').read_text(encoding='utf-8')));"
        "b = JuliaBridge();"
        f"b.{start}();"
        "s, _ = build_session(b, document, scratch);"
        f"{runs}"
        "print('done')"
    )
    return subprocess.run(
        [sys.executable, "-c", script], check=True, capture_output=True, text=True
    )


def test_worker_streams_stay_clean(kundur_raw: Path, tmp_path: Path) -> None:
    out = _in_a_process("start", "b.pflow(s);", tmp_path, kundur_raw)
    assert out.stdout == "done\n"
    assert out.stderr == ""


# The dynamics module (unit P5-B), against the Julia file of unit P5-A.

@pytest.fixture(scope="module")
def dyn_bridge() -> JuliaBridge:
    started = JuliaBridge(scrub=PathScrubber(_andes_cases_dir()))
    started.start_dynamics()
    return started


@pytest.fixture(scope="module")
def dyn_scratch(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The scratch folder the dynamics session works in, where a matrix file goes."""
    return tmp_path_factory.mktemp("sienna-dyn-scratch")


@pytest.fixture(scope="module")
def dyn_session(dyn_bridge: JuliaBridge, kundur_raw: Path, dyn_scratch: Path) -> object:
    session = _built(dyn_bridge, dyn_scratch, kundur_raw, kundur_raw.with_name("kundur_full.dyr"))
    dyn_bridge.pflow(session)
    return session


def _speeds(answer: dict[str, Any]) -> list[list[float]]:
    """One list per row of the rotor speed columns of a run's answer."""
    speed_columns = [
        index
        for index, column in enumerate(answer["columns"])
        if column["quantity"] == "rotor_speed"
    ]
    return [[row[index] for index in speed_columns] for row in answer["rows"]]


def test_dyn_plan_ready_after_pflow(dyn_bridge: JuliaBridge, dyn_session: object) -> None:
    plan = dyn_bridge.dyn_plan(dyn_session)
    assert plan["ready"] is True
    assert len(plan["machines"]) == 4
    # The column plan: voltage and angle of each of the 10 buses, then speed
    # and angle of each of the 4 machines.
    assert len(plan["columns"]) == 2 * 10 + 2 * 4


def test_eig_kundur_modes(dyn_bridge: JuliaBridge, dyn_session: object) -> None:
    answer = dyn_bridge.eig(dyn_session)
    assert answer["n_states"] == 32
    assert answer["stable"] is True
    # The four oscillatory modes of the Kundur case with impedance loads, as
    # (frequency Hz, damping ratio); frequency is |imag| / 2 pi and damping is
    # -real / |lambda|, computed here from the answer's eigenvalues.
    modes = [
        (abs(imag) / (2 * math.pi), -real / math.hypot(real, imag))
        for real, imag in answer["eigenvalues"]
        if abs(imag) > 1e-9
    ]
    for expected in ((0.0684, 0.6295), (0.6540, 0.0458), (1.1077, 0.0921), (1.1411, 0.0941)):
        assert any(
            abs(freq - expected[0]) < 5e-4 and abs(damping - expected[1]) < 5e-4
            for freq, damping in modes
        ), expected


def test_eig_matrix_file(
    dyn_bridge: JuliaBridge, dyn_session: object, dyn_scratch: Path
) -> None:
    matrix_file = dyn_scratch / "matrix.bin"
    answer = dyn_bridge.eig(dyn_session, matrix_file=matrix_file)
    assert answer["matrix"]["rows"] == 32
    assert answer["matrix"]["cols"] == 32
    # 32 by 32 Float64 values, column-major.
    assert matrix_file.stat().st_size == 32 * 32 * 8


def test_eig_matrix_file_outside_the_scratch_folder_is_refused(
    dyn_bridge: JuliaBridge, dyn_session: object, tmp_path: Path
) -> None:
    outside = tmp_path / "matrix.bin"
    with pytest.raises(SiennaError) as caught:
        dyn_bridge.eig(dyn_session, matrix_file=outside)
    assert caught.value.stage == "matrix"
    assert "scratch folder" in str(caught.value)
    assert not outside.exists()


def test_tds_run_quiet_case(dyn_bridge: JuliaBridge, dyn_session: object) -> None:
    answer = dyn_bridge.tds_run(dyn_session, 2.0)
    assert answer["status"] == "completed"
    assert answer["t"][0] == 0.0
    assert answer["t"][-1] == 2.0
    assert len(answer["rows"]) > 10
    for row in _speeds(answer):
        assert all(abs(speed - 1.0) < 1e-6 for speed in row)


def test_tds_run_branch_trip(dyn_bridge: JuliaBridge, dyn_session: object) -> None:
    answer = dyn_bridge.tds_run(
        dyn_session,
        5.0,
        disturbances=[{"kind": "branch_trip", "from": 7, "to": 8, "ckt": "1", "t": 1.0}],
    )
    assert answer["status"] == "completed"
    after = [row for t, row in zip(answer["t"], _speeds(answer), strict=True) if t > 1.0]
    assert any(abs(speed - 1.0) > 1e-4 for row in after for speed in row)


def test_tds_run_on_step_streams_and_aborts(dyn_bridge: JuliaBridge, dyn_session: object) -> None:
    seen: list[tuple[float, Any]] = []
    answer = dyn_bridge.tds_run(
        dyn_session, 2.0, on_step=lambda t, values: seen.append((t, values)) or True
    )
    assert seen[0][0] == 0.0
    assert [t for t, _ in seen] == answer["t"]
    # What the hook got is one float array per row of the answer, in the
    # column plan's order.
    n_columns = len(answer["columns"])
    for (_, values), row in zip(seen, answer["rows"], strict=True):
        assert isinstance(values, numpy.ndarray)
        assert values.dtype == numpy.float64
        assert values.shape == (n_columns,)
        assert list(values) == pytest.approx(row)

    def stop_at_half(t: float, values: Any) -> bool:
        return t < 0.5

    aborted = dyn_bridge.tds_run(dyn_session, 5.0, on_step=stop_at_half)
    assert aborted["status"] == "aborted"
    assert 0.5 <= aborted["t"][-1] < 5.0


def test_tds_run_on_step_exception_reraised(dyn_bridge: JuliaBridge, dyn_session: object) -> None:
    def stop_here(t: float, values: Any) -> bool:
        if t >= 0.5:
            raise RuntimeError("stop here")
        return True

    with pytest.raises(RuntimeError, match="^stop here$"):
        dyn_bridge.tds_run(dyn_session, 5.0, on_step=stop_here)


def test_tds_run_bad_disturbance_is_a_sienna_error_with_the_stage(
    dyn_bridge: JuliaBridge, dyn_session: object
) -> None:
    with pytest.raises(SiennaError) as caught:
        dyn_bridge.tds_run(
            dyn_session,
            5.0,
            disturbances=[{"kind": "branch_trip", "from": 7, "to": 8, "ckt": "9", "t": 1.0}],
        )
    assert "branch_trip" in str(caught.value)
    assert caught.value.stage == "disturbances"  # type: ignore[attr-defined]


def test_tds_run_before_pflow_is_a_sienna_error(
    dyn_bridge: JuliaBridge, kundur_raw: Path, tmp_path: Path
) -> None:
    session = _built(dyn_bridge, tmp_path, kundur_raw, kundur_raw.with_name("kundur_full.dyr"))
    with pytest.raises(SiennaError) as caught:
        dyn_bridge.tds_run(session, 1.0)
    assert "solve the power flow first" in str(caught.value)


def test_worker_streams_stay_clean_with_dynamics(kundur_raw: Path, tmp_path: Path) -> None:
    dyr = kundur_raw.with_name("kundur_full.dyr")
    out = _in_a_process("start_dynamics", "b.pflow(s);b.eig(s);", tmp_path, kundur_raw, dyr)
    assert out.stdout == "done\n"
    assert out.stderr == ""
