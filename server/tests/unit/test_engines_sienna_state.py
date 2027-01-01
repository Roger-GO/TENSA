"""Unit tests for ``SiennaState``: no Julia, a fake bridge answers the
recorded JSON for a case name and records the calls it got."""

from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.core.eig_result import ComplexNumber
from tensa.core.errors import (
    DisturbanceValidationError,
    EigComputationError,
    EigPrerequisiteError,
    ElementNotFoundError,
    NoCaseLoadedError,
    PflowRequestError,
    SiennaError,
)
from tensa.core.open_case import OpenCase
from tensa.engines.analyses import ENGINE_OPTIONS
from tensa.engines.capabilities import engine_capabilities
from tensa.engines.sienna import environment
from tensa.engines.sienna.runtime import _HANDLERS
from tensa.engines.sienna.state import (
    AC_PFLOW_METHODS,
    PFLOW_METHODS,
    SIENNA_EIG_NOTE,
    SiennaState,
)
from tests._sienna import StandInBridge, as_it_stands, document_of, sample

# The four oscillatory modes the P5-A spike measured for Kundur with its .dyr
# and impedance loads, (frequency Hz, damping ratio).
_SPIKE_MODES = (
    (0.0684, 0.6295),
    (0.6540, 0.0458),
    (1.1077, 0.0921),
    (1.1411, 0.0941),
)

# The states PSID reports for one GENROU + TGOV1 machine, in its order.
_MACHINE_STATES = ("δ", "ω", "eqp", "edp", "pskd", "pskq", "pss", "tg")


def _pole(frequency: float, damping: float) -> complex:
    """The pole of a mode of ``frequency`` Hz damped at ``damping``.

    With wd = 2 * pi * f and wn = wd / sqrt(1 - d^2), z = -d * wn + j * wd has
    |z| = wn, so |Im(z)| / (2 pi) = f and -Re(z) / |z| = d exactly.
    """
    wd = 2 * math.pi * frequency
    wn = wd / math.sqrt(1 - damping**2)
    return complex(-damping * wn, wd)


def _eig_sample() -> dict[str, Any]:
    """The recorded ``eig_json`` answer for Kundur with its .dyr, built in code.

    32 states over the four machines (8 each), the four spike modes plus 28
    real poles, and ``loads`` as the impedance conversion reports it. The
    sample files of the other kinds are recorded JSON; this one is built here
    because the matrix beside it must have exactly these eigenvalues, which a
    constructed block-diagonal matrix guarantees.
    """
    eigenvalues: list[list[float]] = []
    for frequency, damping in _SPIKE_MODES:
        z = _pole(frequency, damping)
        eigenvalues.append([z.real, z.imag])
        eigenvalues.append([z.real, -z.imag])
    for index in range(24):
        eigenvalues.append([-(2.0 + index), 0.0])
    states = [
        {"device": f"generator-{bus}-1", "bus": bus, "id": "1", "state": state}
        for bus in (1, 2, 3, 4)
        for state in _MACHINE_STATES
    ]
    return {
        "ok": True,
        "n_states": 32,
        "stable": True,
        "eigenvalues": eigenvalues,
        "states": states,
        "loads": {"converted": 2, "left": []},
        "notes": [],
    }


def _eig_matrix_bytes() -> bytes:
    """A 32 by 32 matrix whose eigenvalues are the sample's, column-major.

    One 2 by 2 block [[re, -im], [im, re]] per oscillatory mode (its
    eigenvalues are re +/- im*j) and one diagonal entry per real pole, so the
    matrix is block-diagonal and its eigenvalues are exactly the sample's.
    """
    blocks: list[np.ndarray] = []
    for frequency, damping in _SPIKE_MODES:
        z = _pole(frequency, damping)
        blocks.append(np.array([[z.real, -z.imag], [z.imag, z.real]]))
    for index in range(24):
        blocks.append(np.array([[-(2.0 + index)]]))
    matrix = np.zeros((32, 32))
    offset = 0
    for block in blocks:
        size = block.shape[0]
        matrix[offset : offset + size, offset : offset + size] = block
        offset += size
    return matrix.tobytes(order="F")


class FakeBridge(StandInBridge):
    """The stand-in, with the analysis of Kundur above."""

    def eig_answer(self) -> dict[str, Any]:
        return _eig_sample()

    def eig(
        self,
        session: Any,
        load_model: str = "as-case",
        matrix_file: Path | None = None,
    ) -> dict[str, Any]:
        self._note("eig", (session,), {"load_model": load_model, "matrix_file": matrix_file})
        assert matrix_file is not None
        matrix_file.write_bytes(_eig_matrix_bytes())
        return self.eig_answer()


def _andes_cases_dir() -> Path:
    andes = pytest.importorskip("andes")
    return Path(andes.__file__).parent / "cases"


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    ws.mkdir()
    return ws


@pytest.fixture
def state(workspace: Path) -> SiennaState:
    return SiennaState(str(workspace), "a" * 32, 1234, bridge=FakeBridge())


def _load(state: SiennaState, *files: Path) -> OpenCase:
    """Give ``state`` the case of a file, with a dynamic file beside it or not."""
    case = OpenCase(workspace=files[0].parent)
    case.load_case(files[0], list(files[1:]) or None)
    as_it_stands(case, state)
    return case


def _kundur(workspace: Path) -> Path:
    src = _andes_cases_dir() / "kundur" / "kundur.raw"
    dst = workspace / "kundur.raw"
    dst.write_bytes(src.read_bytes())
    return dst


def test_scratch_dir_is_inside_the_session_scratch(state: SiennaState, workspace: Path) -> None:
    path = _kundur(workspace)
    _load(state, path)
    bridge = state._bridge  # noqa: SLF001
    assert isinstance(bridge, FakeBridge)
    scratch = bridge.called("build_case")[0][0][2]
    assert isinstance(scratch, Path)
    assert scratch.parent == workspace / ".sessions" / ("a" * 32)
    assert scratch.name == "sienna"
    assert scratch.is_dir()


def test_messages_reach_tensa_notice(
    state: SiennaState, workspace: Path, caplog: pytest.LogCaptureFixture
) -> None:
    raw = _kundur(workspace)
    dyr_src = _andes_cases_dir() / "kundur" / "kundur_full.dyr"
    dyr = workspace / "kundur_full.dyr"
    dyr.write_bytes(dyr_src.read_bytes())
    with caplog.at_level(logging.INFO, logger="tensa.notice"):
        _load(state, raw, dyr)
    warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
    # One sentence for the four EXDC2 records that were left out.
    (exdc2,) = [r.getMessage() for r in warnings if "EXDC2" in r.getMessage()]
    assert all(f"gen:{bus}-1/exciter" in exdc2 for bus in (1, 2, 3, 4))


def test_the_notes_of_the_power_flow_are_logged(
    state: SiennaState, workspace: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A note of the power flow is logged at its own level."""
    _load(state, _kundur(workspace))
    notes = [{"level": "warning", "text": "bus 1 needs more"}, {"level": "info", "text": "shared"}]
    monkeypatch.setattr(
        state._bridge, "pflow", lambda session, **options: {**sample("kundur", "pflow"), "notes": notes}
    )
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="tensa.notice"):
        state.run_pflow()
    logged = [(r.levelname.lower(), r.getMessage()) for r in caplog.records]
    assert logged == [(n["level"], n["text"]) for n in notes]


def test_ratings_are_the_files(state: SiennaState, workspace: Path) -> None:
    """Kundur's file rates no branch, so no branch has a rating."""
    _load(state, _kundur(workspace))
    result = state.run_pflow()
    assert result.line_flows
    assert all(f.rate_a is None and f.loading_pct is None for f in result.line_flows.values())


def test_run_pflow_refusals(state: SiennaState, workspace: Path) -> None:
    path = _kundur(workspace)
    _load(state, path)
    with pytest.raises(PflowRequestError, match="flat_start"):
        state.run_pflow(flat_start=True)
    with pytest.raises(PflowRequestError, match="enforce_q_limits must be true or false"):
        state.run_pflow(enforce_q_limits="yes")  # type: ignore[arg-type]
    with pytest.raises(PflowRequestError, match="method"):
        state.run_pflow(method="NK")
    with pytest.raises(PflowRequestError, match="n_factorize"):
        state.run_pflow(n_factorize=4)
    with pytest.raises(PflowRequestError, match="linesearch"):
        state.run_pflow(linesearch=True)


def test_run_pflow_validation(state: SiennaState, workspace: Path) -> None:
    path = _kundur(workspace)
    _load(state, path)
    with pytest.raises(PflowRequestError, match="tolerance"):
        state.run_pflow(tolerance=0)
    with pytest.raises(PflowRequestError, match="tolerance"):
        state.run_pflow(tolerance=float("nan"))
    with pytest.raises(PflowRequestError, match="tolerance"):
        state.run_pflow(tolerance=True)  # type: ignore[arg-type]
    with pytest.raises(PflowRequestError, match="max_iterations"):
        state.run_pflow(max_iterations=0)
    with pytest.raises(PflowRequestError, match="max_iterations"):
        state.run_pflow(max_iterations=True)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("asked", "run", "reported"),
    [
        (None, "newton", "NR"),
        ("ac", "newton", "NR"),
        ("newton", "newton", "NR"),
        ("trust_region", "trust_region", "trust_region"),
        ("levenberg_marquardt", "levenberg_marquardt", "levenberg_marquardt"),
        ("robust_homotopy", "robust_homotopy", "robust_homotopy"),
        ("gradient_descent", "gradient_descent", "gradient_descent"),
    ],
)
def test_run_pflow_hands_the_method_on(
    state: SiennaState, workspace: Path, asked: str | None, run: str, reported: str
) -> None:
    _load(state, _kundur(workspace))
    result = state.run_pflow(method=asked, enforce_q_limits=True)
    name, _, keywords = state._bridge.calls[-1]  # type: ignore[union-attr]
    assert (name, keywords["method"], keywords["enforce_q_limits"]) == ("pflow", run, True)
    assert result.settings is not None
    assert (result.settings.method, result.settings.enforce_q_limits) == (reported, True)


def test_the_methods_offered_are_the_ones_the_engine_takes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(environment, "sienna_unavailable_reason", lambda: None)
    # ENGINE_OPTIONS is what the interface shows for the AC power flow.
    assert ENGINE_OPTIONS[("sienna", "pflow")][0].choices == AC_PFLOW_METHODS
    listed = engine_capabilities("sienna")["routine_options"]["pflow"]["methods"]
    assert tuple(listed) == PFLOW_METHODS


def test_run_pflow_settings_on_the_result(state: SiennaState, workspace: Path) -> None:
    path = _kundur(workspace)
    _load(state, path)
    result = state.run_pflow()
    assert result.converged is True
    assert result.settings is not None
    assert result.settings.flat_start is False
    assert result.settings.enforce_q_limits is False
    assert result.settings.tolerance > 0
    assert result.settings.max_iterations >= 1


def _kundur_dyr(workspace: Path) -> tuple[Path, Path]:
    raw = _kundur(workspace)
    dyr = workspace / "kundur_full.dyr"
    dyr.write_bytes((_andes_cases_dir() / "kundur" / "kundur_full.dyr").read_bytes())
    return raw, dyr


def _loaded_dyr(state: SiennaState, workspace: Path) -> None:
    raw, dyr = _kundur_dyr(workspace)
    _load(state, raw, dyr)
    state.run_pflow()


def test_run_eig_before_a_power_flow_is_refused(state: SiennaState, workspace: Path) -> None:
    raw, dyr = _kundur_dyr(workspace)
    _load(state, raw, dyr)
    with pytest.raises(EigPrerequisiteError, match="Run the power flow first"):
        state.run_eig()


def test_run_eig_result_shape(state: SiennaState, workspace: Path) -> None:
    _loaded_dyr(state, workspace)
    result = state.run_eig()
    assert result.mode_count == 32
    assert result.state_count == 32
    assert len(result.eigenvalues) == 32
    assert len(result.damping_ratios) == 32
    assert len(result.frequencies_hz) == 32
    assert len(result.state_names) == 32
    assert result.tds_initialized is True


def test_run_eig_keeps_the_recorded_modes(state: SiennaState, workspace: Path) -> None:
    """The four oscillatory modes of the P5-A table appear; the Python cleaning
    does not move them. The expected values are the spike's measurements."""
    _loaded_dyr(state, workspace)
    result = state.run_eig()
    for frequency, damping in (
        (0.0684, 0.6295),
        (0.6540, 0.0458),
        (1.1077, 0.0921),
        (1.1411, 0.0941),
    ):
        assert any(
            abs(result.frequencies_hz[i] - frequency) <= 5e-4
            and abs(result.damping_ratios[i] - damping) <= 5e-4
            for i in range(result.mode_count)
        ), (frequency, damping)


def test_run_eig_state_names_carry_the_unit_key(state: SiennaState, workspace: Path) -> None:
    _loaded_dyr(state, workspace)
    result = state.run_eig()
    assert len(result.state_names) == 32
    for unit in ("gen:1-1", "gen:2-1", "gen:3-1", "gen:4-1"):
        prefixed = [n for n in result.state_names if n.startswith(unit + " ")]
        assert any("δ" in n for n in prefixed), (unit, prefixed)
        assert any("ω" in n for n in prefixed), (unit, prefixed)
    # The raw Julia device string is not shown.
    assert not [n for n in result.state_names if n.startswith("generator-")]


def test_run_eig_settles_the_zero_eigenvalue(
    state: SiennaState, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A system with no fixed angle reference has an eigenvalue at zero, which a
    decomposition returns as rounding noise of either sign; it is reported as
    exactly zero with a damping ratio of 1, and no eigenvalue is left within
    the zero tolerance and not settled. The last real pole of the recorded
    matrix is replaced by such noise."""
    noisy = np.frombuffer(_eig_matrix_bytes(), dtype=np.float64).reshape((32, 32), order="F").copy()
    noisy[31, 31] = 3e-14
    monkeypatch.setattr(
        f"{__name__}._eig_matrix_bytes", lambda: noisy.tobytes(order="F")
    )
    _loaded_dyr(state, workspace)
    result = state.run_eig()
    zeros = [i for i, z in enumerate(result.eigenvalues) if z == ComplexNumber(0.0, 0.0)]
    assert zeros, "no eigenvalue was settled to zero"
    for i in zeros:
        assert result.damping_ratios[i] == 1.0
        assert result.frequencies_hz[i] == 0.0
    unsettled = [
        z for z in result.eigenvalues if 0.0 < math.hypot(z.real, z.imag) <= 1e-6
    ]
    assert unsettled == []


def test_run_eig_a_matrix_that_disagrees_with_the_count_is_refused(
    state: SiennaState, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The matrix file and the answer that named it must describe one analysis:
    PSID reports 32 eigenvalues, so a matrix whose decomposition gives another
    count is a failed analysis, not a result."""
    _loaded_dyr(state, workspace)
    bridge = state._bridge  # noqa: SLF001
    assert isinstance(bridge, FakeBridge)
    answer = _eig_sample()
    answer["eigenvalues"] = answer["eigenvalues"][:-1]
    monkeypatch.setattr(bridge, "eig_answer", lambda: answer)
    with pytest.raises(EigComputationError, match="32 eigenvalues and the analysis reported 31"):
        state.run_eig()


def test_run_eig_participation_is_gone_after_a_new_power_flow(
    state: SiennaState, workspace: Path
) -> None:
    """A new operating point is not the one the analysis linearised at, so the
    participation of the old analysis is no longer served."""
    _loaded_dyr(state, workspace)
    state.run_eig()
    assert state.eig_participation(0)["mode_idx"] == 0
    state.run_pflow()
    with pytest.raises(EigPrerequisiteError, match="EIG has not been run"):
        state.eig_participation(0)


def test_run_eig_load_model(state: SiennaState, workspace: Path) -> None:
    _loaded_dyr(state, workspace)
    state.run_eig(load_model="power")
    bridge = state._bridge  # noqa: SLF001
    assert isinstance(bridge, FakeBridge)
    eig_calls = [c for c in bridge.calls if c[0] == "eig"]
    assert eig_calls[-1][2]["load_model"] == "power"
    with pytest.raises(EigComputationError, match="impedance"):
        state.run_eig(load_model="bad")
    state.run_eig()
    eig_calls = [c for c in bridge.calls if c[0] == "eig"]
    assert eig_calls[-1][2]["load_model"] == "as-case"


def test_run_eig_matrix_file_under_the_scratch(state: SiennaState, workspace: Path) -> None:
    _loaded_dyr(state, workspace)
    state.run_eig()
    bridge = state._bridge  # noqa: SLF001
    assert isinstance(bridge, FakeBridge)
    matrix_file = [c for c in bridge.calls if c[0] == "eig"][-1][2]["matrix_file"]
    assert isinstance(matrix_file, Path)
    assert matrix_file.parent == workspace / ".sessions" / ("a" * 32) / "sienna" / "sim"
    # The file is removed once it is read.
    assert not matrix_file.exists()


def test_run_eig_a_julia_refusal_names_the_stage(
    state: SiennaState, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _loaded_dyr(state, workspace)
    bridge = state._bridge  # noqa: SLF001
    assert isinstance(bridge, FakeBridge)

    def _refuse(session: Any, load_model: str = "as-case", matrix_file: Any = None) -> Any:
        error = SiennaError("no dynamic injector found")
        error.stage = "build"  # type: ignore[attr-defined]
        raise error

    monkeypatch.setattr(bridge, "eig", _refuse)
    with pytest.raises(EigComputationError, match="build"):
        state.run_eig()


def test_eig_participation(state: SiennaState, workspace: Path) -> None:
    _loaded_dyr(state, workspace)
    with pytest.raises(EigPrerequisiteError, match="run /eig first"):
        state.eig_participation(0)
    result = state.run_eig()
    answer = state.eig_participation(0)
    assert answer["mode_idx"] == 0
    rows = answer["participation"]
    assert isinstance(rows, list)
    assert len(rows) == 32
    assert [row["state_name"] for row in rows] == result.state_names  # type: ignore[index]
    total = sum(float(row["factor"]) for row in rows)  # type: ignore[index]
    assert abs(total - 1.0) <= 1e-4  # each factor is rounded to 5 decimals
    with pytest.raises(ElementNotFoundError, match=r"out of range \[0, 31\]"):
        state.eig_participation(32)
    with pytest.raises(ElementNotFoundError, match=r"out of range \[0, 31\]"):
        state.eig_participation(-1)


def test_a_new_load_and_a_new_power_flow_drop_the_analysis(
    state: SiennaState, workspace: Path
) -> None:
    raw, dyr = _kundur_dyr(workspace)
    _load(state, raw, dyr)
    state.run_pflow()
    state.run_eig()
    _load(state, raw, dyr)
    with pytest.raises(EigPrerequisiteError, match="run /eig first"):
        state.eig_participation(0)
    state.run_pflow()
    state.run_eig()
    state.run_pflow()
    with pytest.raises(EigPrerequisiteError, match="run /eig first"):
        state.eig_participation(0)


def test_the_standing_note_is_logged(
    state: SiennaState, workspace: Path, caplog: pytest.LogCaptureFixture
) -> None:
    _loaded_dyr(state, workspace)
    with caplog.at_level(logging.INFO, logger="tensa.notice"):
        state.run_eig()
    noted = [r for r in caplog.records if "work in progress in validation" in r.getMessage()]
    assert len(noted) == 1
    assert noted[0].getMessage() == SIENNA_EIG_NOTE


def test_the_scratch_folder_carries_the_owner_marker(state: SiennaState, workspace: Path) -> None:
    from tensa.core.session_dirs import read_owner_marker

    _load(state, _kundur(workspace))
    marker = read_owner_marker(workspace / ".sessions" / ("a" * 32))
    assert marker is not None
    assert marker.pid == 1234


def test_the_models_of_the_case_the_system_lacks_are_listed(
    state: SiennaState, workspace: Path
) -> None:
    """The four exciters of Kundur, for whoever runs the case to refuse or to leave out."""
    _load(state, *_kundur_dyr(workspace))
    assert [(row["model"], row["bus"], row["id"]) for row in state.left_out] == [
        ("EXDC2", str(bus), "1") for bus in (1, 2, 3, 4)
    ]
    # The next case has nothing of it.
    _load(state, _kundur(workspace))
    assert (state.left_out, state.dynamics_notes) == ([], [])


def test_a_device_on_no_unit_is_listed_once(state: SiennaState) -> None:
    """The build tells of it as well, with 0 for the bus of one that is on none. A refusal named
    each of them twice."""
    from tensa.engines.case_doc import validate_case_document

    document = document_of("ref pq", [(1, 2)], [(1, {"p_mw": 10.0})], [(2, {"p_mw": 10.0})])
    document["devices"] = [
        {"key": "motor:2-1", "kind": "Motor5", "refs": {"bus": "bus:2"}, "params": {}},
        {"key": "other:1", "kind": "R", "refs": {}, "params": {}},
    ]
    state.load_document(validate_case_document(document))
    assert [(row["model"], row["bus"], row["id"]) for row in state.left_out] == [
        ("Motor5", "2", ""), ("R", "", ""),
    ]


def test_what_only_the_build_leaves_out_has_no_bus_where_it_is_on_none(
    state: SiennaState, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tensa.engines.sienna import session_case

    build = session_case.build_session

    def built(*args: Any) -> Any:
        session, answer = build(*args)
        row = {"key": "other:1", "model": "R", "bus": 0, "id": None, "reason": "it is on nothing"}
        return session, {**answer, "unsupported": [row]}

    monkeypatch.setattr(session_case, "build_session", built)
    _load(state, _kundur(workspace))
    assert state.left_out == [
        {"model": "R", "bus": "", "id": "", "why": "other:1 (R): it is on nothing"}
    ]


def test_a_switched_shunt_that_stands_fixed_is_said(
    state: SiennaState, caplog: pytest.LogCaptureFixture
) -> None:
    from tensa.engines.case_doc import validate_case_document

    document = document_of("ref pq", [(1, 2)], [(1, {"p_mw": 10.0})], [(2, {"p_mw": 10.0})])
    with caplog.at_level(logging.INFO, logger="tensa.notice"):
        state.load_document(validate_case_document(document))
        assert not [note for note in state.notes if "switched" in note]
        document["devices"] = [
            {
                "key": "shunt:2-1", "kind": "ShuntSw", "refs": {"bus": "bus:2"},
                "params": {"g": 0.0, "b": 0.25, "gs": [0.0], "bs": [0.1], "ns": [2]},
            }
        ]
        state.load_document(validate_case_document(document))
    (said,) = [note for note in state.notes if "switched" in note]
    assert "shunt:2-1" in said and "fixed" in said and "ANDES switches their blocks" in said
    assert [record.getMessage() for record in caplog.records].count(said) == 1


def _told(state: SiennaState, *disturbances: dict[str, Any]) -> list[dict[str, Any]]:
    """What Julia would be told of ``disturbances`` in a run of 10 s."""
    _HANDLERS["go_through"](state, {"disturbances": list(disturbances)})
    state._system()  # noqa: SLF001
    return state._disturbances_until(10.0)  # noqa: SLF001


def test_a_run_goes_through_what_it_was_told(state: SiennaState, workspace: Path) -> None:
    _load(state, _kundur(workspace))
    key = next(e.key for e in state.keys().entries() if e.bucket == "load")
    step = {"kind": "load_step", "target": key, "t": 1.0, "p_mw": 900.0, "q_mvar": 100.0}
    bus, ident = key.removeprefix("load:").split("-")
    assert _told(state, step) == [
        {
            "kind": "load_step", "bus": int(bus), "id": ident, "name": f"load{bus}{ident}",
            "t": 1.0, "p_mw": 900.0, "q_mvar": 100.0,
        }
    ]  # fmt: skip
    # The next list takes the place of this one, and a new case has none.
    assert _told(state) == []
    _told(state, step)
    _load(state, _kundur(workspace))
    assert state._disturbances_until(10.0) == []  # noqa: SLF001


def test_a_change_at_the_start_of_a_run_is_refused_and_takes_nothing_away(
    state: SiennaState, workspace: Path
) -> None:
    _load(state, _kundur(workspace))
    trip = {"kind": "branch_trip", "target": "branch:7-8-1", "t": 1.0}
    held = _told(state, trip)
    with pytest.raises(DisturbanceValidationError, match="branch:7-8-2 is at the start of the run"):
        _told(state, {**trip, "target": "branch:7-8-2", "t": 0.0})
    assert state._disturbances_until(10.0) == held  # noqa: SLF001


def test_trips_that_split_the_network_are_refused_when_the_run_is_made(
    state: SiennaState, workspace: Path
) -> None:
    """The step-up transformer of bus 1 is the only branch on it. Between buses 7 and 8 there are
    three circuits: out one after the other and each closed before the next opens they leave a way
    round, whatever order they are given in, and all three out at once cut off five buses."""
    _load(state, _kundur(workspace))

    def at(kind: str, circuit: int, t: float) -> dict[str, Any]:
        return {"kind": kind, "target": f"branch:7-8-{circuit}", "t": t}

    with pytest.raises(DisturbanceValidationError, match="branch:1-5-1 .*buses 1 lose their connection"):
        _told(state, {"kind": "branch_trip", "target": "branch:1-5-1", "t": 1.0})
    trips = [at("branch_trip", 3, 3.0), at("branch_trip", 1, 1.0), at("branch_trip", 2, 2.0)]
    told = _told(state, *trips, at("branch_close", 1, 1.5))
    assert [(e["kind"], e["ckt"]) for e in told] == [
        ("branch_trip", "3"), ("branch_trip", "1"), ("branch_trip", "2"), ("branch_close", "1"),
    ]  # fmt: skip
    # With 7-8 open the only way to 8, 9, 10, 3 and 4 is through 7.
    with pytest.raises(
        DisturbanceValidationError,
        match="tripping branch:7-8-3 islands .*buses 3, 4, 8, 9, 10 lose their connection.*before the run",
    ):
        _told(state, *trips)


def test_with_no_case_nothing_runs(state: SiennaState) -> None:
    for asked in (
        state.run_pflow, state.keys, state.case_document, state.run_eig, state.init_tds,
        lambda: state.eig_participation(0), lambda: state.run_tds(tf=1.0),
    ):  # fmt: skip
        with pytest.raises(NoCaseLoadedError):
            asked()
