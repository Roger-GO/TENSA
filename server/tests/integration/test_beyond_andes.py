"""Models ANDES has no code for: kept in the case, shown, changed and saved as any other, and run
by ANDES as another model or left out of its runs, with a sentence that says which."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import andes
import pytest

from tensa.core.disturbance import AlterSpec, ToggleSpec
from tensa.core.errors import (
    DisturbanceValidationError,
    EigComputationError,
    ElementHasDependentsError,
    ElementNotFoundError,
    ElementValidationError,
)
from tensa.core.wrapper import Wrapper
from tensa.engines.andes.stand_ins import STAND_INS
from tensa.engines.language import kinds
from tensa.engines.language.psse import split_records

_CASES = Path(__file__).resolve().parents[2] / "src" / "tensa" / "examples" / "cases"
_SALIENT = {
    "Tdo1": 6.0, "Tdo2": 0.05, "Tqo2": 0.06, "H": 3.0, "D": 0.0, "Xd": 1.1, "Xq": 0.7, "Xd1": 0.3,
    "Xd2": 0.2, "Xl": 0.1, "S10": 0.1, "S12": 0.4,
}  # fmt: skip


@pytest.fixture
def wrapper(tmp_path: Path) -> Wrapper:
    """WSCC 9 with a salient pole machine at bus 2, an ESAC6A on it and a PSS2A on that."""
    shutil.copy(_CASES / "wscc9.xlsx", tmp_path)
    made = Wrapper(workspace=tmp_path)
    made.load_case(tmp_path / "wscc9.xlsx")
    made.delete_element("GENCLS", 2, cascade=True)
    made.add_element("GENSAL", {"bus": 2, "gen": 2, **_SALIENT})
    made.add_element("ESAC6A", _constants("ESAC6A", syn="GENSAL_1"))
    made.add_element("PSS2A", _constants("PSS2A", avr="ESAC6A_1"))
    return made


def _constants(kind: str, **others: Any) -> dict[str, Any]:
    """A number of its own for every constant of ``kind``, and ``others``."""
    named = [name for name, item in kinds()[kind]["params"].items() if item["type"] != "reference"]
    return {name: round(1 + 0.1 * place, 1) for place, name in enumerate(named)} | others


def _drawn(wrapper: Wrapper) -> dict[str, tuple[str, Any]]:
    seen = wrapper.topology_snapshot()
    entries = [*seen.generators, *seen.loads, *seen.controllers, *seen.others]
    return {entry.key: (entry.kind, entry.idx) for entry in entries if entry.key and "/" in entry.key}


def test_they_are_in_the_case_with_every_constant_and_not_what_stands_for_them(wrapper: Wrapper) -> None:
    drawn = _drawn(wrapper)
    assert drawn["gen:2-1/machine"] == ("GENSAL", "GENSAL_1")
    assert drawn["gen:2-1/exciter"] == ("ESAC6A", "ESAC6A_1")
    assert drawn["gen:2-1/pss"] == ("PSS2A", "PSS2A_1")
    assert not {kind for kind, _ in drawn.values()} & {"GENROU", "SEXS"}
    seen = wrapper.topology_snapshot().controllers
    (exciter,) = [entry for entry in seen if entry.kind == "ESAC6A"]
    given = _constants("ESAC6A", syn="GENSAL_1")
    assert {name: exciter.params[name] for name in given} == given


def test_andes_says_what_it_runs_as_another_model_and_what_it_leaves_out(
    wrapper: Wrapper, caplog: pytest.LogCaptureFixture
) -> None:
    # The case holds them for every engine, so it is a run of ANDES that says it.
    assert "ANDES has no" not in caplog.text
    wrapper.run_eig()
    said = " ".join(record.message for record in caplog.records)
    assert "ANDES has no GENSAL and runs gen:2-1/machine as GENROU" in said
    assert "gen:2-1/pss: ANDES has no model PSS2A" in said


def test_the_stand_in_has_the_constants_of_the_machine(wrapper: Wrapper) -> None:
    system = wrapper._require_loaded()  # noqa: SLF001
    machine = system.GENROU
    assert list(machine.idx.v) == ["GENSAL_1"]
    held = {name: getattr(machine, name).v[0] for name in ("M", "xd", "xq", "xd1", "xq1", "Td10", "Tq10", "S12")}
    assert held == {
        "M": 6.0, "xd": 1.1, "xq": 0.7, "xd1": 0.3, "xq1": 0.3, "Td10": 6.0, "Tq10": 6.0, "S12": 0.4,
    }  # fmt: skip
    assert list(system.SEXS.syn.v) == ["GENSAL_1"]


def test_results_name_the_machine_of_the_case(wrapper: Wrapper) -> None:
    assert wrapper.run_pflow().converged
    book = wrapper.keys()
    assert book.key_of("GENROU", "GENSAL_1") == "gen:2-1/machine"
    assert book.key_of("GENSAL", "GENSAL_1") == "gen:2-1/machine"
    result = wrapper.run_eig()
    assert len(result.eigenvalues) > 0


def test_an_edit_and_its_undo(wrapper: Wrapper) -> None:
    before = wrapper.held
    assert wrapper.edit_element("ESAC6A", "ESAC6A_1", {"Ka": "250"}).params["Ka"] == 250.0
    assert wrapper.held != before
    wrapper.undo_last_edit()
    assert wrapper.held == before


def test_what_hangs_on_a_machine_goes_with_it_and_comes_back(wrapper: Wrapper) -> None:
    before = wrapper.held
    with pytest.raises(ElementHasDependentsError) as refused:
        wrapper.delete_element("GENSAL", "GENSAL_1")
    assert {found["kind"] for found in refused.value.dependents} == {"ESAC6A", "PSS2A"}
    gone = wrapper.delete_element("PV", 2, cascade=True)
    assert {entry.kind for entry in gone.deleted} == {"PV", "GENSAL", "ESAC6A", "PSS2A"}
    wrapper.undo_last_edit()
    assert wrapper.held == before


def test_the_model_andes_runs_is_not_an_element_of_the_case(wrapper: Wrapper) -> None:
    with pytest.raises(ElementNotFoundError):
        wrapper.delete_element("GENROU", "GENSAL_1")
    with pytest.raises(ElementNotFoundError):
        wrapper.edit_element("GENROU", "GENSAL_1", {"D": 1.0})


@pytest.mark.parametrize(
    ("kind", "params", "said"),
    [
        ("GENSAL", {"bus": 2, "gen": 3, **_SALIENT, "H": "heavy"}, "GENSAL.H takes a number"),
        ("GENSAL", {"bus": 2, "gen": 3, **_SALIENT, "H": float("inf")}, "finite"),
        ("GENSAL", {"bus": 2, "gen": 77, **_SALIENT}, "no generator 77. It has 2, 3, 1"),
        ("GENSAL", {"bus": 2, "gen": 3, **{k: v for k, v in _SALIENT.items() if k != "Xq"}}, "without Xq"),
        ("GENSAL", {"idx": "GENSAL_1", "bus": 2, "gen": 3, **_SALIENT}, "already"),
        ("GENSAL", {"bus": 2, "gen": 3, **_SALIENT, "Xq9": 1.0}, "Xq9"),
    ],
)
def test_what_is_refused(wrapper: Wrapper, kind: str, params: dict[str, Any], said: str) -> None:
    before = wrapper.held
    with pytest.raises(ElementValidationError, match=said):
        wrapper.add_element(kind, params)
    assert wrapper.held == before


def test_a_workbook_and_a_psse_file_have_the_models_of_the_case(wrapper: Wrapper, tmp_path: Path) -> None:
    held = wrapper.held
    wrapper.save_case("tensa", str(tmp_path / "saved.xlsx"))
    again = Wrapper(workspace=tmp_path)
    again.load_case(tmp_path / "saved.xlsx")
    assert again.held.document.devices == held.document.devices

    wrapper.save_case("raw", str(tmp_path / "saved.raw"))
    names = {tokens[1] for tokens in split_records((tmp_path / "saved.dyr").read_text(encoding="utf-8"))}
    assert names == {"GENCLS", "GENSAL", "ESAC6A", "PSS2A"}
    back = Wrapper(workspace=tmp_path)
    back.load_case(tmp_path / "saved.raw", [tmp_path / "saved.dyr"])
    machines = [
        {device.key: (device.kind, device.params, device.refs) for device in one.document.devices if device.key.startswith("gen:2-1/")}
        for one in (back.held, held)
    ]
    assert machines[0] == machines[1]


def test_a_file_of_andes_does_not_take_the_place_of_a_case_it_cannot_hold(
    wrapper: Wrapper, tmp_path: Path
) -> None:
    wrapper.save_case("xlsx", str(tmp_path / "for-andes.xlsx"))
    assert any("GENSAL" in note and "GENROU" in note for note in wrapper.save_notes)


def test_a_machine_andes_runs_as_another_model_can_be_tripped(wrapper: Wrapper) -> None:
    wrapper.add_disturbance(ToggleSpec(kind="toggle", model="GENSAL", dev_idx="GENSAL_1", t=0.5))
    for inertia in (3.0, 3.5):
        # The trip is on the run after an edit too, which has another System.
        wrapper.edit_element("GENSAL", "GENSAL_1", {"H": inertia})
        assert wrapper.run_tds(tf=1.0).converged
        machine = wrapper._require_loaded().GENROU  # noqa: SLF001
        assert (machine.u.v[0], machine.M.v[0]) == (0.0, 2 * inertia)


def test_a_change_of_a_constant_reaches_the_one_that_stands_for_it(wrapper: Wrapper) -> None:
    assert {"H", "D", "Xd"} <= set(wrapper.alterable_params("GENSAL"))
    # What an engine does with a change is for the engine: the case takes one of any constant.
    assert "Ka" in wrapper.alterable_params("ESAC6A") and "KS1" in wrapper.alterable_params("PSS2A")

    def after(source: str, method: str, amount: float) -> dict[str, Any]:
        wrapper.clear_disturbances()
        wrapper.add_disturbance(
            AlterSpec(
                kind="alter", model="GENSAL", dev_idx="GENSAL_1", src=source, t=0.5, method=method, amount=amount
            )
        )
        assert wrapper.run_tds(tf=1.0).converged
        alter = wrapper._require_loaded().Alter  # noqa: SLF001
        return {name: getattr(alter, name).v[0] for name in ("model", "dev", "src", "method", "amount")}

    # M is twice H, so a value of H and a step of it are doubled and a factor is not.
    at = {"model": "GENROU", "dev": "GENSAL_1", "src": "M"}
    assert after("H", "=", 4.0) == {**at, "method": "=", "amount": 8.0}
    assert after("H", "+", 1.0) == {**at, "method": "+", "amount": 2.0}
    assert after("H", "*", 1.5) == {**at, "method": "*", "amount": 1.5}


@pytest.mark.parametrize(
    ("model", "idx", "source", "said"),
    [
        ("GENSAL", "GENSAL_1", "Xd1", "no single meaning"),  # both axes take it
        ("ESAC6A", "ESAC6A_1", "Ka", "none of its values"),
        ("PSS2A", "PSS2A_1", "KS1", "ANDES has no model for"),
    ],
)
def test_a_run_refuses_a_change_that_would_do_nothing_in_it(
    wrapper: Wrapper, model: str, idx: str, source: str, said: str
) -> None:
    spec = AlterSpec(kind="alter", model=model, dev_idx=idx, src=source, t=0.5, method="=", amount=1.0)
    wrapper.add_disturbance(spec)
    with pytest.raises(DisturbanceValidationError, match=said):
        wrapper.run_tds(tf=1.0)
    # It is the run that is refused: another engine may have the model.
    assert len(wrapper.list_disturbances()) == 1


def test_a_change_of_what_the_case_does_not_have_is_refused_at_once(wrapper: Wrapper) -> None:
    for idx, source, said in (
        ("GENSAL_7", "H", "It has GENSAL_1"), ("GENSAL_1", "Ka", "no parameter 'Ka'"),
    ):
        spec = AlterSpec(
            kind="alter", model="GENSAL", dev_idx=idx, src=source, t=0.5, method="=", amount=1.0
        )
        with pytest.raises(DisturbanceValidationError, match=said):
            wrapper.add_disturbance(spec)
    assert wrapper.list_disturbances() == []


def test_a_sweep_of_a_constant_is_a_case_with_each_value(wrapper: Wrapper) -> None:
    def modes(result: Any) -> list[complex]:
        return sorted((complex(e.real, e.imag) for e in result.eigenvalues), key=lambda e: (e.real, e.imag))

    low, high = wrapper.run_eig_sweep("GENSAL", "GENSAL_1", "H", [2.0, 6.0]).points
    assert modes(low) != pytest.approx(modes(high), abs=1e-3)
    for value, point in ((2.0, low), (6.0, high)):
        wrapper.edit_element("GENSAL", "GENSAL_1", {"H": value})
        assert modes(point) == pytest.approx(modes(wrapper.run_eig()), abs=1e-8)
    with pytest.raises(EigComputationError, match="does not use its Ka"):
        wrapper.run_eig_sweep("ESAC6A", "ESAC6A_1", "Ka", [1.0])
    with pytest.raises(EigComputationError, match="not in its runs"):
        wrapper.run_eig_sweep("PSS2A", "PSS2A_1", "KS1", [1.0])


def test_the_stand_ins_are_those_of_andes_s_own_reader() -> None:
    """Every model of its table that is loaded as another one is a stand-in here."""
    import yaml

    table = yaml.safe_load((Path(andes.__file__).parent / "io" / "psse-dyr.yaml").read_text("utf-8"))
    assert {name: entry["destination"] for name, entry in table.items() if entry["destination"] != name} == {
        name: stand_in.model for name, stand_in in STAND_INS.items()
    }
