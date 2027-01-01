"""The constants of a case on the base ANDES computes with.

The case document has every constant as the published model has it: a droop, a gain or a limit of
a control is per unit of the rating of the machine, the turbine or the converter it belongs to.
ANDES computes in per unit of the system base. It converts what its models mark with a property
(``System.calc_pu_coeff``), and uses every other number as it stands, so a constant that is a
power, or a gain between a power and a voltage, acts as another number on any system whose base is
not the rating. It also converts some that it should not.

:data:`TAKEN` lists those constants with the quantity each is in ANDES's own equations, and
that gives the number ANDES needs, for any rating and any system base:

* :func:`convert_at_setup` has a System that holds the document's values put them on ANDES's base
  when ``setup()`` converts the rest. Until then, and in ``vin`` after it, the System has the
  document's value, so an edit, a sweep and a table are in the unit of the catalogue.
* :func:`published` reads a System that came from ANDES's own xlsx or JSON file, whose numbers are
  the ones ANDES uses, and :func:`numbers_of_andes` is for writing such a file.

An ``Alter`` writes the converted value, so what it sets or adds goes as the parameter it acts on
does, whether ANDES converts that one or this module.

``s`` below is the rating over the system base, and ``v`` the rated voltage over that of the bus.
A voltage inside a control is on the base of the bus in both, so a gain from volts to a current
goes as a current does.

The limit of a rate needs one step more. ANDES bounds ``T dy/dt`` of a lag where the published
models bound ``dy/dt`` (``RateLimiter`` acts on the equation, and the solver divides by ``T`` after
it), so a rate of the document acts ``1 / T`` times as fast. :data:`RATES` has those constants with
the ``T`` each is multiplied by. A lag with no time constant has no rate, and its limit stays.

One number of ANDES is out of reach: the limited PI controllers of ``REECA1`` and ``REPCA1`` track
their limit with a gain of 2 that is written into the model. Where such a controller turns volts
into a current or a reactive power and stands at its limit, how fast it comes off the limit still
depends on the system base.
"""

from __future__ import annotations

import contextlib
import math
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any

from tensa.engines.andes.own_numbers import take_out

if TYPE_CHECKING:
    from andes.system import System

POWER, PER_POWER, CURRENT, PER_CURRENT = "P", "1/P", "I", "1/I"
IMPEDANCE, ADMITTANCE, NONE = "Z", "1/Z", "1"

#: One of these, or what tells it from the flags of a device.
Quantity = str | Callable[["Ratings", Any, int], str]


@dataclass(frozen=True)
class Taken:
    """Constants of some models of ANDES that are one quantity in its equations, and why."""

    kinds: tuple[str, ...]
    params: tuple[str, ...]
    quantity: Quantity
    why: str


def _value(model: Any, own: str, at: int) -> float:
    value = model.params[own].v[at]
    return math.nan if value is None else float(value)


def _mode_4(own: str) -> Quantity:
    """A stabiliser gain is per unit of machine power only where its input is the power."""
    return lambda _case, model, at: PER_POWER if _value(model, own, at) == 4 else NONE


def _torque_gain(_case: Ratings, model: Any, at: int) -> str:
    return NONE if _value(model, "Tflag", at) == 1 else POWER


def _takes_volts(case: Ratings, model: Any, at: int) -> bool:
    """Whether the electrical control under a plant control takes ``Qext`` for a voltage: its
    reactive loop is on, the voltage goes past the first PI, and the power factor is not held."""
    control, place = case.follow(model, at, ("ree",)) or (None, 0)
    if control is None:
        return False
    return (
        _value(control, "QFLAG", place) == 1
        and _value(control, "VFLAG", place) == 0
        and _value(control, "PFFLAG", place) == 0
    )


def _plant_error(_case: Ratings, model: Any, at: int) -> str:
    return NONE if _value(model, "RefFlag", at) == 1 else POWER


def _plant_output(case: Ratings, model: Any, at: int) -> str:
    return NONE if _takes_volts(case, model, at) else POWER


def _plant_gain(case: Ratings, model: Any, at: int) -> str:
    error, output = _plant_error(case, model, at), _plant_output(case, model, at)
    if error == output:
        return NONE
    return POWER if output == POWER else PER_POWER


_REEC = ("REECA1", "REECA1E", "REECA1G", "REECB1")
_HYGOV = ("HYGOV", "HYGOVDB")

TAKEN: tuple[Taken, ...] = (
    Taken(("IEEEG1",), ("UO", "UC"), POWER, "a rate of the valve, whose position is a power in system p.u."),
    Taken(("IEESGO",), ("K1",), POWER, "a power for a speed deviation"),
    Taken(
        _HYGOV, ("R", "r", "GMAX", "GMIN", "VELM", "qNL"), NONE,
        "the flow follows the gate (1 - h) / Tw, so gate and flow stay per unit of the turbine",
    ),
    Taken(
        ("HYGOV4",), ("Rperm", "Rtemp", "UO", "UC", "PMAX", "PMIN", "qNL", "Hdam"), NONE,
        "the flow follows the gate and the head of the dam, so all of them stay per unit of the turbine",
    ),
    Taken((*_HYGOV, "HYGOV4"), ("At",), POWER, "the power for a flow, which is per unit of the turbine"),
    Taken(("Motor3", "Motor5"), ("c1", "c2", "c3"), POWER, "terms of the load torque, in system p.u."),
    Taken(("ESST3A", "ESST4B"), ("KI",), PER_CURRENT, "a voltage for the current of the machine"),
    Taken(("IEEET3",), ("KI",), PER_CURRENT, "a voltage for the current of the machine"),
    Taken(("ESST3A", "ESST4B"), ("XL",), IMPEDANCE, "an impedance the current of the machine goes through"),
    Taken(("IEEEVC",), ("rc", "xc"), IMPEDANCE, "an impedance the current of the machine goes through"),
    Taken(("IEEEST",), ("KS",), _mode_4("MODE"), "with MODE 4 its input is a power in system p.u."),
    Taken(("ST2CUT",), ("K1",), _mode_4("MODE"), "with MODE 4 its input is a power in system p.u."),
    Taken(("ST2CUT",), ("K2",), _mode_4("MODE2"), "with MODE2 4 its input is a power in system p.u."),
    Taken(("REGCA1", "REGCP1"), ("Rrpwr", "Lvpl1"), CURRENT, "a rate and a limit of the active current"),
    Taken(("REGCA1", "REGCP1"), ("Iqrmax", "Iqrmin"), CURRENT, "a rate of the reactive current"),
    Taken(("REGCA1", "REGCP1"), ("Khv",), CURRENT, "a current for a voltage"),
    Taken(("REGCV1", "REGCV2"), ("kw",), POWER, "a power for a speed deviation"),
    Taken(("REGCV1", "REGCV2"), ("kv",), PER_POWER, "a voltage for a reactive power"),
    Taken(("REGCV1",), ("KpId", "KiId", "KpIq", "KiIq"), PER_CURRENT, "a voltage for a current"),
    Taken(("REGF1", "REGF2", "REGF3"), ("wdrp",), PER_POWER, "a speed for an active power"),
    Taken(("REGF1", "REGF2"), ("Qdrp",), PER_POWER, "a voltage for a reactive power"),
    Taken(("REGF1", "REGF2", "REGF3"), ("KPi", "KIi"), PER_CURRENT, "a voltage for a current"),
    Taken(("REGF1", "REGF2", "REGF3"), ("KPv", "KIv"), CURRENT, "a current for a voltage"),
    Taken(("REGF2",), ("mf", "dd"), POWER, "the inertia and the damping of a balance of powers"),
    Taken(_REEC, ("Kqv", "Kvp", "Kvi"), CURRENT, "a current for a voltage"),
    Taken(_REEC, ("Iqh1", "Iql1"), CURRENT, "a limit of the current injected in a dip"),
    Taken(("REECA1", "REECA1E", "REECA1G"), ("Iqfrz",), CURRENT, "the current injected after a dip"),
    Taken(_REEC, ("Kqp", "Kqi"), PER_POWER, "a voltage for a reactive power"),
    Taken(_REEC, ("dPmax", "dPmin"), POWER, "a rate of the active power"),
    Taken(("REECA1E", "REECA1G"), ("Kf",), POWER, "a power for a speed deviation"),
    Taken(("REECA1E",), ("Kdf",), POWER, "a power for a rate of change of frequency"),
    Taken(("REPCA1",), ("Kp", "Ki"), _plant_gain, "from volts or a reactive power to a reactive power or volts"),
    Taken(("REPCA1",), ("emax", "emin", "dbd1", "dbd2"), _plant_error, "a voltage, or a reactive power with RefFlag 0"),
    Taken(("REPCA1",), ("Qmax", "Qmin"), _plant_output, "a reactive power, or a voltage where the control takes one"),
    Taken(("REPCA1",), ("Kc",), PER_POWER, "a voltage for a reactive power"),
    Taken(("REPCA1",), ("Rc", "Xc"), IMPEDANCE, "an impedance the current of the line goes through"),
    Taken(("REPCA1",), ("Ddn", "Dup"), POWER, "a power for a frequency deviation"),
    Taken(("REPCA1",), ("femax", "femin", "Pmax", "Pmin"), POWER, "a power"),
    Taken(("WTPTA1",), ("Kic", "Kpc", "Kcc"), PER_POWER, "a pitch angle for a power"),
    Taken(("WTPTA1",), ("dthmax", "dthmin"), NONE, "a rate of the pitch angle, in degrees"),
    Taken(("WTARA1",), ("Ka",), POWER, "a power for the square of a pitch angle"),
    Taken(("WTTQA1",), ("Kip", "Kpp"), _torque_gain, "a torque for a speed; with Tflag 1 a torque for a torque"),
)  # fmt: skip

#: The quantity of each such constant, by model and parameter.
QUANTITY: Mapping[tuple[str, str], Quantity] = {
    (kind, own): taken.quantity for taken in TAKEN for kind in taken.kinds for own in taken.params
}

#: The time constant of the lag whose rate each of these limits: a parameter of the device, or a
#: setting of the model where ANDES has the lag of its own and the record none.
RATES: Mapping[tuple[str, str], str] = {
    **{(kind, own): "Tg" for kind in ("REGCA1", "REGCP1") for own in ("Rrpwr", "Iqrmax", "Iqrmin")},
    **{(kind, own): "tpfilt" for kind in _REEC for own in ("dPmax", "dPmin")},
    **{("WTPTA1", own): "Tp" for own in ("dthmax", "dthmin")},
}


def _lag_of_a_rate(model: Any, own: str, at: int) -> float:
    """The time constant ANDES divides a limited rate by, or 1 where it divides by none."""
    name = RATES.get((model.class_name, own))
    if name is None:
        return 1.0
    lag = _value(model, name, at) if name in model.params else float(getattr(model.config, name))
    return lag if lag > 0 else 1.0


#: The references that lead from a control to the machine or converter whose rating it has.
_ON: Mapping[str, tuple[str, ...]] = {
    "Exciter": ("syn",),
    "TurbineGov": ("syn",),
    "DynShaft": ("syn",),
    "PSS": ("avr", "syn"),
    "VoltComp": ("avr", "syn"),
    "RenExciter": ("reg",),
    "RenPlant": ("ree", "reg"),
    "RenGovernor": ("ree", "reg"),
    "RenAerodynamics": ("rego", "ree", "reg"),
    "RenPitch": ("rea", "rego", "ree", "reg"),
    "RenTorque": ("rep", "rea", "rego", "ree", "reg"),
}

#: The group each of these names an element of.
_GROUP = {
    "syn": "SynGen", "avr": "Exciter", "reg": "RenGen", "ree": "RenExciter",
    "rego": "RenGovernor", "rea": "RenAerodynamics", "rep": "RenPitch",
}  # fmt: skip

#: The properties by which ANDES converts a parameter, and those for a device of a DC network.
MARKS = {"power": POWER, "ipower": PER_POWER, "current": CURRENT, "z": IMPEDANCE, "y": ADMITTANCE}
_DC_MARKS = {"r": IMPEDANCE, "g": ADMITTANCE}


# ----- ratings -----


@dataclass(frozen=True)
class Rating:
    """``power`` is the rating over the system base, ``voltage`` the rated voltage over the bus's."""

    power: float
    voltage: float

    def of(self, quantity: str) -> float:
        """What a value on this rating is multiplied by to be on the system base."""
        what = quantity.removeprefix("1/")
        if what == IMPEDANCE:
            ratio = self.voltage**2 / self.power
        else:
            ratio = {POWER: self.power, CURRENT: self.power / self.voltage, NONE: 1.0}[what]
        return 1.0 / ratio if what != quantity else ratio


class Ratings:
    """What the devices of a System are rated at, and the factor of each constant of :data:`TAKEN`.

    It reads the System as it stands, set up or not, and is made for one use of it.
    """

    def __init__(self, ss: Any) -> None:
        self.ss = ss
        self._places: dict[str, dict[Any, tuple[Any, int]]] = {}
        self._ratings: dict[tuple[str, int], Rating | None] = {}

    def place(self, group: str, idx: Any) -> tuple[Any, int] | None:
        """The model of a group (or the model of that name) that holds ``idx``, and where."""
        if group not in self._places:
            groups, models = self.ss.groups, self.ss.models
            held = groups[group].models.values() if group in groups else (models[group],)
            self._places[group] = {own: (model, at) for model in held for at, own in enumerate(model.idx.v)}
        return self._places[group].get(idx)

    def follow(self, model: Any, at: int, path: Sequence[str]) -> tuple[Any, int] | None:
        for name in path:
            found = self.place(_GROUP[name], model.params[name].v[at])
            if found is None:
                return None
            model, at = found
        return model, at

    def rating(self, model: Any, at: int) -> Rating | None:
        """The rating the constants of a device are on: that of the turbine where it gives one, or
        of the machines (a cross-compound turbine has two) or the converter it is on.

        ``None`` where it is connected to nothing the case has. ``setup()`` refuses such a System.
        """
        known = (model.class_name, at)
        if known not in self._ratings:
            self._ratings[known] = self._read(model, at)
        return self._ratings[known]

    def _read(self, model: Any, at: int) -> Rating | None:
        found = self.follow(model, at, _ON.get(model.group, ()))
        if found is None:
            return None
        on, place = found
        power = _value(on, "Sn", place)
        if (second := model.params.get("syn2")) is not None:
            other = self.place(_GROUP["syn"], second.v[at])
            power += _value(other[0], "Sn", other[1]) if other is not None else 0.0
        if "Tn" in model.params and (turbine := _value(model, "Tn", at)) and not math.isnan(turbine):
            power = turbine
        voltage = 1.0
        if "Vn" in on.params:
            bus = self.place("Bus", on.params["bus"].v[place])
            if bus is None:
                return None
            voltage = _value(on, "Vn", place) / _value(bus[0], "Vn", bus[1])
        return Rating(power / float(self.ss.config.mva), voltage)

    def in_a_run(self, model: Any, own: str, at: int) -> float:
        """What the document's value of a constant is multiplied by for ANDES to compute with it."""
        quantity = QUANTITY[(model.class_name, own)]
        if callable(quantity):
            quantity = quantity(self, model, at)
        lag = _lag_of_a_rate(model, own, at)
        if quantity == NONE:
            return lag
        rating = self.rating(model, at)
        return lag if rating is None else lag * rating.of(quantity)

    def by_andes(self, model: Any, own: str, at: int) -> float:
        """What ANDES multiplies the value of a parameter by at ``setup()``, by the property it is
        marked with (``System.calc_pu_coeff``)."""
        param = model.params[own]
        if (mark := next((name for name in MARKS if param.get_property(name)), None)) is not None:
            return self._as_andes_has_it(model, at).of(MARKS[mark])
        if (mark := next((name for name in _DC_MARKS if param.get_property(name)), None)) is not None:
            return self._of_dc(model, at).of(_DC_MARKS[mark])
        return 1.0

    def _as_andes_has_it(self, model: Any, at: int) -> Rating:
        """The rating ANDES converts from: the voltage is that of the device itself, if it has one."""
        rated = self.rating(model, at) if "Sn" in model.__dict__ else None
        power = 1.0 if rated is None else rated.power
        for bus, own in (("bus", "Vn"), ("bus1", "Vn1")):
            if bus in model.__dict__:
                if own not in model.params:
                    break
                found = self.place("Bus", model.params[bus].v[at])
                if found is None:
                    break
                return Rating(power, _value(model, own, at) / _value(found[0], "Vn", found[1]))
        return Rating(power, 1.0)

    def _of_dc(self, model: Any, at: int) -> Rating:
        """The same for a device of a DC network, rated by its voltage and its current."""
        node, own = ("node", "Vdcn") if "node" in model.params else ("node1", "Vdcn1")
        found = self.place("Node", model.params[node].v[at]) if node in model.params else None
        if found is None:
            return Rating(1.0, 1.0)
        base, mva = _value(found[0], "Vdcn", found[1]), float(self.ss.config.mva)
        volts = _value(model, own, at) if own in model.params else base
        amperes = _value(model, "Idcn", at) if "Idcn" in model.params else mva / base
        return Rating(volts * amperes / mva, volts / base)

    def of_a_parameter(self, model: Any, own: str, at: int) -> float:
        """What the document's value of any parameter is multiplied by for a run."""
        taken = (model.class_name, own) in QUANTITY
        return self.in_a_run(model, own, at) if taken else self.by_andes(model, own, at)

    def in_a_file(self, model: Any, own: str, at: int) -> float:
        """What the document's value of a constant is multiplied by to be the number of an xlsx or
        JSON file of ANDES, which ANDES converts by the property of the parameter."""
        return self.in_a_run(model, own, at) / self.by_andes(model, own, at)

    def altered(self, at: int) -> float:
        """What the operand of an ``Alter`` is multiplied by: it acts on the value ANDES computes
        with, and goes as that value does unless it is a factor itself."""
        alter = self.ss.Alter
        attr, method, name = alter.attr.v[at], alter.method.v[at], alter.model.v[at]
        if attr not in (None, "v") or method in ("*", "/"):
            return 1.0
        if name not in self.ss.groups and name not in self.ss.models:
            return 1.0
        found = self.place(name, alter.dev.v[at])
        source = str(alter.src.v[at])
        if found is None or source not in found[0].params:
            return 1.0
        return self.of_a_parameter(found[0], source, found[1])

    def factors(self, of: Callable[[Any, str, int], float]) -> list[tuple[Any, list[float]]]:
        """Each parameter that holds a constant of :data:`TAKEN` with a factor for every device,
        and what the ``Alter`` devices apply."""
        models = self.ss.models
        found = [
            (models[kind].params[own], [of(models[kind], own, at) for at in range(models[kind].n)])
            for kind, own in QUANTITY
            if models[kind].n
        ]
        if (alter := self.ss.Alter).n:
            by = [self.altered(at) for at in range(alter.n)]
            found += [(alter.params[own], by) for own in ("amount", "lb", "ub")]
        return found


# ----- a run -----


def convert_at_setup(ss: System) -> None:
    """Have ``setup()`` put the constants of :data:`TAKEN` on ANDES's base with the others."""
    ss.calc_pu_coeff = partial(_calc_pu_coeff, ss)


def _calc_pu_coeff(ss: Any) -> None:
    import numpy as np

    type(ss).calc_pu_coeff(ss)
    case = Ratings(ss)
    for param, factors in case.factors(case.in_a_run):
        param.set_pu_coeff(np.array(factors, dtype=float))
    take_out(ss)


# ----- a file of ANDES -----


def _rounded(value: float) -> float:
    """``value``, or the number of fifteen digits it misses by no more than rounding."""
    near = float(f"{value:.15g}")
    return near if abs(near - value) <= 4 * math.ulp(value) else value


def _number(value: float, factor: float) -> float:
    """The number a file of ANDES has for a value of the document."""
    return value if factor == 1.0 else _rounded(value * factor)


def _document_value(number: float, factor: float) -> float:
    """The value :func:`_number` gives ``number`` for. A cell of a workbook has sixteen digits of it."""
    if factor == 1.0:
        return number
    value = number / factor
    if f"{_number(short := _rounded(value), factor):.16g}" == f"{number:.16g}":
        return short
    near = (value, math.nextafter(value, math.inf), math.nextafter(value, -math.inf))
    return next((one for one in near if _number(one, factor) == number), value)


def _is_number(value: Any) -> bool:
    return value is not None and not isinstance(value, str) and math.isfinite(value)


def published(ss: System) -> System:
    """``ss``, just read from an xlsx or JSON file of ANDES, with the values of the document."""
    case = Ratings(ss)
    for param, factors in case.factors(case.in_a_file):
        param.v = [
            _document_value(float(value), factor) if _is_number(value) and factor != 1.0 else value
            for value, factor in zip(param.v, factors, strict=True)
        ]
    return ss


@contextlib.contextmanager
def numbers_of_andes(ss: System) -> Iterator[None]:
    """``ss``, built from a document, with the numbers a file of ANDES has, while it is written."""
    import numpy as np

    case = Ratings(ss)
    held: list[tuple[Any, str, Any]] = []
    try:
        for param, factors in case.factors(case.in_a_file):
            # ANDES writes what a System was given, which it keeps in ``vin`` once it is set up.
            where = "v" if param.vin is None else "vin"
            before = getattr(param, where)
            numbers = [
                _number(float(value), factor) if _is_number(value) and factor != 1.0 else value
                for value, factor in zip(before, factors, strict=True)
            ]
            held.append((param, where, before))
            setattr(param, where, np.array(numbers, dtype=before.dtype) if isinstance(before, np.ndarray) else numbers)
        yield
    finally:
        for param, where, before in held:
            setattr(param, where, before)


__all__ = [
    "QUANTITY",
    "TAKEN",
    "Rating",
    "Ratings",
    "Taken",
    "convert_at_setup",
    "numbers_of_andes",
    "published",
]
