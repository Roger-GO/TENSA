"""Unit tests for the Sienna runtime: the handler table, the payload shapes,
and that the bridge is called on the thread that called
``dispatch``."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest

from tensa.core.open_case import OpenCase
from tensa.core.worker import HANDLERS as ANDES_HANDLERS
from tensa.core.wrapper import Wrapper
from tensa.engines.ops import ENGINE_OPS
from tensa.engines.sienna.runtime import _HANDLERS, sienna_runtime
from tensa.engines.sienna.state import SiennaState
from tests._sienna import StandInBridge, as_it_stands


class FakeBridge(StandInBridge):
    """The stand-in, which also records the thread each call ran on."""

    def __init__(self) -> None:
        super().__init__()
        self.threads: list[threading.Thread] = []

    def _note(self, name: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> None:
        self.threads.append(threading.current_thread())
        super()._note(name, args, kwargs)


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
    return SiennaState(str(workspace), "b" * 32, 1234, bridge=FakeBridge())


@pytest.fixture
def kundur(workspace: Path) -> Path:
    src = _andes_cases_dir() / "kundur" / "kundur.raw"
    dst = workspace / "kundur.raw"
    dst.write_bytes(src.read_bytes())
    return dst


def test_the_handler_table_runs_a_case_and_keeps_none() -> None:
    assert set(_HANDLERS) == {
        "load_document",
        "go_through",
        "list_keys",
        "fidelity",
        "run_pflow",
        "network_matrix",
        "export_case",
        "run_eig",
        "eig_participation",
        "init_tds",
        "run_dispatch",
        "run_uc",
        "run_sim",
        "run_routine",
    }
    # What a route can ask of the engine: all but how it is given a case and written out.
    assert set(_HANDLERS) - {"load_document", "go_through", "list_keys", "export_case"} | {"run_tds"} >= {
        op for op in ENGINE_OPS["sienna"] if op.startswith("run_")
    }


def test_runtime_shape() -> None:
    runtime = sienna_runtime()
    assert runtime.name == "sienna"
    assert runtime.make_state is not None
    assert runtime.dispatch is not None
    assert runtime.warm_up is not None


def _andes_payload(op: str, wrapper: Wrapper, args: dict[str, Any]) -> Any:
    return ANDES_HANDLERS[op](wrapper, args)


def _sienna_payload(op: str, state: SiennaState, args: dict[str, Any]) -> Any:
    return _HANDLERS[op](state, args)


def _key_types(payload: Any) -> dict[str, type]:
    assert isinstance(payload, dict)
    return {key: type(value) for key, value in payload.items()}


def test_a_power_flow_answers_in_the_shape_of_andes(
    state: SiennaState, workspace: Path, kundur: Path
) -> None:
    """The same top-level fields with the same types, over the same ids."""
    wrapper = Wrapper(workspace=str(workspace), session_id="c" * 32, owner_pid=1234)
    wrapper.load_case(kundur)
    as_it_stands(wrapper, state)
    andes = _andes_payload("run_pflow", wrapper, {})
    sienna = _sienna_payload("run_pflow", state, {})
    assert _key_types(sienna) == _key_types(andes)
    for table in ("bus_voltages", "line_flows", "generator_outputs", "load_consumption", "keys"):
        # In the JSON of an answer an id is text, whichever type the case has it in.
        assert set(map(str, sienna[table])) == set(map(str, andes[table])), table


def test_the_bridge_is_called_on_the_thread_that_called_dispatch(
    state: SiennaState, kundur: Path
) -> None:
    runtime = sienna_runtime()
    caller = threading.current_thread()
    case = OpenCase(workspace=kundur.parent)
    case.load_case(kundur)
    given = {"document": case.exchange()["document"]}
    runtime.dispatch(state, "load_document", given, None, None, None)
    runtime.dispatch(state, "run_pflow", {}, None, None, None)
    bridge = state._bridge  # noqa: SLF001
    assert isinstance(bridge, FakeBridge)
    assert bridge.threads
    assert all(thread is caller for thread in bridge.threads)


def test_a_case_with_models_it_lacks_is_taken_and_they_are_listed(
    state: SiennaState, workspace: Path, kundur: Path
) -> None:
    dyr = workspace / "kundur_full.dyr"
    dyr.write_bytes((_andes_cases_dir() / "kundur" / "kundur_full.dyr").read_bytes())
    case = OpenCase(workspace=workspace)
    case.load_case(kundur, [dyr])
    answer = _HANDLERS["load_document"](state, {"document": case.exchange()["document"]})
    assert set(answer) == {"notes", "dynamics_notes", "left_out"}
    assert {row["model"] for row in answer["left_out"]} == {"EXDC2"}
    assert all({"model", "bus", "id"} <= set(row) for row in answer["left_out"])


def test_run_eig_handler_echoes_load_model_and_notes(state: SiennaState) -> None:
    """The payload is the dataclass's fields plus ``load_model`` and the
    standing note; the state's ``run_eig`` saw the load model it was given."""
    from tensa.core.eig_result import ComplexNumber, EigResult
    from tensa.engines.sienna.state import SIENNA_EIG_NOTE

    seen: list[str] = []
    result = EigResult(
        eigenvalues=[ComplexNumber(-1.0, 2.0)],
        damping_ratios=[0.4472],
        frequencies_hz=[0.3183],
        mode_count=1,
        state_count=1,
        state_names=["gen:1-1 δ"],
        tds_initialized=True,
    )

    class _Double:
        eig_notes = (SIENNA_EIG_NOTE,)

        def run_eig(self, load_model: str = "impedance") -> EigResult:
            seen.append(load_model)
            return result

    double = _Double()
    payload = _HANDLERS["run_eig"](double, {})
    assert seen == ["impedance"]
    assert payload["load_model"] == "impedance"
    assert payload["notes"] == [SIENNA_EIG_NOTE]
    assert payload["mode_count"] == 1
    assert payload["eigenvalues"] == [{"real": -1.0, "imag": 2.0}]
    payload = _HANDLERS["run_eig"](double, {"load_model": "power"})
    assert seen == ["impedance", "power"]
    assert payload["load_model"] == "power"


def test_eig_participation_handler_passes_an_int(state: SiennaState) -> None:
    seen: list[int] = []
    answer = {"mode_idx": 2, "participation": [{"state_name": "s", "factor": 1.0}]}

    class _Double:
        def eig_participation(self, mode_idx: int) -> dict[str, object]:
            assert isinstance(mode_idx, int)
            seen.append(mode_idx)
            return answer

    assert _HANDLERS["eig_participation"](_Double(), {"mode_idx": "2"}) == answer
    assert seen == [2]


def test_dispatch_of_an_op_outside_the_table_is_a_key_error(state: SiennaState) -> None:
    runtime = sienna_runtime()
    with pytest.raises(KeyError):
        runtime.dispatch(state, "run_cpf", {}, None, None, None)


def test_dispatch_passes_the_abort_event_to_run_tds(state: SiennaState) -> None:
    """``run_tds`` is dispatched directly with the abort event, as the ANDES
    table special-cases it."""
    seen: list[Any] = []

    class _Double:
        def run_tds(self, **kwargs: Any) -> dict[str, Any]:
            seen.append(kwargs.get("abort_event"))
            return {"converged": True}

    event = object()
    runtime = sienna_runtime()
    payload = runtime.dispatch(_Double(), "run_tds", {"tf": 1.0}, event, None, None)
    assert seen == [event]
    assert payload == {"converged": True}


def test_list_keys_with_no_case_is_empty(state: SiennaState) -> None:
    assert _HANDLERS["list_keys"](state, {}) == {"keys": [], "problems": []}


def test_warm_up_never_raises(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    """A Julia that cannot start is logged, and the first op reports it."""
    from tensa.engines.sienna import environment

    monkeypatch.setattr(environment, "sienna_unavailable_reason", lambda: "no Julia here")
    with caplog.at_level("WARNING", logger="tensa.sienna"):
        sienna_runtime().warm_up()
    assert any("no Julia here" in r.getMessage() for r in caplog.records)
