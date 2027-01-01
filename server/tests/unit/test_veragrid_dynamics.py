"""The dynamic models of a case in VeraGrid, made from the document's devices alone."""

from __future__ import annotations

import shutil
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

import tensa
from tensa.engines.case_doc import CaseDocument
from tensa.engines.veragrid.dynamics import _each_once
from tensa.engines.veragrid.rms import _model_refusal
from tensa.engines.veragrid.rms_solver import _Stops, shared_parts
from tensa.engines.veragrid.rotor import rotor_of
from tests._dynamic_kinds import FAULT, models_with, network, opened, simulate
from tests._exchange import exchange_of

pytest.importorskip("VeraGridEngine")

UNIT = "gen:2-1"


def _unit(document: CaseDocument) -> Any:
    state = opened(document)
    assert state.keys is not None
    assert not state.keys.left_out
    return state.keys.generators[UNIT]


@pytest.mark.parametrize("kind", ["GENCLS", "GENROU", "GENROE", "GENSAL", "GENSAE", "GENTRA"])
def test_the_rotor_of_every_machine_is_found_from_its_equations(kind: str) -> None:
    pair = rotor_of(_unit(network(kind)))
    assert pair is not None
    assert len({variable.uid for variable in pair}) == 2


def test_a_converter_has_no_rotor() -> None:
    assert rotor_of(_unit(network("REGCA1"))) is None


@pytest.mark.parametrize("kind", ["AC6A", "ESAC6A", "SEXS"])
def test_a_unit_has_as_many_equations_as_unknowns(kind: str) -> None:
    blocks = _unit(network(kind)).rms_model.get_all_blocks()
    unknown = {v.uid for block in blocks for v in (*block.state_vars, *block.algebraic_vars)}
    assert sum(len(b.state_eqs) + len(b.algebraic_eqs) for b in blocks) == len(unknown)


def _with_models(*models: str) -> CaseDocument:
    """The network of the trials with ``models`` on the unit at bus 2."""
    devices = {
        device.kind: device
        for kind in models
        for device in network(kind).devices
        if device.refs.get("bus") == "bus:2"
        or any(str(ref).endswith((":2", ":3", ":4", ":5")) for ref in device.refs.values())
    }
    base = network(models[0])
    keys = {kind: f"{kind}:{20 + place}" for place, kind in enumerate(models)}
    chosen = []
    for above, kind in pairwise(("", *models)):
        device = devices[kind]
        refs = {
            name: keys[above] if above and name in ("syn", "avr") else ref
            for name, ref in device.refs.items()
        }
        chosen.append(device.model_copy(update={"key": keys[kind], "refs": refs}))
    kept = [device for device in base.devices if device.key.endswith(":1")]
    return base.model_copy(update={"devices": [*kept, *chosen]})


def test_a_salient_pole_unit_with_its_controls_runs_through_a_fault() -> None:
    document = _with_models("GENSAL", "ESAC6A", "PSS2A")
    assert [d.kind for d in document.devices] == ["GENROU", "GENSAL", "ESAC6A", "PSS2A"]
    _t, series = simulate(opened(document), FAULT, until=1.0)
    speed, angle = series[f"rotor_speed|{UNIT}"], series[f"rotor_angle|{UNIT}"]
    assert speed[0] == pytest.approx(1.0, abs=1e-9)
    assert 1e-3 < np.ptp(speed) < 0.05
    # The angle is the integral of the speed, so the two are a pair whatever they are called.
    slope = np.gradient(angle, 1.0 / 120.0)[40:]
    assert slope == pytest.approx(2.0 * np.pi * 60.0 * (speed[40:] - 1.0), abs=0.05)


def test_the_nine_bus_example_with_a_salient_pole_unit_runs_through_a_fault(tmp_path: Path) -> None:
    pytest.importorskip("andes")
    from tensa.core.wrapper import Wrapper

    example = Path(tensa.__file__).parent / "examples" / "cases" / "wscc9.xlsx"
    wrapper = Wrapper(workspace=tmp_path)
    wrapper.load_case(Path(shutil.copy(example, tmp_path)))
    case = CaseDocument.model_validate(exchange_of(wrapper)["document"])
    # The unit at bus 2 with other models in place of its own.
    own = {d.key for d in case.devices if UNIT in d.refs.values()}
    for _ in range(3):
        own |= {d.key for d in case.devices if own & {str(ref) for ref in d.refs.values()}}
    added = _with_models("GENSAL", "ESAC6A", "PSS2A").devices[1:]
    devices = [*(d for d in case.devices if d.key not in own), *added]
    listed = [entry for entry in case.dynamics if entry.key not in own]
    state = opened(case.model_copy(update={"devices": devices, "dynamics": listed}))
    fault = {**FAULT, "bus": "bus:7", "t_clear": 0.25}
    _t, series = simulate(state, fault, until=1.0)
    assert {name for name in series if name.startswith("rotor_speed|")} == {
        f"rotor_speed|gen:{bus}-1" for bus in (1, 2, 3)
    }
    assert 1e-3 < np.ptp(series[f"rotor_speed|{UNIT}"]) < 0.05
    assert series["voltage|bus:7"][-1] > 0.9
    assert state.run_eig(load_model="impedance")["mode_count"] > 0


@pytest.mark.parametrize("kind", ["GENTRA", "CSVGN1", "ST10C", "WTTQA1", "CIM5BL"])
def test_nothing_moves_with_nothing_acting(kind: str) -> None:
    """Each of these moves in VeraGrid by itself: the terminals of the first two start at 1 pu and an
    example of power, the reference of ST10C has no value, the turbine starts at 1 pu of speed
    whatever its control asks for, and the motor gives what it says it draws.
    """
    _t, series = simulate(opened(network(kind)), until=0.5)
    assert max(float(np.ptp(values)) for values in series.values()) < 1e-3


def test_a_fast_exciter_gets_through_a_fault() -> None:
    """Its signal moves by a hundred when the bus sags, more than bounded corrections reach."""
    assert "ESAC1A" in models_with("ESAC1A")
    _t, series = simulate(opened(network("ESAC1A")), FAULT, until=0.5)
    assert float(series["voltage|bus:2"].min()) < 0.8
    assert float(series["voltage|bus:2"][-1]) > 0.9


@pytest.mark.parametrize("kind", ["GENCLS", "SEXS", "EXDC2", "ESAC1A"])
def test_the_modes_of_all_machines_together_are_zero(kind: str) -> None:
    """Nothing in the case fixes the angle, and no governor and no damping holds the speed, so
    the machines can turn, and run faster, all by the same amount."""
    found = opened(network(kind)).run_eig(load_model="impedance")
    sizes = [abs(complex(mode["real"], mode["imag"])) for mode in found["eigenvalues"]]
    assert sizes.count(0.0) == 2
    assert found["damping_ratios"][sizes.index(0.0)] == 1.0
    assert len(found["participation_factors"]) == len(sizes)


def test_a_motor_of_a_load_is_in_the_study() -> None:
    """Its bus sags more through a load step than with the load as an impedance."""
    document = network("CIM5BL")
    without = document.model_copy(
        update={"devices": [d for d in document.devices if d.kind != "CIM5BL"]}
    )
    step = {"kind": "load_step", "target": "load:3-1", "t": 0.1, "p_mw": 105.0, "q_mvar": 27.0}
    dips = []
    for case in (document, without):
        _t, series = simulate(opened(case), step, until=1.0)
        voltage = series["voltage|bus:3"]
        dips.append(voltage[0] - voltage[-1])
    # A motor keeps its power when the voltage falls, and an impedance gives way.
    assert dips[0] > dips[1] > 0.0


def test_a_controller_veragrid_does_not_run_is_left_out_with_the_reason() -> None:
    state = opened(network("TGOV2"))
    assert state.keys is not None and not state.keys.left_out
    told = [note for note in state.notes if "TGOV2" in note]
    assert told == [
        "TGOV2:4: not in the study, since VeraGrid does not run it: VeraGrid shuts the fast valve "
        "of this turbine at the start of every study."
    ]
    _t, series = simulate(state, until=0.2)
    assert max(float(np.ptp(values)) for values in series.values()) < 1e-3


def test_a_unit_of_a_kind_veragrid_does_not_run_gives_its_power_and_the_reason_is_kept() -> None:
    document = network("WT4G1")
    # A meter at the bus of the unit is no model of it, and no run is another without one.
    meter = {"key": "busfreq:2-1", "kind": "BusFreq", "refs": {"bus": "bus:2"}, "params": {}}
    given = document.model_dump(mode="json", by_alias=True)
    state = opened(CaseDocument.model_validate(given | {"devices": [*given["devices"], meter]}))
    assert state.keys is not None
    whys = {row["model"]: row["why"] for row in state.keys.lacking}
    assert "BusFreq" not in whys
    assert "a deep fault is cleared" in whys["WT4G1"]
    assert [unit.key for unit in state.keys.powers] == ["gen:2-1"]
    _t, series = simulate(state, until=0.2)
    assert max(float(np.ptp(values)) for values in series.values()) < 1e-3


def test_what_is_wrong_with_a_unit_put_together_is_said() -> None:
    def unit(unknowns: int, equations: int) -> Any:
        block = SimpleNamespace(
            state_vars=[],
            state_eqs=[],
            algebraic_vars=[SimpleNamespace(uid=i) for i in range(unknowns)],
            algebraic_eqs=[None] * equations,
            children=[],
        )
        block.get_all_blocks = lambda: [block]
        return block

    assert _each_once(unit(3, 3)) is None
    assert _each_once(unit(5, 3)) == (
        "VeraGrid put it together with 2 quantities that nothing gives a value"
    )
    assert _each_once(unit(3, 4)) == "VeraGrid put it together with an equation too many"


def test_a_refusal_names_a_generator_only_where_the_reason_does() -> None:
    generators = {
        f"gen:{bus}-1": SimpleNamespace(
            bus=SimpleNamespace(code=str(bus)), rms_model=SimpleNamespace(name=f"PSSE_{bus}_1_GENROU", empty=lambda: False)
        )
        for bus in (1, 2)
    }
    keys: Any = SimpleNamespace(generators=generators)
    named = str(_model_refusal(keys, "no value for x in PSSE_2_1_GENROU"))
    assert named.startswith("VeraGrid refused generator gen:2-1, ")
    assert str(_model_refusal(keys, "matrix of 12 rows")) == (
        "VeraGrid refused the dynamic models of the case: matrix of 12 rows"
    )


def test_limits_that_cross_in_a_try_of_the_solver_end_the_try_and_not_the_study() -> None:
    """The limits follow the voltage, and Newton's method can try one no network has."""
    row = SimpleNamespace(
        state=0, row=0, lower=lambda x, *_: -x[1], upper=lambda x, *_: x[1]
    )
    stops = _Stops.__new__(_Stops)
    stops._started = True
    stops._solver = SimpleNamespace(_step_discretization=None)
    stops._rows = SimpleNamespace(
        rows=[row],
        fixed_values=None,
        problem=SimpleNamespace(variable_parameters_values=None),
        apply_residual=lambda residual, *_: residual.__setitem__(0, 7.0),
    )
    good, bad = np.zeros(2), np.zeros(2)
    stops.apply_residual(good, np.array([0.0, 1.0]), np.zeros(2), 0.01, 0.0)
    stops.apply_residual(bad, np.array([0.0, -1.0]), np.zeros(2), 0.01, 0.0)
    assert good.tolist() == [7.0, 0.0]
    assert np.isnan(bad).all()


def test_an_expression_that_uses_its_parts_again_is_written_once() -> None:
    """Written out in full, the last of these has two to the power of thirty terms."""
    from VeraGridEngine.Simulations.Rms.numerical import state_limit_residual as rows
    from VeraGridEngine.Utils.Symbolic.symbolic import Const, Var

    x = Var("x")
    part: Any = x
    for _ in range(30):
        part = Const(0.5) * part + Const(0.5) * part
    own = rows.ProceduralExpressionCompiler
    with shared_parts():
        assert rows.ProceduralExpressionCompiler is not own
        compiler = rows.ProceduralExpressionCompiler.__new__(rows.ProceduralExpressionCompiler)
        compiler._kernel_cache = {}
        compiler.render = lambda _variable: "states[0]"
        value = compiler.compile(part)
    assert rows.ProceduralExpressionCompiler is own
    nothing = np.zeros(1)
    assert value(np.array([3.0]), nothing, nothing, 0.0, 0.0) == pytest.approx(3.0)
