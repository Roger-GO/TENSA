"""A unit and its machine are one thing: what one says of the rating and of the impedance behind
the terminals is what the other has, whatever the voltage and the base of the system are."""

from __future__ import annotations

from typing import Any

import pytest

from tensa.engines.case_doc import validate_case_document
from tensa.engines.language.held import open_case


def _unit(kv: float, base: float, machine: dict[str, Any], **given: Any) -> Any:
    document = validate_case_document(
        {
            "tensa_case": 1, "name": "one unit", "base_mva": base, "freq_hz": 50.0,
            "buses": [{"key": "bus:1", "number": 1, "vn_kv": kv, "type": "ref"}],
            "generators": [
                {"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 1.0, "v_set_pu": 1.0, **given}
            ],
            "devices": [
                {"key": "gen:1-1/machine", "refs": {"bus": "bus:1", "gen": "gen:1-1"}, **machine}
            ],
        }
    )
    return open_case(document).document.generators[0]


@pytest.mark.parametrize("kv", [0.4, 11.0, 110.0, 400.0])
@pytest.mark.parametrize("base", [10.0, 100.0])
@pytest.mark.parametrize(("kind", "name"), [("GENROU", "xd2"), ("GENCLS", "xd1")])
def test_a_machine_without_a_rating_has_that_of_its_unit(
    kv: float, base: float, kind: str, name: str
) -> None:
    machine = {"kind": kind, "params": {name: 0.25, "ra": 0.004}}
    unit = _unit(kv, base, machine, mbase_mva=40.0)
    assert unit.mbase_mva == 40.0
    assert unit.x_subtransient_pu == pytest.approx(0.25)
    assert unit.r_source_pu == pytest.approx(0.004)


def test_a_machine_without_a_resistance_has_that_of_its_unit() -> None:
    machine = {"kind": "GENROU", "params": {"xd2": 0.25}}
    unit = _unit(11.0, 100.0, machine, mbase_mva=40.0, r_source_pu=0.007)
    assert unit.r_source_pu == pytest.approx(0.007)


def test_what_the_machine_says_goes_before_what_its_unit_said() -> None:
    machine = {"kind": "GENCLS", "params": {"xd1": 0.3, "ra": 0.003, "Sn": 50.0, "Vn": 22.0}}
    unit = _unit(11.0, 100.0, machine, mbase_mva=40.0, x_subtransient_pu=0.2, r_source_pu=0.01)
    assert unit.mbase_mva == 50.0
    assert unit.x_subtransient_pu == pytest.approx(0.3 * (22.0 / 11.0) ** 2)
    assert unit.r_source_pu == pytest.approx(0.003 * (22.0 / 11.0) ** 2)
