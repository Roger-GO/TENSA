"""The constants TENSA converts for ANDES, in what a person reads, writes and saves.

The case document, an edit, a sweep, an event of the case and a PSS/E record have the value of the
published model. An xlsx or JSON file of ANDES has the number ANDES computes with.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tensa.core.disturbance import AlterSpec
from tensa.core.wrapper import Wrapper
from tensa.engines.andes.bases import QUANTITY, RATES, Ratings, convert_at_setup
from tensa.engines.andes.build import build_system
from tensa.engines.andes.read import load_system, read_with_andes
from tensa.engines.case_doc import CaseDocument
from tensa.engines.language.held import HeldCase
from tests._exchange import andes_case
from tests._two_bases import DIP, LOAD_DOWN, LOAD_UP, STEP, Device, document, run, run_system
from tests.integration.test_andes_bases import CASES

pytestmark = pytest.mark.integration

#: Cases that have every way a constant goes to a file: as it is, by the rating, by its square
#: where ANDES converts it the wrong way, and by what a flag says.
_VARIED = ("HYGOV", "IEEEG1", "ESST4B", "IEEEVC", "IEEEST", "REGCV1", "REGF2", "REPCA1-reactive", "WTTQA1-speed")


def _document(name: str, base: float = 100.0) -> CaseDocument:
    return document(base, CASES[name].devices, CASES[name].events)


def _params(case: CaseDocument) -> dict[str, list[dict[str, Any]]]:
    """What the devices of each kind were given."""
    found: dict[str, list[dict[str, Any]]] = {}
    for one in case.devices:
        found.setdefault(one.kind, []).append(one.params)
    return found


def _read(path: Path, *dynamics: Path) -> HeldCase:
    return read_with_andes(path, dynamics).held


def _of_andes(path: Path) -> Any:
    return load_system(path, None)


@pytest.fixture(autouse=True)
def _in_a_folder_of_its_own(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``Wrapper.save_case`` writes where it is told, which for a bare name is the current folder."""
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def opened(tmp_path: Path) -> Callable[[CaseDocument], Wrapper]:
    def open_(case: CaseDocument) -> Wrapper:
        wrapper = Wrapper(workspace=tmp_path)
        wrapper.load_document(case)
        return wrapper

    return open_


@pytest.mark.parametrize("after_a_run", [False, True])
@pytest.mark.parametrize("name", _VARIED)
def test_a_file_of_andes_gives_the_document_back(
    name: str, after_a_run: bool, opened: Callable[[CaseDocument], Wrapper]
) -> None:
    case = _document(name)
    wrapper = opened(case)
    if after_a_run:
        assert wrapper.run_pflow().converged
    for form in ("xlsx", "json"):
        path = wrapper.save_case(form, f"saved.{form}")
        read = _params(_read(path).document)
        for kind, devices in _params(case).items():
            for given, found in zip(devices, read[kind], strict=True):
                assert {own: found[own] for own in given} == given, f"{form} {kind}"


def test_a_file_of_andes_has_the_numbers_of_andes(opened: Callable[[CaseDocument], Wrapper]) -> None:
    """ANDES alone, reading the file TENSA wrote, runs the system of the document."""
    case = _document("REGCA1", 250.0)
    path = opened(case).save_case("xlsx", "saved.xlsx")
    alone = _of_andes(path)
    given = CASES["REGCA1"].devices[0][3]
    # A rate goes with the time constant of its lag, by which ANDES divides what it has limited.
    assert alone.REGCA1.Rrpwr.v[0] == pytest.approx(given["Rrpwr"] * given["Tg"] * 180.0 / 250.0, rel=1e-14)
    assert alone.REGCA1.Volim.v[0] == given["Volim"]
    until = CASES["REGCA1"].until
    assert run_system(alone, until).furthest(run(case, until))[0] < 1e-6


@pytest.mark.parametrize("file", ["ieee14/ieee14_solar.xlsx", "ieee14/ieee14_hygov.xlsx", "ieee14/ieee14_wt3.xlsx"])
def test_a_case_of_andes_computes_as_it_did(file: str) -> None:
    """What the equations of ANDES get is, to the last digits, what they get of its own file."""
    path = andes_case(file)
    own, held = _of_andes(path), _read(path)
    built = build_system(held.document, held.handles, str(path.parent)).system
    own.setup()
    built.setup()
    compared = 0
    for kind, name in QUANTITY:
        want, got = own.models[kind], built.models[kind]
        assert want.n == got.n
        for at, idx in enumerate(want.idx.v):
            there = list(got.idx.v).index(idx)
            assert got.params[name].v[there] == pytest.approx(want.params[name].v[at], rel=1e-14, nan_ok=True)
            compared += 1
    assert compared


#: What moves each limited lag, the state behind it and the base of that state, in MVA.
_RATED: dict[str, tuple[str, dict[str, float], str, float, list[dict[str, Any]], dict[str, Any]]] = {
    "Rrpwr": ("REGCA1", {"Rrpwr": 2.0}, "S0_y", 180.0, [DIP], {}),
    "Iqrmax": ("REECB1-dip", {"Iqrmax": 1.5}, "S1_y", 180.0, [DIP], {}),
    "Iqrmin": ("REECB1-dip", {"Iqrmin": -1.5}, "S1_y", 180.0, [DIP], {"v_set_pu": 0.96}),
    "dPmax": ("REPCA1-low-frequency", {"dPmax": 0.02}, "pfilt_y", 180.0, [LOAD_UP], {}),
    "dPmin": ("REPCA1-high-frequency", {"dPmin": -0.02}, "pfilt_y", 180.0, [LOAD_DOWN], {}),
    "dthmax": ("WTPTA1", {"dthmax": 3.0}, "LG_y", 0.0, [DIP], {}),
    "dthmin": ("WTPTA1", {"dthmin": -3.0}, "LG_y", 0.0, [DIP], {}),
}


@pytest.mark.parametrize("base", [100.0, 250.0])
@pytest.mark.parametrize("name", _RATED)
def test_a_limited_rate_is_the_one_of_the_document(name: str, base: float) -> None:
    """The state moves as fast as the case allows, per second, and no faster."""
    import numpy as np

    case, given, state, rated, events, unit = _RATED[name]
    kind = next(one for one, own in RATES if own == name and any(d[1] == one for d in CASES[case].devices))
    system = build_system(document(base, _with(case, kind, **given), events, **unit)).system
    run_system(system, CASES[case].until)
    at = getattr(system.models[kind], state).a[0]
    speed = np.diff(system.dae.ts.x[:, at]) / STEP * (base / rated if rated else 1.0)
    limit = given[name]
    assert float(np.max(speed * np.sign(limit))) == pytest.approx(abs(limit), rel=1e-3)


def test_an_edit_is_in_the_unit_of_the_document(opened: Callable[[CaseDocument], Wrapper]) -> None:
    wrapper = opened(_document("IEEEG1"))

    def held() -> Any:
        return next(one for one in wrapper.topology_snapshot().controllers if one.kind == "IEEEG1").params["UO"]

    idx = wrapper._ss.IEEEG1.idx.v[0]  # type: ignore[union-attr]
    wrapper.edit_element("IEEEG1", idx, {"UO": 0.05})
    assert held() == 0.05
    wrapper.run_pflow()
    assert held() == 0.05
    assert wrapper._ss.IEEEG1.UO.v[0] == pytest.approx(0.05 * 1.5)  # type: ignore[union-attr]
    # A rating that changes takes what is per unit of it along.
    wrapper.edit_element("IEEEG1", idx, {"Tn": 120.0})
    wrapper.run_pflow()
    assert held() == 0.05
    assert wrapper._ss.IEEEG1.UO.v[0] == pytest.approx(0.05 * 1.2)  # type: ignore[union-attr]


def test_a_sweep_is_in_the_unit_of_the_document(opened: Callable[[CaseDocument], Wrapper]) -> None:
    wrapper = opened(_document("HYGOV"))
    wrapper.run_pflow()
    idx = str(wrapper._ss.HYGOV.idx.v[0])  # type: ignore[union-attr]
    swept = wrapper.run_eig_sweep("HYGOV", idx, "r", [0.3]).points[0]
    case = _document("HYGOV")
    next(one for one in case.devices if one.kind == "HYGOV").params["r"] = 0.3
    fresh = opened(case)
    fresh.run_pflow()
    want = fresh.run_eig()
    key = lambda one: (one.real, one.imag)  # noqa: E731
    for got, one in zip(sorted(swept.eigenvalues, key=key), sorted(want.eigenvalues, key=key), strict=True):
        assert (got.real, got.imag) == pytest.approx((one.real, one.imag), abs=1e-6)


def _with(name: str, kind: str, **changed: Any) -> list[Device]:
    devices = CASES[name].devices
    return [(key, one, refs, {**params, **(changed if one == kind else {})}) for key, one, refs, params in devices]


@pytest.mark.parametrize("base", [100.0, 250.0])
@pytest.mark.parametrize(
    ("kind", "name", "before", "after", "event"),
    [
        ("REGCA1", "Rrpwr", 250.0, 10.0, {"value": 10.0}),
        ("REGCA1", "Rrpwr", 250.0, 10.0, {"value": -240.0, "method": "+"}),
        ("REGCA1", "Rrpwr", 20.0, 10.0, {"value": 0.5, "method": "*"}),
        # One that ANDES converts itself at the start of a run, and would not here.
        ("TGOV1", "VMAX", 1.1, 0.83, {"value": 0.83}),
    ],
)
def test_a_change_during_a_run_is_in_the_unit_of_the_document(
    base: float, kind: str, name: str, before: float, after: float, event: dict[str, Any]
) -> None:
    """A limit that is changed before it acts is the limit the run would have started with."""
    target = next(key for key, one, _, _ in CASES[kind].devices if one == kind)
    change = {"kind": "set", "target": target, "param": name, "t": 0.1, **event}
    happening = [DIP] if kind == "REGCA1" else [LOAD_UP]
    changed = run(document(base, _with(kind, kind, **{name: before}), [change, *happening]), 1.5, [kind])
    # The same steps: the event is there and changes nothing.
    still = {**change, "value": 1.0, "method": "*"}
    given = run(document(base, _with(kind, kind, **{name: after}), [still, *happening]), 1.5, [kind])
    assert changed.hit & {"REGCA1.S0_lim.ur", "TGOV1.LAG_lim.u"}
    assert changed.furthest(given)[0] < 1e-6


def test_a_change_during_a_run_goes_through_a_file_of_andes(opened: Callable[[CaseDocument], Wrapper]) -> None:
    changes = [
        {"kind": "set", "target": "governor", "param": "UO", "t": 0.5, "value": 0.07},
        {"kind": "set", "target": "governor", "param": "PMAX", "t": 0.6, "value": 0.93},
        {"kind": "set", "target": "governor", "param": "UC", "t": 0.7, "value": 1.1, "method": "*"},
    ]
    wrapper = opened(document(250.0, CASES["IEEEG1"].devices, changes))
    path = wrapper.save_case("xlsx", "events.xlsx")
    assert _of_andes(path).Alter.amount.v == pytest.approx([0.07 * 0.6, 0.93 * 0.6, 1.1], rel=1e-14)
    assert [event["value"] for event in _read(path).document.events] == [0.07, 0.93, 1.1]


def test_a_disturbance_of_a_run_is_in_the_unit_of_the_document(opened: Callable[[CaseDocument], Wrapper]) -> None:
    wrapper = opened(_document("IEEEG1"))
    idx = wrapper._ss.IEEEG1.idx.v[0]  # type: ignore[union-attr]
    wrapper.add_disturbance(
        AlterSpec(model="IEEEG1", dev_idx=idx, src="UO", t=0.1, method="=", amount=0.05)
    )
    wrapper.run_pflow()
    wrapper.run_tds(tf=0.2)
    assert wrapper._ss.IEEEG1.UO.v[0] == pytest.approx(0.05 * 1.5)  # type: ignore[union-attr]


def test_a_psse_record_has_the_value_of_the_document(opened: Callable[[CaseDocument], Wrapper]) -> None:
    wrapper = opened(_document("IEEEG1"))
    wrapper.run_pflow()
    path = wrapper.save_case("raw", "saved.raw")
    read = _read(path, path.with_suffix(".dyr")).document
    governor = next(one for one in read.devices if one.kind == "IEEEG1")
    given = CASES["IEEEG1"].devices[2][3]
    # A record has no rating of the turbine: its powers are per unit of the machine.
    ratio = given["Tn"] / CASES["IEEEG1"].devices[0][3]["Sn"]
    assert {name: governor.params[name] for name in given if name != "Tn"} == {
        name: pytest.approx(value * (ratio if name in ("K", "UO", "UC", "PMAX", "PMIN") else 1.0), rel=1e-9)
        for name, value in given.items()
        if name != "Tn"
    }


@pytest.mark.parametrize("name", ["matpower/case14.m", "ieee14/ieee14.json"])
def test_records_beside_any_case_file_are_read(name: str) -> None:
    read = _read(andes_case(name), andes_case("ieee14/ieee14.dyr"))
    assert any(one.kind == "GENROU" for one in read.document.devices)


@pytest.mark.parametrize(
    "file",
    [
        "ieee14/ieee14_shaft5.json", "ieee14/ieee14_hygov4.xlsx", "ieee14/ieee14_wt3.xlsx",
        "ieee14/ieee14_esd1.xlsx", "ieee14/ieee14_shuntsw.json"
    ],
)  # fmt: skip
def test_the_factor_of_andes_is_the_one_andes_applies(file: str) -> None:
    """A change of a parameter ANDES converts goes by its factor, which is worked out before
    ``setup()`` for a file. Every rating is moved off the base first."""
    system = _of_andes(andes_case(file))
    for model in system.models.values():
        for own in ("Sn", "Tn", "Vn", "Vn1", "Vdcn", "Vdcn1", "Idcn"):
            param = model.params.get(own)
            if model.n and type(param).__name__ == "NumParam" and model.class_name not in ("Bus", "Node"):
                param.v = [float(value or 100.0) * (1.1 + 0.3 * at) for at, value in enumerate(param.v)]
    convert_at_setup(system)
    before = Ratings(system)
    found = {
        (model.class_name, own): [before.of_a_parameter(model, own, at) for at in range(model.n)]
        for model in system.models.values()
        for own, param in model.num_params.items()
        if model.n and type(param).__name__ == "NumParam"
    }
    system.setup()
    converted = 0
    for (kind, own), factors in found.items():
        applied = system.models[kind].params[own].pu_coeff
        for at, factor in enumerate(factors):
            by = applied if not getattr(applied, "shape", ()) else applied[at]
            assert factor == pytest.approx(by if not getattr(by, "shape", ()) else by[0], rel=1e-12), f"{kind}.{own}"
            converted += factor != 1.0
    assert converted > 5



