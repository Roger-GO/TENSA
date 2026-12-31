"""The case document is the open case, and ANDES's System is built from it.

Two things are held here. A case file that is read, written as a document and built again is
the System ANDES reads from the file, in every parameter. And whatever is done to an open case,
the live System is the one its document builds, the workbook gives the same case back, and
taking every edit back leaves the case as it was read.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from contextlib import nullcontext
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("andes")

from tensa.core.errors import (
    ElementHasDependentsError,
    ElementNotFoundError,
    ElementValidationError,
)
from tensa.core.wrapper import Wrapper
from tensa.core.wrapper.params import allowed_param_names
from tensa.engines.andes.bases import numbers_of_andes
from tensa.engines.andes.build import build_system
from tensa.engines.andes.read import load_system, read_with_andes
from tensa.engines.case_doc import CaseDocument
from tensa.engines.language import kinds
from tensa.engines.language.held import open_case
from tensa.engines.language.saved import open_workbook, save_workbook
from tests._systems import case_files, differences, dynamics_of

pytestmark = pytest.mark.integration

#: Case files that do not come back the same, with why.
_NOT_THE_SAME = {
    "ieee14_zip.json": "the shares of its load add up to 90 %, and the document has them of the whole",
    "ieee14_dyn_only.xlsx": "it names a bus that is not in the file",
    "N44_BC.raw": "its machines have other names, which a test of its own allows for",
}
_GROUP_NAMED = [f"Toggle {idx}: model is 'StaticLoad', not 'PQ'" for idx in (1, 2)]
#: Events that come back said another way, with the same effect: a device named by its group,
#: and a load that takes up 10 MW more and is said to draw 19 MW from then on. A unit that alone
#: meets the balance of its bus has no output of its own: the file's is where ANDES starts from.
_SAID_ANOTHER_WAY = {
    "ieee14_dgprct1.xlsx": _GROUP_NAMED,
    "ieee14_dgprctext.xlsx": _GROUP_NAMED,
    "kundur_islands.json": ["Slack 5: p0 is 7.0, not 0.0"],
    "kundur_islands.xlsx": ["Slack 5: p0 is 7.0, not 0.0"],
    "ieee14_hygov4.xlsx": [
        "Alter LoadRamp_1: method is '+', not '='",
        "Alter LoadRamp_1: amount is 0.1, not 0.19",
    ],
}
_CASES = Path(pytest.importorskip("andes").__file__).parent / "cases"
_FILES = case_files()
_SMALL = [file for file in _FILES if file.stat().st_size < 60_000 and file.name not in _NOT_THE_SAME]


def _name(file: Path) -> str:
    return f"{file.parent.name}/{file.name}"


def _built(held: Any, folder: Path | None) -> Any:
    return build_system(held.document, held.handles, None if folder is None else str(folder)).system


@pytest.mark.parametrize("file", _FILES, ids=_name)
def test_a_case_file_is_the_same_system_through_the_document(file: Path) -> None:
    if file.name in _NOT_THE_SAME:
        pytest.skip(_NOT_THE_SAME[file.name])
    dynamics = dynamics_of(file)
    held = read_with_andes(file, dynamics).held
    text = held.document.model_dump_json(by_alias=True)
    document = CaseDocument.model_validate_json(text)

    built = build_system(document, held.handles, str(file.parent))

    assert built.left_out == []
    want = load_system(file, dynamics, notify=False)
    # A file of ANDES has some constants on the base ANDES computes with, a PSS/E record none.
    with numbers_of_andes(built.system) if not dynamics else nullcontext():
        found = list(differences(want, built.system))
    assert found[:5] == _SAID_ANOTHER_WAY.get(file.name, [])


def test_a_machine_andes_lacks_keeps_its_name_and_its_values() -> None:
    """The Nordic case has GENSAL machines and runs at 50 Hz. ANDES's reader makes each a
    GENROU by name and gives it 60 Hz; TENSA keeps what it is, and what ANDES is given of it
    has the same values under the machine's own name."""
    file = next(file for file in _FILES if file.name == "N44_BC.raw")
    dynamics = dynamics_of(file)
    held = read_with_andes(file, dynamics).held
    want, got = load_system(file, dynamics, notify=False), _built(held, file.parent)
    # A device goes by what it is on: a machine by its generator, a controller by its machine.
    renamed: dict[Any, Any] = {}
    for by in ("gen", "syn", "avr"):
        for name, model in want.models.items():
            other = got.models[name]
            if not model.n or not hasattr(model, by) or (by == "gen" and name != "GENROU"):
                continue
            on = getattr(model, by)
            on.v = [renamed.get(value, value) for value in on.v]
            own_name = dict(zip(getattr(other, by).v, other.idx.v, strict=True))
            renamed |= {idx: own_name[at] for idx, at in zip(model.idx.v, on.v, strict=True)}
            model.idx.v = [renamed[idx] for idx in model.idx.v]
    assert any(old != new for old, new in renamed.items())
    assert {said.split(": ", 1)[-1] for said in differences(want, got)} == {"fn is 60.0, not 50.0"}


class _Editor:
    """Makes edits at random on an open case, the way a client does."""

    def __init__(self, wrapper: Wrapper, seed: int) -> None:
        self.wrapper = wrapper
        self.random = random.Random(seed)
        self.made = 0

    @property
    def system(self) -> Any:
        return self.wrapper._ss  # noqa: SLF001

    def step(self) -> str:
        does: list[Callable[[], str]] = [self.edit] * 5 + [self.add] * 4 + [self.delete] * 2
        does += [self.undo] * 3 + [self.redo] * 2
        try:
            return self.random.choice(does)()
        except (ElementValidationError, ElementHasDependentsError, ElementNotFoundError) as exc:
            assert "replay" not in str(exc)
            return f"refused: {exc}"

    def _pick(self, names: list[str]) -> tuple[str, int] | None:
        here = [name for name in names if self.system.models[name].n]
        if not here:
            return None
        name = self.random.choice(here)
        return name, self.random.randrange(self.system.models[name].n)

    def edit(self) -> str:
        found = self._pick([name for name in self.system.models if allowed_param_names(name)])
        if found is None:
            return "nothing to edit"
        name, at = found
        model = self.system.models[name]
        param = self.random.choice([p for p in allowed_param_names(name) if p in model.params])
        item = kinds()[name]["params"].get(param, {})
        now = model.params[param].v[at]
        if item.get("type") == "flag":
            value: Any = int(not now)
        elif item.get("type") == "number" and isinstance(now, int | float):
            value = float(now) * self.random.choice([0.9, 1.1, 1.25]) if now else 0.02
        else:
            return "nothing to edit"
        self.wrapper.edit_element(name, model.idx.v[at], {param: value})
        return f"edit {name}.{param}"

    def add(self) -> str:
        ss, choose = self.system, self.random.choice
        self.made += 1
        buses = list(ss.Bus.idx.v)
        if not buses:
            self.wrapper.add_element("Bus", {"Vn": 115})
            return "add Bus"
        ends = self.random.sample(buses, 2) if len(buses) > 1 else buses * 2
        units = [(idx, bus) for model in (ss.PV, ss.Slack) for idx, bus in zip(model.idx.v, model.bus.v, strict=True)]
        machines = [*ss.GENROU.idx.v, *ss.GENCLS.idx.v]
        given: dict[str, dict[str, Any]] = {
            "Bus": {"Vn": choose([13.8, 115, 230])},
            "PQ": {"bus": ends[0], "p0": 0.3, "q0": 0.1},
            "PV": {"bus": ends[0], "p0": 0.4, "v0": 1.01, "cost_c1": 12.0},
            "Slack": {"bus": ends[0], "v0": 1.0, "a0": 0.0},
            "Shunt": {"bus": ends[0], "b": 0.1},
            "ShuntSw": {"bus": ends[0], "gs": "[0.,0.]", "bs": "[0.1,0.1]", "ns": "[1,1]"},
        }
        if ends[0] != ends[1]:
            given["Line"] = {"bus1": ends[0], "bus2": ends[1], "r": 0.01, "x": 0.1, "b": 0.02}
        if units:
            unit, bus = choose(units)
            given["GENROU"] = {"bus": bus, "gen": unit, "Sn": 150, "Vn": 13.8, "M": 6, "D": 1}
            given["GENCLS"] = {"bus": bus, "gen": unit, "Sn": 120, "Vn": 13.8, "M": 6}
        if machines:
            given["TGOV1"] = {"syn": choose(machines), "R": 0.05}
            given["EXDC2"] = {"syn": choose(machines)}
        if ss.PQ.n:
            shares = {"kpp": 40, "kpi": 30, "kpz": 30, "kqp": 20, "kqi": 30, "kqz": 50}
            given["ZIP"] = {"pq": choose(list(ss.PQ.idx.v)), **shares}
        name = choose(sorted(given))
        params = given[name]
        if self.random.random() < 0.3:
            params["idx"] = f"new_{self.made}"
        if self.random.random() < 0.3:
            params["name"] = f"Added {self.made}"
        self.wrapper.add_element(name, params)
        return f"add {name}"

    def delete(self) -> str:
        found = self._pick([name for name in self.system.models if name not in ("Summary", "Output")])
        if found is None:
            return "nothing to delete"
        name, at = found
        idx = self.system.models[name].idx.v[at]
        self.wrapper.delete_element(name, idx, cascade=self.random.random() < 0.8)
        return f"delete {name}"

    def undo(self) -> str:
        if not self.wrapper._edit_log:  # noqa: SLF001
            return "nothing to undo"
        self.wrapper.undo_last_edit()
        return "undo"

    def redo(self) -> str:
        if not self.wrapper._redo_log:  # noqa: SLF001
            return "nothing to redo"
        self.wrapper.redo_edit()
        return "redo"


@pytest.mark.parametrize("seed", range(12))
def test_the_system_is_the_one_the_document_builds_whatever_is_done(
    seed: int, tmp_path: Path
) -> None:
    choice = random.Random(seed)
    file = choice.choice(_SMALL) if seed % 4 else None
    wrapper = Wrapper(workspace=tmp_path if file is None else file.parent)
    if file is None:
        wrapper.create_blank()
    else:
        wrapper.load_case(file, addfiles=[str(one) for one in dynamics_of(file)] or None)
    folder = None if file is None else file.parent
    as_read = wrapper.held.document
    editor = _Editor(wrapper, seed)

    done: list[str] = []
    for _ in range(18):
        done.append(editor.step())
        held = wrapper.held
        where = f"{file and file.name} after {done}"
        assert list(differences(editor.system, _built(held, folder)))[:3] == [], where
        listed = {(entry.model, str(entry.idx)): entry.key for entry in wrapper.keys().entries()}
        for handle, key in held.keys.items():
            assert handle[0] in ("Fault", "Toggle", "Alter") or listed[handle] == key, where

    book = tmp_path / "saved.xlsx"
    save_workbook(wrapper.held, book)
    assert open_workbook(book) == wrapper.held, done

    while wrapper._edit_log:  # noqa: SLF001
        wrapper.undo_last_edit()
    assert wrapper.held.document == as_read, done


def test_a_unit_has_the_reactance_of_its_machine_whatever_file_holds_the_machine(
    tmp_path: Path,
) -> None:
    """A fault study reads it of the unit, and a .raw and a workbook keep the machine apart."""
    w = Wrapper(workspace=tmp_path)
    w.load_case(_CASES / "ieee14/ieee14.raw", [_CASES / "ieee14/ieee14.dyr"])
    machines = w.held.network.machines
    assert len(machines) == 5
    units = {unit.key: unit for unit in w.held.document.generators}
    for key, machine in machines.items():
        assert units[key].mbase_mva == machine.params["Sn"]
        assert units[key].x_subtransient_pu == pytest.approx(machine.params["xd2"])
    bare = [unit.model_copy(update={"x_subtransient_pu": None}) for unit in units.values()]
    again = open_case(w.held.document.model_copy(update={"generators": bare}), w.held.handles)
    assert again.document.generators == w.held.document.generators
