"""The dynamic models of one unit together: which stand for it, and what an engine lacks beside them."""

from __future__ import annotations

from typing import Any

import pytest

from tensa.core.case_edits import add_op, edit_op
from tensa.core.errors import ElementValidationError, FillError
from tensa.engines.case_doc import CaseDocument, DeviceRecord
from tensa.engines.lacking import refusal
from tensa.engines.language import kinds
from tensa.engines.language.fill import fill
from tensa.engines.language.held import apply_op, open_case
from tensa.engines.language.plain import plain_document
from tensa.engines.needs import needs_of, view_of
from tensa.engines.sienna.dyr_models import lacking_devices, unfinished_units
from tensa.engines.unit_models import overtaken, stands_for_unit
from tensa.engines.veragrid.beside import incomplete_units
from tests._bare_cases import whole_case, without_machine

UNIT = "gen:2-1"
CONVERTER, CONTROL = f"{UNIT}/converter", f"{UNIT}/control"


def _case(*models: tuple[str, str, dict[str, str]], machine: bool = False) -> CaseDocument:
    """A case with classical machines on the other units, and ``models`` on this one."""
    document = whole_case(machines=True)
    if not machine:
        document = without_machine(document, UNIT)
    more = [DeviceRecord(key=key, kind=kind, refs=refs, params={}) for key, kind, refs in models]
    return document.model_copy(update={"devices": [*document.devices, *more]})


def _converter(kind: str = "REGCA1") -> tuple[str, str, dict[str, str]]:
    return CONVERTER, kind, {"gen": UNIT, "bus": "bus:2"}


def _control(kind: str) -> tuple[str, str, dict[str, str]]:
    return CONTROL, kind, {"reg": CONVERTER}


PLANT = (f"{UNIT}/plant", "REPCA1", {"ree": CONTROL, "line": "branch:1-2-1"})


def _needs(document: CaseDocument, engines: tuple[str, ...]) -> dict[str, Any]:
    needs = needs_of(view_of(plain_document(document)), "eig", engines)
    return {found.id: found for found in (*needs.missing, *needs.conditional, *needs.assumed)}


ALL = ("andes", "sienna", "veragrid")
WITHOUT_CONTROLS = (
    "Generator 1 at Harbour has a converter (REGCA1) and no electrical control or plant control; "
    "Sienna needs REECB1 and REPCA1 beside it"
)


@pytest.mark.parametrize(
    ("models", "said"),
    [
        ((_converter(),), WITHOUT_CONTROLS),
        (
            (_converter(), _control("REECB1")),
            "Generator 1 at Harbour has a converter (REGCA1), an electrical control (REECB1) and no plant "
            "control; Sienna needs REPCA1 beside REGCA1 and REECB1",
        ),
        (
            (_converter(), _control("REECA1")),
            "Generator 1 at Harbour has a converter (REGCA1), an electrical control (REECA1) that Sienna does "
            "not have and no plant control; Sienna needs REECB1 and REPCA1 beside REGCA1",
        ),
        (
            (_converter("REGCP1"), _control("REECB1"), PLANT),
            "Generator 1 at Harbour has a converter (REGCP1) that Sienna does not have, an electrical control "
            "(REECB1) and a plant control (REPCA1); Sienna needs REGCA1 beside REECB1 and REPCA1",
        ),
        ((_converter(), _control("REECB1"), PLANT), None),
    ],
)
def test_what_a_converter_lacks_is_said_alike_in_the_needs_and_in_the_refusal(
    models: tuple[Any, ...], said: str | None
) -> None:
    document = _case(*models)
    needs, rows = _needs(document, ALL), lacking_devices(document)
    # No engine has a unit with a converter for one without a model, and none is offered a machine.
    assert not {"every-machine", "static-units"} & set(needs)
    if said is None:
        assert "sienna-unfinished" not in needs and rows == []
        return
    found = needs["sienna-unfinished"]
    assert (found.detail, found.engines, found.places) == (f"{said}.", ("sienna",), ())
    # What another engine lacks of them it says for itself.
    lacked = needs.get("models-lacking")
    assert lacked is None or lacked.engines == ("veragrid",)
    assert {row["model"] for row in rows} == {kind for _key, kind, _refs in models}
    told = refusal("sienna", rows)
    assert told.startswith(f"{said}. ") and "has no model for" not in told


def test_a_converter_alone_is_enough_for_andes_and_veragrid() -> None:
    lone = _needs(_case(_converter()), ALL)
    assert "veragrid-unfinished" not in lone
    assert not [found for found in lone.values() if found.need == "dynamics" and "andes" in found.engines]
    document = _case(_converter(), (f"{UNIT}/drive", "WTDTA1", {"ree": CONVERTER}))
    found = _needs(document, ALL)["veragrid-unfinished"]
    # The words are those of the run.
    assert found.detail == f"{incomplete_units(document)[UNIT].detail}." and found.engines == ("veragrid",)


def test_a_unit_whose_kinds_sienna_has_none_of_lacks_the_kinds() -> None:
    document = _case(_converter("REGCP1"))
    assert unfinished_units(document) == []
    assert "REGCP1" in _needs(document, ALL)["models-lacking"].detail


def test_a_controller_without_a_machine_asks_for_one() -> None:
    document = _case()
    document.dynamics = [
        *plain_document(document).dynamics,
        type(plain_document(_case(machine=True)).dynamics[0])(
            key=f"{UNIT}/governor", unit=UNIT, role="governor", model="TGOV1"
        ),
    ]
    (found,) = unfinished_units(document)
    assert "a governor (TGOV1) and no machine" in found.said and "GENROU" in found.said


def test_what_stands_for_a_unit_is_read_from_the_catalogue() -> None:
    standing = {kind for kind in kinds() if stands_for_unit(kind)}
    assert {kinds()[kind]["group"] for kind in standing} == {"SynGen", "DG", "RenGen"}


# --- two models for one unit -----------------------------------------------------------------


def test_a_unit_with_a_converter_is_given_no_machine() -> None:
    held = open_case(_case(_converter()))
    with pytest.raises(FillError) as refused:
        fill(held, {UNIT: {"GENCLS.M": 6.0, "GENCLS.xd1": 0.3}})
    (problem,) = refused.value.problems
    assert problem.key == UNIT and f"REGCA1 ({CONVERTER})" in problem.problem
    idx = held.handles[UNIT][1]
    given = {"bus": held.handles["bus:2"][1], "gen": idx, "M": 6.0, "xd1": 0.3}
    with pytest.raises(ElementValidationError, match="REGCA1"):
        add_op(held, "GENCLS", given)
    # One that is out of service takes nothing over.
    assert add_op(held, "GENCLS", {**given, "u": 0}).model == "GENCLS"


def test_two_models_share_a_unit_by_the_shares_they_are_given() -> None:
    held = open_case(_case(_converter()))
    halves = {"gammap": 0.5, "gammaq": 0.5}
    kind, idx = held.handles[CONVERTER]
    held = apply_op(held, edit_op(held, kind, idx, halves))
    given = {"bus": held.handles["bus:2"][1], "gen": held.handles[UNIT][1], "M": 6.0, "xd1": 0.3}
    held = apply_op(held, add_op(held, "GENCLS", {**given, **halves}))
    assert overtaken(held.document) == {}
    with pytest.raises(ElementValidationError, match="the same active power"):
        edit_op(held, kind, idx, {"gammap": 0.8})


def test_a_case_that_comes_with_two_whole_models_is_told_so_for_every_engine() -> None:
    document = _case(_converter(), machine=True)
    needs = needs_of(view_of(plain_document(document)), "tds", ALL)
    (found,) = [one for one in needs.missing if one.id == "models-twice"]
    assert "GENCLS" in found.detail and "REGCA1" in found.detail and found.engines == ()
    # A change that takes less of the unit than before is not held back by the rest.
    held = open_case(document)
    kind, idx = held.handles[CONVERTER]
    assert edit_op(held, kind, idx, {"gammap": 0.7}).params == {"gammap": 0.7}
    # Without one of the two there is nothing to say.
    document.devices = [device for device in document.devices if device.kind != "REGCA1"]
    assert "models-twice" not in _needs(document, ALL)
