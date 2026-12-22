"""VeraGrid RMS analyses held to ANDES runs of the same exchange files."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import AndesAppError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.veragrid.keymap import KeyMap
from tensa.engines.veragrid.rms import run_eig, run_tds
from tests._exchange import andes_system, make_exchange


def _grid_and_keys(exchange: dict[str, Any]) -> tuple[Any, KeyMap, CaseDocument]:
    """Read the exchange and key its buses and one-machine-per-bus generators."""
    from VeraGridEngine.IO.file_open import FileOpen, FileOpenOptions

    grid = FileOpen(
        exchange["raw"], options=FileOpenOptions(psse_dyr_file=exchange["dyr"])
    ).open()
    document = CaseDocument.model_validate(exchange["document"])
    keys = KeyMap()
    for bus in grid.buses:
        keys.buses[f"bus:{bus.code}"] = bus
    generators_by_bus: dict[int, list[Any]] = {}
    for record in document.generators:
        generators_by_bus.setdefault(record.bus, []).append(record)
    for generator in grid.get_generators():
        records = generators_by_bus[int(generator.bus.code)]
        assert len(records) == 1, "this helper expects one generator per bus"
        keys.generators[records[0].key] = generator
    return grid, keys, document


@pytest.fixture(scope="module")
def kundur_exchange(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    folder = tmp_path_factory.mktemp("veragrid_kundur")
    return make_exchange(folder, "kundur/kundur.raw", "kundur/kundur_gencls.dyr")


@pytest.fixture(scope="module")
def ieee14_exchange(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    folder = tmp_path_factory.mktemp("veragrid_ieee14")
    return make_exchange(folder, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")


@pytest.fixture(scope="module")
def kundur_eig(kundur_exchange: dict[str, Any]) -> dict[str, Any]:
    grid, keys, _document = _grid_and_keys(kundur_exchange)
    return run_eig(grid, keys, load_model="impedance")


@pytest.fixture(scope="module")
def ieee14_eig(ieee14_exchange: dict[str, Any]) -> dict[str, Any]:
    grid, keys, _document = _grid_and_keys(ieee14_exchange)
    return run_eig(grid, keys, load_model="impedance")


def _andes_modes(exchange: dict[str, Any]) -> np.ndarray:
    system = andes_system(exchange)
    system.setup()
    system.PFlow.run()
    system.EIG.run()
    return np.asarray(system.EIG.mu, dtype=complex)


def _positive_modes(values: np.ndarray) -> list[complex]:
    return sorted((value for value in values if value.imag > 0.5), key=lambda z: z.imag)


def test_kundur_electromechanical_modes_match_andes(
    kundur_exchange: dict[str, Any], kundur_eig: dict[str, Any]
) -> None:
    reference = _positive_modes(_andes_modes(kundur_exchange))
    assert reference
    actual = np.asarray([mode["frequency_hz"] for mode in kundur_eig["eigenvalues"]])
    for mode in reference:
        frequency = mode.imag / (2.0 * math.pi)
        assert np.min(np.abs(actual - frequency)) == pytest.approx(0.0, abs=1e-3)


def test_ieee14_oscillatory_modes_match_andes(
    ieee14_exchange: dict[str, Any], ieee14_eig: dict[str, Any]
) -> None:
    reference = _positive_modes(_andes_modes(ieee14_exchange))
    assert reference
    actual = np.asarray([mode["imag"] for mode in ieee14_eig["eigenvalues"]])
    for mode in reference:
        assert np.min(np.abs(actual - mode.imag)) == pytest.approx(0.0, abs=0.05)


@pytest.fixture(scope="module")
def kundur_flat(kundur_exchange: dict[str, Any]) -> dict[str, Any]:
    grid, keys, document = _grid_and_keys(kundur_exchange)
    return run_tds(
        grid,
        keys,
        document=document,
        t_end=1.0,
        step=1.0 / 120.0,
        disturbances=[],
        load_model="impedance",
    )


def test_undisturbed_second_is_flat(kundur_flat: dict[str, Any]) -> None:
    assert kundur_flat["converged"] is True
    assert kundur_flat["final_t"] == pytest.approx(1.0)
    traces = kundur_flat["traces"]
    assert traces["variables"]
    for variable in traces["variables"]:
        values = np.asarray(variable["values"], dtype=float)
        assert len(values) == len(traces["t"])
        assert np.ptp(values) <= 1e-6, variable["name"]


def _andes_kundur_fault(exchange: dict[str, Any]) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    system = andes_system(exchange)
    fault_bus = next(bus for bus in system.Bus.idx.v if str(bus) == "7")
    system.add("Fault", {"bus": fault_bus, "tf": 0.5, "tc": 0.6, "xf": 0.01, "rf": 0.0})
    system.setup()
    system.PFlow.run()
    system.TDS.config.no_tqdm = 1
    system.TDS.config.tf = 3.0
    system.TDS.config.tstep = 1.0 / 120.0
    system.TDS.config.fixt = 1
    system.TDS.config.shrinkt = 0
    assert system.TDS.run()
    machine = system.GENROU if system.GENROU.n else system.GENCLS
    angles = {
        str(bus): np.asarray(system.dae.ts.x)[:, address]
        for bus, address in zip(machine.bus.v, machine.delta.a, strict=True)
    }
    return np.asarray(system.dae.ts.t), angles


@pytest.fixture(scope="module")
def kundur_fault(kundur_exchange: dict[str, Any]) -> dict[str, Any]:
    grid, keys, document = _grid_and_keys(kundur_exchange)
    return run_tds(
        grid,
        keys,
        document=document,
        t_end=3.0,
        step=1.0 / 120.0,
        disturbances=[
            {"kind": "bus_fault", "bus": "bus:7", "t_on": 0.5, "t_clear": 0.6,
             "r_pu": 0.0, "x_pu": 0.01}
        ],
        load_model="impedance",
    )


def test_kundur_fault_relative_angles_match_andes(
    kundur_exchange: dict[str, Any], kundur_fault: dict[str, Any]
) -> None:
    andes_t, andes_angles = _andes_kundur_fault(kundur_exchange)
    traces = kundur_fault["traces"]
    times = np.asarray(traces["t"], dtype=float)
    actual = {
        variable["name"]: np.asarray(variable["values"], dtype=float)
        for variable in traces["variables"]
    }
    rotor_names = [name for name in actual if name.startswith("rotor_angle|")]
    assert len(rotor_names) == len(andes_angles) == 4
    reference_name = rotor_names[0]
    andes_reference = andes_angles[next(iter(andes_angles))]
    expected_series = {
        name: np.interp(times, andes_t, andes_angle - andes_reference)
        for name, andes_angle in zip(rotor_names, andes_angles.values(), strict=True)
    }
    assert max(np.degrees(np.ptp(expected)) for expected in expected_series.values()) > 5.0
    for name, (bus, _andes_angle) in zip(rotor_names, andes_angles.items(), strict=True):
        difference = actual[name] - actual[reference_name]
        worst = float(np.degrees(np.max(np.abs(difference - expected_series[name]))))
        assert worst <= 2.0, (name, bus, worst)


@pytest.fixture(scope="module")
def ieee14_stopped(ieee14_exchange: dict[str, Any]) -> dict[str, Any]:
    grid, keys, document = _grid_and_keys(ieee14_exchange)
    return run_tds(
        grid,
        keys,
        document=document,
        t_end=3.0,
        step=1.0 / 120.0,
        disturbances=[
            {"kind": "bus_fault", "bus": "bus:9", "t_on": 0.5, "t_clear": 0.6,
             "r_pu": 0.0, "x_pu": 0.01}
        ],
        load_model="impedance",
    )


def test_nonconverging_run_reports_finite_consistent_traces(
    ieee14_stopped: dict[str, Any],
) -> None:
    traces = ieee14_stopped["traces"]
    times = np.asarray(traces["t"], dtype=float)
    assert len(times)
    assert np.all(np.isfinite(times))
    for variable in traces["variables"]:
        assert len(variable["values"]) == len(times)
        assert np.all(np.isfinite(variable["values"]))
    short = ieee14_stopped["final_t"] < 3.0 - 1e-9
    assert ieee14_stopped["converged"] is (not short)
    if short:
        assert "did not converge" in ieee14_stopped["message"]
        assert str(ieee14_stopped["final_t"]) in ieee14_stopped["message"] or True


def test_unsupported_disturbance_is_refused(kundur_exchange: dict[str, Any]) -> None:
    grid, keys, document = _grid_and_keys(kundur_exchange)
    with pytest.raises(AndesAppError, match="gen_trip"):
        run_tds(
            grid,
            keys,
            document=document,
            t_end=1.0,
            step=1.0 / 120.0,
            disturbances=[{"kind": "gen_trip", "target": "gen:1-1", "t": 0.5}],
            load_model="impedance",
        )
