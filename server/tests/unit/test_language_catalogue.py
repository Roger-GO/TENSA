"""The catalogue of kinds: the file its scripts give, and the unit and base of its parameters."""

from __future__ import annotations

import importlib.util
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from tensa.core.andes_models import ANDES_MODELS
from tensa.engines.andes.bases import (
    CURRENT,
    IMPEDANCE,
    NONE,
    POWER,
    QUANTITY,
    RATES,
    convert_at_setup,
)
from tensa.engines.language import kinds, unit_text
from tensa.engines.language.workbook import _device_columns, _split_header
from tests._repo import REPO_ROOT

pytestmark = pytest.mark.unit

SCRIPTS = REPO_ROOT / "scripts"
#: How every unit of the catalogue is written.
UNITS = {
    "", "p.u.", "s", "s^2", "rad", "deg", "deg/s", "rad/s", "Hz", "%", "kV", "kA", "MVA", "MW", "Mvar", "MWh",
    "p.u./s", "p.u. s", "p.u./rad", "p.u./rad/s", "p.u./deg", "p.u./Hz", "deg/p.u.", "deg/p.u./s", "MW/0.1 Hz",
    "m", "kg/m3",
}  # fmt: skip


@pytest.fixture(scope="module")
def script() -> Iterator[ModuleType]:
    """``scripts/make_catalogue.py``, which finds ``catalogue_units.py`` beside it."""
    before = list(sys.path)
    spec = importlib.util.spec_from_file_location("make_catalogue", SCRIPTS / "make_catalogue.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    yield module
    sys.path[:] = before


def _numbers() -> Iterator[tuple[str, str, dict[str, Any]]]:
    for kind, item in kinds().items():
        for name, param in item["params"].items():
            if param["type"] != "reference":
                yield kind, name, param


def test_a_rebuild_gives_the_file(script: ModuleType) -> None:
    pytest.importorskip("andes")
    pytest.importorskip("VeraGridEngine")
    mappings = sorted(Path.home().glob(".julia/packages/PowerSystems/*/src/parsers/psse_dynamic_mapping.yaml"))
    if not mappings:
        pytest.skip("PowerSystems.jl is not installed, and the catalogue is made from its mapping too")
    held = script.OUT.read_bytes()
    assert held in {script.dump(script.build(mapping)[0]).encode() for mapping in mappings}, (
        "run python scripts/make_catalogue.py and read the difference"
    )


def test_every_parameter_says_what_it_is_and_its_unit() -> None:
    unknown = set()
    for kind, item in kinds().items():
        for name, param in item["params"].items():
            assert param["help"].strip().lower() != name.lower(), f"{kind}.{name}"
            if param["type"] == "reference":
                assert "unit" not in param, f"{kind}.{name}"
            elif "unit" not in param:
                unknown.add(f"{kind}.{name}")
            else:
                assert param["unit"] in UNITS, f"{kind}.{name}"
    # What an Alter changes a value by is in the unit of that value.
    assert unknown == {"Alter.amount", "Alter.lb", "Alter.ub"}
    assert not {name.split(".")[0] for name in unknown} & set(ANDES_MODELS)


def test_the_default_of_a_number_is_a_number() -> None:
    """In quotes it would go into a ``.dyr`` record as a name, which no reader takes as a constant."""
    for kind, name, param in _numbers():
        if param["type"] in ("number", "flag"):
            assert param["default"] is None or type(param["default"]) in (int, float), f"{kind}.{name}"


def test_only_a_per_unit_value_or_an_inertia_has_a_base() -> None:
    bases = Counter()
    for kind, name, param in _numbers():
        if base := param.get("per_unit_of"):
            bases[base.removeprefix("1 / ").split()[0]] += 1
            assert "p.u." in param["unit"] or param["unit"] == "s", f"{kind}.{name}"
    assert set(bases) == {"machine", "turbine", "device", "system"}


def test_the_page_and_the_workbook_say_the_same_unit() -> None:
    for kind, model in ANDES_MODELS.items():
        columns = {column.field: column for column in _device_columns(kind)}
        for param in model.params:
            if param["name"] in ("idx", "name", "u") or param["name"] not in kinds()[kind]["params"]:
                continue
            item = kinds()[kind]["params"][param["name"]]
            if item["type"] == "reference":
                continue
            assert param.get("unit") == unit_text(item, pu="pu"), f"{kind}.{param['name']}"
            assert columns[param["name"]].unit == unit_text(item)


def test_a_header_is_one_column_of_its_sheet_and_gives_its_unit_back() -> None:
    for kind in kinds():
        columns = _device_columns(kind)
        headers = [column.header for column in columns]
        assert len(headers) == len(set(headers)), kind
        for column in columns:
            if column.unit:
                assert _split_header(column.header) == (column.label, column.unit), f"{kind}: {column.header}"


#: Cases of ANDES with machines, a converter, a battery and turbine governors, loaded
#: with ratings that are none of them the system base, so a wrong base gives another factor.
CASES = (
    "ieee14/ieee14_full.xlsx", "ieee14/ieee14_wt3.xlsx", "ieee14/ieee14_esd1.xlsx", "ieee14/ieee14_hygov4.xlsx",
    "ieee14/ieee14_ieesgo.xlsx", "ieee14/ieee14_ieeevc2.xlsx", "ieee14/ieee14_shaft5.json",
    "ieee14/ieee14_solar.xlsx", "ieee14/ieee14_hygov.xlsx", "ieee14/ieee14_esst4b.xlsx", "ieee14/ieee14_ieeet3.xlsx",
)  # fmt: skip


@pytest.mark.parametrize("case", CASES)
def test_a_base_is_the_one_andes_converts_from(case: str) -> None:
    """The factor each value gets is the rating the catalogue names over the system base, whether
    ANDES converts it or TENSA's adapter does, and for a rate the time constant of its lag as well."""
    andes = pytest.importorskip("andes")
    system = andes.load(andes.get_case(case), setup=False, no_output=True, default_config=True)
    ratings = {"SynGen": 137.0, "RenGen": 83.0, "DG": 59.0, "Motor": 41.0, "StaticShunt": 31.0, "ACLine": 71.0}
    for group, rating in ratings.items():
        for model in system.groups[group].models.values():
            model.Sn.v = [rating] * model.n
    # A machine rated for another voltage than its bus.
    system.GENROU.Vn.v[0] *= 1.05
    governors = system.groups["TurbineGov"].models.values()
    for model in (*governors, system.WTTQA1):
        model.Tn.v = [211.0 if index % 2 else 0.0 for index in range(model.n)]
    convert_at_setup(system)
    system.setup()
    checked = Counter[str]()
    for kind, model in system.models.items():
        if not model.n:
            continue
        for name, item in kinds()[kind]["params"].items():
            base = item.get("per_unit_of", "").removeprefix("1 / ").split()
            if not base or base[1] == "DC" or name not in model.params or model.params[name].v.dtype != float:
                continue
            param = model.params[name]
            marked = any(param.get_property(key) for key in ("power", "ipower", "z", "y", "current"))
            if not marked and (kind, name) not in QUANTITY:
                # A value ANDES does not convert is on the system base, or it is not used at all.
                assert base[0] == "system" or kind in ("PV", "Slack"), f"{kind}.{name}"
                continue
            own = _ratings(system, model, base[0])
            ratio = [value / system.config.mva for value in own]
            # All but a power turn on the rated voltage as well, against that of the bus.
            power = {"power": 0, "impedance": 2, "admittance": -2, "current": -1}[base[1]]
            volts = _voltage_ratios(system, model)
            ratio = [
                (1 / share if base[1] == "impedance" else share) * volt**power
                for share, volt in zip(ratio, volts, strict=True)
            ]
            if item["per_unit_of"].startswith("1 / "):
                ratio = [1 / value for value in ratio]
            if (lag := RATES.get((kind, name))) is not None:
                held = model.params[lag].v if lag in model.params else [getattr(model.config, lag)] * model.n
                ratio = [value * time for value, time in zip(ratio, held, strict=True)]
            assert list(param.pu_coeff) == pytest.approx(ratio), f"{case}: {kind}.{name}"
            checked[" ".join(base)] += 1
    assert checked


def _ratings(system: Any, model: Any, base: str) -> list[float]:
    """The power, in MVA or MW, that each device's own per-unit value is on."""
    if base == "system":
        return [float(system.config.mva)] * model.n
    if base == "turbine":
        pairs = zip(model.Tn.v, _rating(system, model), strict=True)
        return [float(turbine) if turbine else machine for turbine, machine in pairs]
    if not hasattr(model, "Sn"):
        return _rating(system, model)
    return [float(value) for value in model.Sn.v]


def _voltage_ratios(system: Any, model: Any) -> list[float]:
    """The rated voltage of each device over that of its bus, 1 for a model that has none."""
    for bus, rated in (("bus", "Vn"), ("bus1", "Vn1")):
        if hasattr(model, bus) and hasattr(model, rated):
            pairs = zip(getattr(model, rated).v, getattr(model, bus).v, strict=True)
            return [float(volts) / float(system.Bus.get("Vn", idx)) for volts, idx in pairs]
    return [1.0] * model.n


def _rating(system: Any, model: Any) -> list[float]:
    """The rating of the machine, or of the converter, that a turbine model belongs to."""
    if hasattr(model, "syn"):
        return [float(system.SynGen.get("Sn", idx)) for idx in model.syn.v]
    if hasattr(model, "ree"):
        return [float(system.RenGen.get("Sn", system.RenExciter.get("reg", idx))) for idx in model.ree.v]
    if hasattr(model, "rego"):
        return [float(system.RenGovernor.get("Sn", idx)) for idx in model.rego.v]
    return [float(value) for value in model.Sngo.v]


#: The unit and the base of a sample, by the publication that defines the model. They are
#: written here by hand and follow from the block diagram: what multiplies s is a time in
#: seconds, what multiplies an integrator is per second. The base ``turbine`` is the machine's
#: where no turbine rating is given.
IEEE_421 = "IEEE Std 421.5-2005, block diagrams and sample data"
PSSE = "PSS/E Model Library, data sheet of the model"
WECC = "WECC solar plant and wind plant dynamic modelling guidelines, parameter tables"
IEEE_1110 = "IEEE Std 1110-2002, and Kundur, Power System Stability and Control, chapter 3"
MILANO = "Milano, Power System Modelling and Scripting, chapters 14 and 15"
PUBLISHED = {
    IEEE_421: {
        "ESDC1A": {"KA": "p.u.", "TA": "s", "TB": "s", "TC": "s", "TE": "s", "TF1": "s", "VRMAX": "p.u."},
        "ESAC1A": {"TR": "s", "KD": "p.u.", "KC": "p.u.", "TF": "s"},
        "ESST1A": {"KA": "p.u.", "KLR": "p.u.", "ILR": "p.u.", "TC1": "s"},
        "ESST4B": {"KPR": "p.u.", "KIR": "p.u./s", "TA": "s", "THETAP": "deg"},
        "AC7B": {"KIR": "p.u./s", "KDR": "p.u. s", "TDR": "s", "TE": "s"},
        "ST6B": {"T_da": "s", "K_ia": "p.u./s", "Tg": "s"},
        "ST5B": {"TC1": "s", "TB2": "s", "T1": "s"},
        "PSS2B": {"TW1": "s", "KS1": "p.u.", "T8": "s", "M": "", "N": "", "VSTMAX": "p.u."},
    },
    PSSE: {
        "SEXS": {"TATB": "", "TB": "s", "K": "p.u.", "EMAX": "p.u."},
        "IEEEST": {"A1": "s", "A2": "s^2", "A6": "s^2", "T5": "s", "KS": "p.u.", "LSMAX": "p.u."},
        "TGOV1": {"R": "p.u., turbine base", "T1": "s", "VMAX": "p.u., turbine base", "Dt": "p.u., turbine base"},
        "IEEEG1": {"K": "p.u., turbine base", "UO": "p.u./s, turbine base", "PMAX": "p.u., turbine base", "K1": "", "T7": "s"},
        "HYGOV": {"r": "p.u.", "VELM": "p.u./s", "At": "p.u., turbine base", "Tw": "s"},
        "GGOV1": {"R": "p.u., turbine base", "ROPEN": "p.u./s", "TRATE": "MW", "KIGOV": "p.u./s", "ASET": "p.u./s"},
        "PIDGOV": {"RPERM": "p.u., machine base", "VELMAX": "p.u./s", "ATW": "", "TW": "s"},
        "GENSAL": {"H": "s, machine base", "Xd": "p.u., machine base", "Tdo1": "s", "S12": ""},
        "COMP": {"Xe": "p.u., machine base"},
        "CSVGN1": {"RMIN": "Mvar", "CBASE": "Mvar", "T5": "s"},
        "DERA1": {"fl": "Hz", "tfl": "s", "I_max": "p.u., device base", "Vrfrac": "", "rrpwr": "p.u./s, device base"},
    },
    WECC: {
        "REGCA1": {"Tg": "s", "Rrpwr": "p.u./s, machine base", "Brkpt": "p.u.", "Iolim": "p.u., machine base",
                   "Iqrmax": "p.u./s, machine base", "Tfltr": "s"},
        "REECA1": {"Vdip": "p.u.", "Thld": "s", "PMAX": "p.u., machine base", "dPmax": "p.u./s, machine base",
                   "Imax": "p.u., machine base", "Iq1": "p.u., machine base", "Kvi": "p.u./s, machine base"},
        "REPCA1": {"Tfltr": "s", "Ki": "p.u./s", "fdbd1": "p.u.", "Vfrz": "p.u."},
        "WTDTA1": {"H": "s, machine base", "Htfrac": "", "Dshaft": "p.u., machine base"},
        "WTPTA1": {"thmax": "deg", "dthmax": "deg/s", "Tp": "s"},
        "WTTQA1": {"p1": "p.u., turbine base", "sp1": "p.u.", "Twref": "s"},
    },
    IEEE_1110: {
        "GENROU": {"xd": "p.u., machine base", "xq2": "p.u., machine base", "ra": "p.u., machine base",
                   "Td10": "s", "Tq20": "s", "M": "s, machine base", "D": "p.u., machine base", "S10": "",
                   "Sn": "MVA", "Vn": "kV", "fn": "Hz"},
    },
    MILANO: {
        "ZIP": {"kpp": "%", "kqz": "%"},
        "FLoad": {"ap": "", "bq": "", "kp": "%"},
        "Motor3": {"rs": "p.u., machine base", "xm": "p.u., machine base", "Hm": "s, machine base"},
        "PQ": {"p0": "p.u., system base", "q0": "p.u., system base"},
    },
}  # fmt: skip


@pytest.mark.parametrize("source", PUBLISHED)
def test_a_unit_is_the_one_of_the_published_model(source: str) -> None:
    for kind, params in PUBLISHED[source].items():
        for name, unit in params.items():
            item = kinds()[kind]["params"][name]
            assert "unit" in item and (unit_text(item) or "") == unit, f"{kind}.{name} by {source}"


def test_the_sample_is_wide_enough() -> None:
    params = [(kind, name) for held in PUBLISHED.values() for kind, names in held.items() for name in names]
    assert len(params) >= 60
    groups = {kinds()[kind]["group"] for kind, _ in params}
    assert {"Exciter", "TurbineGov", "SynGen", "PSS", "RenGen", "RenExciter", "DynLoad"} <= groups


def test_a_constant_the_adapter_converts_has_the_base_of_its_quantity() -> None:
    """One that a flag decides the quantity of has no base of its own, and its text says so."""
    bases = {POWER: " power", CURRENT: " current", IMPEDANCE: " impedance"}
    for (kind, name), quantity in QUANTITY.items():
        item = kinds()[kind]["params"][name]
        base = item.get("per_unit_of", "")
        if callable(quantity):
            assert not base and "is per unit of" in item["help"], f"{kind}.{name}"
        elif quantity == NONE:
            assert not base, f"{kind}.{name}"
        else:
            assert base.startswith("1 / ") == quantity.startswith("1/"), f"{kind}.{name}"
            assert base.endswith(bases[quantity.removeprefix("1/")]), f"{kind}.{name}"
            assert "system" not in base, f"{kind}.{name}"
    assert not [name for _, name, param in _numbers() if "as written" in param["help"]]
