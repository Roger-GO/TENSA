"""Changing the open case, for a session on any engine.

The case is TENSA's own document (``tensa.engines.language.held``), and an engine's system is
built from it. This module has what a change of it needs and no engine has a part in: the case
with its log of edits (:class:`CaseEdits`, which the state of a session is one of), the entry of
the log a request amounts to (:func:`add_op`, :func:`edit_op`), what goes with an element that is
deleted (:func:`bound_to`, :func:`require_asked`), and the case as a topology lists it
(:func:`topology_of`).

A value is checked against the catalogue of ``tensa.engines.language``: a number where it has a
number, a reference to an element the case holds. What an engine makes of a value is its own to
say, when its system is built.

The wrapper package builds on this module, so what is used of it here is imported where it is used.
"""

from __future__ import annotations

import ast
import json
import math
from collections import deque
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import asdict
from functools import cache, partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Literal

from tensa.core.edit_log import (
    LABEL_PARAMS,
    AddOp,
    DeleteOp,
    DeviceRef,
    DroppedDisturbance,
    EditOp,
    Op,
    step_of,
)
from tensa.core.errors import (
    ElementHasDependentsError,
    ElementNotFoundError,
    ElementValidationError,
    NoCaseLoadedError,
)
from tensa.core.esd1 import MODEL as ESD1_MODEL
from tensa.core.esd1 import check_values as check_esd1_values
from tensa.core.unit_data import UNIT_MODELS, UNIT_PARAMS, checked_unit_params, params_of, unit_fact
from tensa.engines.andes.events import EVENT_KINDS
from tensa.engines.angle_limits import branches_of
from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    DeviceRecord,
    GeneratorRecord,
    LoadRecord,
)
from tensa.engines.keys import branch_key, bus_key, generator_key, load_key, shunt_key
from tensa.engines.language import kinds
from tensa.engines.language.check import not_there
from tensa.engines.language.ratings import Ratings
from tensa.engines.language.running import dead_buses, runs
from tensa.engines.roles import SHARES

if TYPE_CHECKING:
    from tensa.core.case_events import CaseEvent
    from tensa.core.wrapper.results import (
        DeletedDisturbance,
        FilledValue,
        TopologyEntry,
        TopologySnapshot,
    )
    from tensa.engines.language.held import HeldCase

#: The system a session starts from when it opens no file.
EMPTY_CASE = CaseDocument(name="untitled", base_mva=100.0, freq_hz=60.0)

# Cap on the per-session edit log. An edit past it is refused (see
# ``CaseEdits._require_room_in_edit_log``). A system built element by element
# takes a few entries per bus, so this leaves room for one of a few thousand
# buses, and replaying the whole log stays a fraction of a second.
EDIT_LOG_MAX = 10_000

# Maximum number of dependents, and of disturbances, returned in the 422
# ``DeleteBlockedResponse`` body. The full counts are reported separately as
# ``total`` and ``disturbances_total`` so the UI can render a "Showing 25 of N"
# footer when truncated. 25 is enough to see what a delete would take with it
# on any realistic case.
DELETE_DEPENDENTS_CAP = 25

#: How many states of the case before an edit are kept, so that taking one back is quick.
STATES_KEPT = 100

#: What tells one content of a file from another: its path, its modification time in
#: nanoseconds and its size.
FileStamp = tuple[Path, int, int]

#: The kind that splits a load into its constant impedance, current and power shares.
SPLIT: Final = "ZIP"
#: The lists that describe the blocks of a switched shunt.
BLOCKS: Final = ("gs", "bs", "ns")
_SWITCHED: Final = "ShuntSw"
_MACHINE: Final = "GENROU"
#: The kinds of a network, whose key says where they stand.
_ON_A_BUS: Final = {
    "PV": generator_key,
    "Slack": generator_key,
    "PQ": load_key,
    **{name: shunt_key for name, known in kinds().items() if known["group"] == "StaticShunt"},
}
#: What a machine has one of each kind of.
_ONE_EACH: Final = ("Exciter", "TurbineGov", "PSS")
#: The constants of a record whose layout is not known, in the order the file has them.
_CONSTANTS = "constants"


def file_stamp(path: Path) -> FileStamp:
    """The stamp of a file. One that cannot be read for it (it is about to fail the load anyway)
    stamps as -1, -1."""
    try:
        stat = path.stat()
    except OSError:
        return (path, -1, -1)
    return (path, stat.st_mtime_ns, stat.st_size)


class CaseEdits:
    """The open case of a session, with its log of edits.

    ``_base`` is the case as it was opened and ``_held`` that with ``_edit_log`` made on it, which
    is the one an engine's system is built from. ``_held_before`` has it as it was before each of
    the last edits, newest last, so that taking one back does not make the whole log again.
    ``_redo_log`` has the edits that were taken back, newest last; a new edit empties it.
    A class that is one of these starts with :meth:`_open`.
    """

    _base: HeldCase | None
    _held: HeldCase | None
    _held_before: deque[HeldCase]
    _edit_log: list[Op]
    _redo_log: list[Op]

    @property
    def held(self) -> HeldCase:
        """The open case as TENSA's own document, with the edits of the session."""
        if self._held is None:
            raise NoCaseLoadedError("no case has been loaded")
        return self._held

    def _open(self, base: HeldCase | None) -> None:
        """Make ``base`` the open case, with no edits; ``None`` is no case."""
        self._base = self._held = base
        self._held_before = deque(maxlen=STATES_KEPT)
        self._edit_log = []
        self._redo_log = []

    def _held_after(self, ops: Sequence[Op]) -> HeldCase:
        """The case with ``ops`` made on it: the session's own log, that log and one more, or
        a part of it.

        Raises ``ElementValidationError`` naming the entry that could not be made.
        """
        from tensa.core.wrapper.base import _sanitize_message
        from tensa.engines.language.held import apply_op

        if self._base is None or self._held is None:
            raise NoCaseLoadedError("no case has been loaded")
        ops = list(ops)
        shared = 0
        for ours, theirs in zip(self._edit_log, ops, strict=False):
            if ours is not theirs:
                break
            shared += 1
        back = len(self._edit_log) - shared
        if back == 0:
            held = self._held
        elif back <= len(self._held_before):
            held = self._held_before[-back]
        else:
            held, shared = self._base, 0
        for op in ops[shared:]:
            try:
                held = apply_op(held, op)
            except Exception as exc:  # noqa: BLE001
                step = step_of(op)
                raise ElementValidationError(
                    f"could not replay the {step.op} of {step.model} "
                    f"{step.idx!r}: {_sanitize_message(str(exc))}"
                ) from exc
        return held

    def _move_to(self, held: HeldCase, edit_log: Sequence[Op], redo_log: Sequence[Op]) -> None:
        """Make ``held``, which is the case with ``edit_log`` made on it, the open one."""
        back = len(self._edit_log) - len(edit_log)
        states = list(self._held_before)
        if back > 0:
            states = states[:-back]
        elif back < 0:
            states.append(self.held)
        self._held = held
        self._held_before = deque(states, maxlen=STATES_KEPT)
        self._edit_log = list(edit_log)
        self._redo_log = list(redo_log)

    def _require_room_in_edit_log(self) -> None:
        """Refuse an edit the log has no room to record.

        An entry dropped to make room would change what the next rebuild
        gives (an element back that was deleted, a value back that was
        changed), so the edit is refused instead, before it touches anything.
        """
        if len(self._edit_log) >= EDIT_LOG_MAX:
            raise ElementValidationError(
                f"this session holds {EDIT_LOG_MAX} edits, the most it keeps to "
                "rebuild the system from. Save the case and open the saved file "
                "to go on editing"
            )


# ----- what a request may name -----


def is_beyond(kind: str) -> bool:
    """Whether ``kind`` is one TENSA knows and ANDES has no model for."""
    return kind in kinds() and kinds()[kind]["engines"].get("andes") is None


def require_params(kind: str, params: Iterable[str]) -> None:
    """Refuse a kind of element that cannot be added or changed, and a param it does not have."""
    from tensa.core.wrapper.params import _PARAMS_BY_MODEL, allowed_param_names

    allowed = allowed_param_names(kind)
    if not allowed:
        raise ElementValidationError(
            f"unknown model {kind!r}; supported models: {sorted(_PARAMS_BY_MODEL.keys())}"
        )
    unknown = sorted(set(params) - set(allowed))
    if unknown:
        raise ElementValidationError(
            f"unknown param keys for {kind}: {unknown}; allowed keys: {list(allowed)}"
        )


# ----- an add -----


def with_usual_values(held: HeldCase, kind: str, params: Mapping[str, Any]) -> dict[str, Any]:
    """``params`` of a new element with what the case says of the ones left out.

    - An impedance is per unit of the branch's own ``Sn`` and ``Vn1``. One that is given
      without them is on the base of the system and of the bus it leaves, where the usual
      110 kV and 100 MVA would make another of it. The same goes for a shunt and its bus.
    - What stands on a bus is rated for the voltage of that bus.
    - A device runs at the frequency of the case, where 60 Hz is the usual one.
    - A unit that is given an upper limit alone runs from zero: the usual lower limit is
      -1 pu, with which it could draw 100 MW.
    - ``H`` is the inertia constant of a machine, which is held as ``M`` = 2 H.
    """
    values = dict(params)
    known = kinds()[kind]["params"]
    if kind in UNIT_MODELS and values.get("pmax") is not None and values.get("pmin") is None:
        values["pmin"] = min(0.0, float(edit_number(kind, "pmax", values["pmax"])))
    ends = ("1", "2") if kind == "Line" else ("",) if kind in _ON_A_BUS else ()
    for end in ends:
        bus = held.records.get(held.key_of("Bus", values.get(f"bus{end}")) or "")
        if values.get(f"Vn{end}") is None and isinstance(bus, BusRecord) and bus.vn_kv is not None:
            values[f"Vn{end}"] = bus.vn_kv
    of_the_system = {"fn": held.document.freq_hz}
    if kind in ("Line", ESD1_MODEL) or _ON_A_BUS.get(kind) is shunt_key:
        of_the_system["Sn"] = held.document.base_mva
    for name, value in of_the_system.items():
        if name in known and values.get(name) is None and value is not None:
            values[name] = value
    if kind == _MACHINE and "H" in values:
        values["M"] = 2.0 * float(edit_number(kind, "H", values.pop("H")))
    return values


def add_op(held: HeldCase, kind: str, params: Mapping[str, Any]) -> AddOp:
    """The edit that adds an element of ``kind`` to the case, with its key.

    Refuses what no engine could run: a value that is none, a reference to nothing, a param
    there is no usual value for.
    """
    from tensa.engines.language.held import device_key_for, split_key

    known = kinds()[kind]["params"]
    if not any(item["type"] != "reference" for item in known.values()):
        raise ElementValidationError(
            f"{kind} can be read from a PSS/E file and kept, and not be added here: TENSA does "
            "not have the names of its constants"
        )
    given = {name: value for name, value in params.items() if value is not None or is_beyond(kind)}
    checked = with_usual_values(held, kind, _checked(held, kind, given))
    absent = [
        name for name, item in known.items() if checked.get(name) is None and _is_needed(kind, name, item)
    ]
    if absent:
        raise ElementValidationError(
            f"{kind} cannot be added without {', '.join(absent)}: there is no usual value for "
            f"{'it' if len(absent) == 1 else 'them'}"
        )
    _check_new(held, kind, checked)
    taken = {str(idx) for model, idx in held.handles.values() if model == kind}
    number = _bus_number(held, checked.get("idx")) if kind == "Bus" else None
    idx = checked.get("idx")
    if idx in (None, ""):
        idx = number if number is not None and str(number) not in taken else _free_idx(kind, taken)
    elif str(idx) in taken:
        raise ElementValidationError(f"the case has a {kind} with idx={idx!r} already")
    if number is not None:
        key = _free_place(held, bus_key(number))
    elif kind == "Line":
        one, other = (held.numbers[str(checked[name])] for name in ("bus1", "bus2"))
        key = _place(held, partial(branch_key, one, other), partial(branch_key, other, one))
    elif kind in _ON_A_BUS:
        make = partial(_ON_A_BUS[kind], held.numbers[str(checked["bus"])])
        wanted = str(checked.get("subidx") or "").strip()
        key = make(wanted) if wanted and make(wanted) not in held.handles else _place(held, make)
    elif kind == SPLIT:
        key = split_key(held.key_of("PQ", checked["pq"]) or "")
    else:
        refs = [
            found
            for name, item in known.items()
            if item["type"] == "reference"
            and (found := held.key_of(_points_to(item, checked), checked.get(name)))
        ]
        key = device_key_for(held, kind, idx, refs)
    return AddOp(model=kind, params={**checked, "idx": idx}, key=key, number=number)


def _is_needed(kind: str, name: str, item: Mapping[str, Any]) -> bool:
    """Whether an element of ``kind`` cannot do without a param. ANDES says so of its own; of a
    kind it has no model for, a param with no usual value is one. A branch needs its buses."""
    if name == "u":
        return False
    if is_beyond(kind):
        return item.get("default") is None
    return bool(item.get("required")) or (kind == "Line" and name in ("bus1", "bus2"))


def _bus_number(held: HeldCase, idx: Any) -> int:
    """The number of a new bus: its idx where that is one no bus has, else the first past them."""
    taken = {bus.number for bus in held.document.buses}
    text = str(idx).strip()
    if text.isdigit() and int(text) not in taken:
        return int(text)
    return max(taken, default=0) + 1


def _free_idx(kind: str, taken: Collection[str]) -> str:
    number = 1
    while f"{kind}_{number}" in taken:
        number += 1
    return f"{kind}_{number}"


def _free_place(held: HeldCase, key: str) -> str:
    """``key``, or where an element has it already the first of its kind that is free."""
    number = 2
    wanted = key
    while wanted in held.handles:
        wanted = f"{key}~{number}"
        number += 1
    return wanted


def _place(held: HeldCase, *makers: Any) -> str:
    """The key of the first id on a bus, or circuit between two, that no element has."""
    number = 1
    while any(make(str(number)) in held.handles for make in makers):
        number += 1
    made: str = makers[0](str(number))
    return made


def _check_new(held: HeldCase, kind: str, params: dict[str, Any]) -> None:
    """Refuse the values of a new element that do not go together."""
    if kind == _MACHINE:
        validate_genrou_reactances(params, _usual(kind, GENROU_REACTANCE_NAMES))
    if kind == ESD1_MODEL:
        check_esd1_values({**_usual(kind, kinds()[kind]["params"]), **params})
        _require_own_bus(held, kind, params)
    if kind == _SWITCHED:
        fill_blocks(params)
        require_even_blocks(params)
    if kind == SPLIT:
        require_unsplit(held, params["pq"])
        require_whole(params)
    _require_only_one(held, kind, params, None)
    _require_room(held, kind, params, None)


def _usual(kind: str, names: Iterable[str]) -> dict[str, Any]:
    known = kinds()[kind]["params"]
    return {name: known[name].get("default") for name in names if name in known}


def _require_own_bus(held: HeldCase, kind: str, params: Mapping[str, Any]) -> None:
    """Refuse a device that takes over the output of a generator on another bus."""
    unit = held.records.get(held.key_of("StaticGen", params.get("gen")) or "")
    if isinstance(unit, GeneratorRecord) and held.numbers.get(str(params.get("bus"))) != unit.bus:
        raise ElementValidationError(
            f"{kind} is on bus {params.get('bus')} but its static generator {params.get('gen')} is "
            f"on bus {held.idx_of_bus[unit.bus]}. It takes over that generator's power-flow "
            "output, so the two must be on the same bus."
        )


def _require_only_one(
    held: HeldCase, kind: str, params: Mapping[str, Any], own: str | None
) -> None:
    """Refuse a second exciter, governor or stabiliser of one kind on a machine."""
    if str(kinds()[kind]["group"]) not in _ONE_EACH or params.get("syn") is None:
        return
    machine = held.key_of("SynGen", params["syn"])
    for device in held.document.devices:
        if device.kind == kind and device.key != own and device.refs.get("syn") == machine:
            raise ElementValidationError(
                f"{params['syn']!r} already has a {kind}, and a machine has one of each: delete "
                "that one first"
            )


def _require_room(held: HeldCase, kind: str, params: Mapping[str, Any], own: str | None) -> None:
    """Refuse a model in service that takes over what another one of its generator has already."""
    from tensa.engines.unit_models import require_room, stands_for_unit

    if not stands_for_unit(kind) or params.get("u") == 0:
        return
    unit = held.key_of("StaticGen", params.get("gen"))
    if unit is not None:
        require_room(held.document, unit, kind, params, own)


# ----- an edit -----


def edit_op(held: HeldCase, kind: str, idx: int | str, params: Mapping[str, Any]) -> EditOp:
    """The edit that changes an element of ``kind``."""
    key = held.keys.get((kind, str(idx)))
    if key is None:
        raise ElementNotFoundError(f"no {kind} with idx={idx!r}")
    if fixed := sorted({"idx", "name"} & params.keys()):
        raise ElementValidationError(
            f"editing {fixed[0]!r} is not supported; create a new element instead"
        )
    given = dict(params)
    if kind == SPLIT:
        require_split_shares(given)
        given = with_the_rest_of_the_split(shares_held(held, key), given)
    has = values_of(held, key)
    if kind == _MACHINE:
        given = genrou_edit_params(has, given)
    checked = _checked(held, kind, given)
    after = {**has, **checked}
    if kind == _SWITCHED:
        require_even_blocks({name: after.get(name, 0) for name in BLOCKS})
    if kind == ESD1_MODEL:
        check_esd1_values(after, changed=set(checked))
        if {"bus", "gen"} & checked.keys():
            _require_own_bus(held, kind, after)
    if "syn" in checked:
        _require_only_one(held, kind, after, key)
    if {"gen", "u", *SHARES} & checked.keys():
        _require_room(held, kind, after, key)
    return EditOp(model=kind, idx=held.handles[key][1], params=checked)


def values_of(held: HeldCase, key: str) -> dict[str, Any]:
    """The params of an element, with the usual value of the ones the case does not give."""
    from tensa.engines.language.held import params_with_idx

    kind, params = params_with_idx(held, key)
    usual = _usual(kind, kinds()[kind]["params"])
    return usual | {name: value for name, value in params.items() if value is not None}


def shares_held(held: HeldCase, key: str) -> dict[str, float]:
    """The shares of a load that is split, by the params of its ``ZIP``."""
    from tensa.engines.andes.elements import shares_of

    load = held.records[key.removesuffix("/zip")]
    assert isinstance(load, LoadRecord)
    return dict(shares_of(load, held.network))


def _points_to(item: Mapping[str, Any], params: Mapping[str, Any]) -> str:
    """The kind or the group a reference names an element of; for a ``TimeSeries`` it is beside it."""
    return str(item.get("to") or params.get(item.get("kind_in", ""), ""))


def _checked(held: HeldCase, kind: str, params: Mapping[str, Any]) -> dict[str, Any]:
    """``params`` with every value of the type the catalogue says, and every reference found."""
    known = kinds()[kind]["params"]
    checked: dict[str, Any] = {}
    checked_unit_params(kind, params)
    for name, value in params.items():
        item = known.get(name, {})
        what = item.get("type")
        if name in ("idx", "name") or (kind in UNIT_MODELS and name in UNIT_PARAMS):
            checked[name] = value
        elif what == "reference":
            if value in (None, "") and not _is_needed(kind, name, item):
                checked[name] = None
                continue
            target = _points_to(item, params)
            key = held.key_of(target, value) if target in _targets() else None
            if key is not None:
                checked[name] = held.handles[key][1]
            elif name in LABEL_PARAMS and not item.get("required"):
                # The area, the zone and the owner of a bus are codes of their own.
                checked[name] = value
            else:
                raise ElementValidationError(
                    f"{kind}.{name}: {not_there(held.handles, kind, name, params, value)}"
                )
        elif what == "text":
            checked[name] = value
        elif what == "list":
            checked[name] = _list(kind, name, value)
        else:
            checked[name] = _number(kind, name, value, flag=name == "u" or what == "flag")
    return checked


def _targets() -> set[str]:
    """What a reference can point into: a kind, or a group of kinds."""
    return {*kinds(), *(str(known["group"]) for known in kinds().values()), "ACTopology"}


def _number(kind: str, name: str, value: Any, *, flag: bool) -> float | int | None:
    if value is None or value == "":
        raise ElementValidationError(f"{kind}.{name} needs a value")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ElementValidationError(f"{kind}.{name} takes a number, not {value!r}") from None
    if not math.isfinite(number):
        raise ElementValidationError(f"{kind}.{name} takes a finite number, not {value!r}")
    if flag:
        if number not in (0.0, 1.0):
            raise ElementValidationError(f"{kind}.{name} is 1 for on or 0 for off, not {value!r}")
        return int(number)
    return number


#: What the text of each param that holds a list looks like.
LIST_EXAMPLE = {
    "gs": "[0, 0]",
    "bs": "[0.1, 0.1]",
    "ns": "[2, 2]",
    "fields": "p,q",
    "dests": "Ppf,Qpf",
}


def _list(kind: str, name: str, value: Any) -> str:
    """The text of a list, as the case holds one."""
    try:
        if name in BLOCKS:
            items = [float(item) for item in blocks(value)]
            filled = bool(items) and all(map(math.isfinite, items))
        else:
            filled = any(part.strip() for part in str(value).split(","))
        if not filled:
            raise ValueError("it is empty")
    except (TypeError, ValueError, SyntaxError) as exc:
        raise ElementValidationError(
            f"{kind} param {name!r} must be a list, such as {LIST_EXAMPLE[name]}; got {value!r}"
        ) from exc
    return value if isinstance(value, str) else json.dumps(value)


# ----- the values of a value, shared with the checks of ANDES's own params -----


def edit_number(kind: str, name: str, value: Any) -> Any:
    """The value an edit gives a numeric param, or a 422.

    A number goes through as it is, and so does a boolean (a status switch such
    as ``u`` takes one). A string that reads as a number is turned into it. What
    is not a number, a null, and a value that is not finite are refused: the
    case would fail later, far from the edit that put the value there.
    """
    if isinstance(value, bool):
        return value
    try:
        number = value if isinstance(value, int | float) else float(value)
    except (TypeError, ValueError) as exc:
        raise ElementValidationError(f"{kind} param {name!r} must be a number; got {value!r}") from exc
    if isinstance(number, float) and not math.isfinite(number):
        raise ElementValidationError(f"{kind} param {name!r} must be a finite number; got {value!r}")
    return number


def fill_blocks(params: dict[str, Any]) -> None:
    """Give a new ``ShuntSw`` the block lists the caller left out, in place: the usual ones
    are single numbers, which do not go with lists of several blocks."""
    given = next((params[name] for name in BLOCKS if params.get(name) is not None), None)
    count = 1 if given is None else len(blocks(given))
    for name in ("gs", "bs"):
        if params.get(name) is None:
            params[name] = str([0] * count)
    if params.get("ns") is None:
        params["ns"] = str([1] * count if given is not None else [0])


def blocks(value: Any) -> list[Any]:
    """The items of one block list, given as text or as the number a list of one is."""
    held = ast.literal_eval(value) if isinstance(value, str) else value
    return list(held) if isinstance(held, list | tuple) else [held]


def require_even_blocks(params: Mapping[str, Any]) -> None:
    """Refuse the block lists of a ``ShuntSw`` that are not equally long."""
    lengths = {name: len(blocks(params[name])) for name in BLOCKS}
    if len(set(lengths.values())) > 1:
        told = ", ".join(f"{name} has {length}" for name, length in lengths.items())
        raise ElementValidationError(
            f"gs, bs and ns of a ShuntSw describe the same blocks and must be equally long: {told}"
        )


def require_unsplit(held: HeldCase, load: Any) -> None:
    """Refuse a second split of a load, which would be drawn on top of the first."""
    record = held.records.get(held.key_of("PQ", load) or "")
    if record is not None and getattr(record, "zip", None) is not None:
        raise ElementValidationError(
            f"load {load!r} is split into its ZIP shares already: change those, or delete "
            "them first"
        )


def _split_names(letter: str) -> list[str]:
    """The shares of one power of a load, the one that takes up the rest first."""
    return [f"k{letter}{part}" for part in "piz"]


def require_whole(params: Mapping[str, Any]) -> None:
    """Refuse shares of a load that do not add up to all of it."""
    for letter, power in (("p", "active"), ("q", "reactive")):
        names = _split_names(letter)
        whole = sum(float(edit_number(SPLIT, name, params.get(name) or 0.0)) for name in names)
        if not math.isclose(whole, 100.0, abs_tol=0.01):
            raise ElementValidationError(
                f"the shares of the {power} power ({', '.join(names)}) add up to {whole:g} %; "
                "they have to add up to 100"
            )


def require_split_shares(params: Mapping[str, Any]) -> None:
    """Refuse an edit of a ``ZIP`` that is not of its shares."""
    if fixed := sorted({"pq", "u"} & params.keys()):
        raise ElementValidationError(
            f"the {' and '.join(fixed)} of a ZIP cannot be changed: it is the split of one "
            "load. Delete it to have the load draw a constant power again, and add one to "
            "the other load"
        )


def with_the_rest_of_the_split(held: Mapping[str, Any], params: Mapping[str, Any]) -> dict[str, Any]:
    """An edit of some shares of a load with the others, so that they add up to 100.

    ``held`` has the shares as they are. The constant power share takes up what the given ones
    leave, or, where it is one of them, the constant impedance share.
    """
    whole = dict(params)
    for letter in "pq":
        names = _split_names(letter)
        given = [name for name in names if name in params]
        if not given or len(given) == len(names):
            continue
        rest = next(name for name in (names[0], names[2]) if name not in given)
        others = [name for name in names if name != rest]
        shares = {n: float(edit_number(SPLIT, n, params.get(n, held[n]))) for n in others}
        left = 100.0 - sum(shares.values())
        if left < -0.01:
            raise ElementValidationError(
                f"{', '.join(f'{name} {share:g} %' for name, share in shares.items())} are more "
                f"than the whole load: give {', '.join(names)} together, adding up to 100"
            )
        whole |= {**shares, rest: max(left, 0.0)}
    require_whole(
        {name: whole.get(name, held[name]) for letter in "pq" for name in _split_names(letter)}
    )
    return whole


# GENROU reactance-ordering chains. Standard round-rotor machine physics:
# synchronous > transient > subtransient > leakage, on both axes. No engine
# enforces this when a machine is added; a violation only surfaces later as a
# numerically unstable (or outright wrong) run.
GENROU_REACTANCE_CHAINS: tuple[tuple[str, ...], ...] = (
    ("xd", "xd1", "xd2", "xl"),
    ("xq", "xq1", "xq2", "xl"),
)

# All GENROU reactance params participating in the ordering check.
GENROU_REACTANCE_NAMES: tuple[str, ...] = ("xl", "xd", "xq", "xd1", "xq1", "xd2", "xq2")

def validate_genrou_reactances(
    params: Mapping[str, Any], defaults: Mapping[str, float]
) -> None:
    """Validate GENROU reactance ordering on the user+default merged set.

    ``params`` is the user's (whitelisted) add-element payload; ``defaults``
    maps each reactance name to the usual value that applies when the user
    omitted it. The merged values must satisfy the d-axis chain
    ``xd > xd1 > xd2 > xl`` and the q-axis chain ``xq > xq1 > xq2 > xl``.

    The danger scenario this protects against: a researcher enters textbook
    *transient* values (e.g. ``xd1=0.0608``) without the subtransient set, so
    the usual values (``xd2=0.3``) silently violate the ordering and the TDS
    goes numerically unstable. The error message names the offending pair,
    flags which value is a silent default, and says how to fix it.

    Raises :class:`ElementValidationError` (→ HTTP 422) on violation.
    """
    merged: dict[str, float] = {}
    user_set: set[str] = set()
    for name in GENROU_REACTANCE_NAMES:
        if name in params and params[name] is not None:
            try:
                merged[name] = float(params[name])
            except (TypeError, ValueError) as exc:
                raise ElementValidationError(
                    f"GENROU param {name!r} must be a number; "
                    f"got {params[name]!r}"
                ) from exc
            user_set.add(name)
        else:
            merged[name] = float(defaults.get(name, 0.0))

    for chain in GENROU_REACTANCE_CHAINS:
        for hi, lo in zip(chain, chain[1:], strict=False):
            if merged[hi] > merged[lo]:
                continue
            chain_str = " > ".join(chain)
            silent_defaults = [n for n in (hi, lo) if n not in user_set]
            if silent_defaults:
                origin = (
                    f" ({' and '.join(silent_defaults)} "
                    f"{'is the usual value' if len(silent_defaults) == 1 else 'are the usual values'} "
                    "because you did not set "
                    f"{'it' if len(silent_defaults) == 1 else 'them'})"
                )
            else:
                origin = ""
            raise ElementValidationError(
                f"GENROU reactances must satisfy {chain_str}; "
                f"got {hi}={merged[hi]:g} <= {lo}={merged[lo]:g}{origin}. "
                "Set xd2/xq2 (and Td10/Td20/Tq10/Tq20 as needed) explicitly "
                "to match your machine data, or leave the whole reactance "
                "set at defaults."
            )


def validate_genrou_reactance_edit(
    current: Mapping[str, float], edits: Mapping[str, Any]
) -> None:
    """Refuse an edit that breaks the GENROU reactance ordering.

    ``current`` holds the machine's reactances as it has them; ``edits`` is the
    edit's params. Only an ordering the edit takes part in is checked, so a case
    whose data already breaks a pair elsewhere does not block an unrelated
    change. A reactance given as null is an error, not a value to skip: the
    machine would hold it as null and the next edit would fail on it. Raises
    :class:`ElementValidationError` (HTTP 422) on a violation, naming the pair.
    """
    merged = dict(current)
    edited: set[str] = set()
    for name in GENROU_REACTANCE_NAMES:
        if name in edits:
            try:
                merged[name] = float(edits[name])
            except (TypeError, ValueError) as exc:
                raise ElementValidationError(
                    f"GENROU param {name!r} must be a number; got {edits[name]!r}"
                ) from exc
            edited.add(name)
    for chain in GENROU_REACTANCE_CHAINS:
        for hi, lo in zip(chain, chain[1:], strict=False):
            if hi not in edited and lo not in edited:
                continue
            if merged[hi] > merged[lo]:
                continue
            raise ElementValidationError(
                f"GENROU reactances must satisfy {' > '.join(chain)}; this edit "
                f"leaves {hi}={merged[hi]:g} <= {lo}={merged[lo]:g}. Change the "
                "other reactances in the same edit, so the set stays in order."
            )


def genrou_edit_params(held: Mapping[str, Any], params: Mapping[str, Any]) -> dict[str, Any]:
    """The params of a GENROU edit as the case holds them. ``held`` has those of the machine.

    The schema offers the inertia constant ``H``, which is held as ``M`` (= 2H). A table that
    lists ``H`` has to be able to write it back, so the edit takes it too. An edit giving both
    ``H`` and ``M`` is refused, since the two say the same thing and could disagree; a caller
    that holds both (the tables do) sends the one that changed. ``H`` must be a number above
    zero. A change to a reactance is checked against the ordering the machine needs (see
    :func:`validate_genrou_reactance_edit`) on the values the machine holds.
    """
    edited = dict(params)
    if "H" in edited:
        if "M" in edited:
            raise ElementValidationError(
                "set the inertia as H or as M (M = 2H), not both in one edit"
            )
        raw_h = edited.pop("H")
        try:
            if isinstance(raw_h, bool):
                raise TypeError("a boolean is not a number")
            h = float(raw_h)
        except (TypeError, ValueError) as exc:
            raise ElementValidationError(
                f"GENROU param 'H' must be a number; got {raw_h!r}"
            ) from exc
        if not math.isfinite(h) or h <= 0.0:
            raise ElementValidationError(
                f"GENROU param 'H' must be a number above zero; got {raw_h!r}"
            )
        edited["M"] = 2.0 * h
    if any(name in edited for name in GENROU_REACTANCE_NAMES):
        current: dict[str, float] = {}
        for name in GENROU_REACTANCE_NAMES:
            try:
                current[name] = float(held[name])
            except (TypeError, ValueError) as exc:
                raise ElementValidationError(
                    f"GENROU {name} holds {held[name]!r}, which is not a number; "
                    "set it to one before changing the reactances"
                ) from exc
        validate_genrou_reactance_edit(current, edited)
    return edited


def check_profile_path(path: Any, folder: Path | None, workspace: Path | None) -> None:
    """Refuse a ``TimeSeries`` whose file is not one of the workspace's. ``folder`` is where a
    relative name is looked for."""
    if path is None:
        return
    file = Path(str(path))
    if not file.is_absolute() and folder is not None:
        file = folder / file
    if workspace is not None:
        try:
            file.resolve().relative_to(workspace.resolve())
        except (OSError, ValueError) as exc:
            raise ElementValidationError(
                "the path of a TimeSeries must be a file of the workspace"
            ) from exc
    if not file.is_file():
        raise ElementValidationError(
            f"the file of the TimeSeries does not exist: {file.name!r}. Upload it first "
            "with POST /sessions/{id}/profiles/upload"
        )


def filled_values(
    before: HeldCase, values: Mapping[str, Mapping[str, Any]]
) -> list[FilledValue]:
    """What a fill puts into the case, each value with what was there."""
    from tensa.core.wrapper.results import FilledValue
    from tensa.engines.language.fill import SYSTEM_KEY, value_of

    return [
        FilledValue(
            key,
            name,
            value,
            value_of(before.document if key == SYSTEM_KEY else before.records[key], name),
        )
        for key, fields in values.items()
        for name, value in fields.items()
    ]


# ----- a delete -----


def bound_to(held: HeldCase, key: str) -> tuple[list[str], list[str]]:
    """What cannot stay in the case without an element: the elements, nearest first, and the
    devices of its events that act on any of them or on the element."""
    from tensa.engines.language.held import dependents_of, split_key

    near: list[str] = []
    record = held.records.get(key)
    if isinstance(record, BusRecord):
        document = held.document
        near = [
            branch.key
            for branch in branches_of(document)
            if record.number in (branch.from_bus, branch.to_bus)
        ]
        near += [unit.key for unit in document.generators if unit.bus == record.number]
        near += [load.key for load in document.loads if load.bus == record.number]
        near += [shunt.key for shunt in document.shunts if shunt.bus == record.number]
    near += [split for one in (key, *near) if (split := split_key(one)) in held.handles]
    elements = [*near, *dependents_of(held, [key, *near])]
    going = {key, *elements}
    acting = {
        str(event["key"])
        for event in held.document.events
        if {event.get("bus"), event.get("target")} & going
    }
    events = [
        name
        for name, (kind, _) in held.handles.items()
        if kind in EVENT_KINDS and _event_of(name) in acting
    ]
    return elements, events


def _event_of(key: str) -> str:
    """The key of the event a device of it goes by."""
    from tensa.engines.andes.events import SECOND

    while key.endswith(SECOND):
        key = key.removesuffix(SECOND)
    return key


def dropped_with(
    log: Sequence[tuple[Any, CaseEvent]], restored: Sequence[CaseEvent], acts: Sequence[bool]
) -> tuple[list[DroppedDisturbance], list[CaseEvent]]:
    """The pending disturbances a delete takes along, and the restored events that stay.

    ``log`` has each pending one with the event it amounts to, and ``acts`` whether it acts on
    something that goes. One a bundle or a snapshot replayed is among ``restored`` as well, and
    leaves that list with it.
    """
    dropped: list[DroppedDisturbance] = []
    kept = list(range(len(restored)))
    for position, ((spec, event), goes) in enumerate(zip(log, acts, strict=True)):
        if not goes:
            continue
        at = next((i for i in kept if restored[i] == event), None)
        if at is not None:
            kept.remove(at)
        dropped.append(DroppedDisturbance(position=position, spec=spec, restored_position=at))
    return dropped, [restored[i] for i in kept]


def put_back(
    op: DeleteOp, log: list[Any], restored: list[CaseEvent], event_of: Callable[[Any], CaseEvent]
) -> None:
    """Put the disturbances a delete dropped back where they stood, in place."""
    for one in sorted(op.dropped, key=lambda d: d.position):
        log.insert(min(one.position, len(log)), one.spec)
    for one in sorted(op.dropped, key=lambda d: d.restored_position or 0):
        if one.restored_position is not None:
            restored.insert(min(one.restored_position, len(restored)), event_of(one.spec))


def require_asked(
    target: DeviceRef,
    elements: Sequence[TopologyEntry],
    events: Sequence[tuple[DeviceRef, DeletedDisturbance]],
    dropped: Sequence[tuple[DroppedDisturbance, DeletedDisturbance]],
    *,
    cascade: bool,
    again: DeleteOp | None,
) -> None:
    """Refuse a delete that would take more than was asked for.

    That is all of it without ``cascade``, and for a redo (``again``) what the delete did not
    take the first time. The refusal lists it, in plain dicts so that it can cross the worker's
    pipe.
    """
    more = list(elements)
    acting = [*(told for _, told in events), *(told for _, told in dropped)]
    if again is not None:
        taken = set(again.devices)
        specs = [one.spec for one in again.dropped]
        more = [entry for entry in elements if (entry.kind, entry.idx) not in taken]
        acting = [told for ref, told in events if ref not in taken]
        for one, told in dropped:
            if one.spec in specs:
                specs.remove(one.spec)
            else:
                acting.append(told)
    elif cascade:
        return
    if more or acting:
        raise ElementHasDependentsError(
            model=target[0],
            idx=target[1],
            dependents=[
                {"idx": e.idx, "name": e.name, "kind": e.kind, "params": dict(e.params)}
                for e in more[:DELETE_DEPENDENTS_CAP]
            ],
            total=len(more),
            disturbances=[asdict(one) for one in acting[:DELETE_DEPENDENTS_CAP]],
            disturbances_total=len(acting),
        )


def deleted_disturbance(
    event: CaseEvent, source: Literal["case", "restored", "committed"], *, fires: bool = True
) -> DeletedDisturbance:
    """An event as a delete reports it. One that never ``fires`` has no time."""
    from tensa.core.wrapper.results import DeletedDisturbance

    return DeletedDisturbance(
        source=source,
        kind=event.kind,
        model=event.model,
        dev_idx=event.dev_idx,
        t=event.t if fires else None,
        name=event.name,
    )


# ----- the case as a topology -----


@cache
def _listed_groups() -> dict[str, str]:
    """What a topology lists the elements of a group among; one of any other group is an ``other``."""
    from tensa.core.wrapper.params import (
        _CONTROLLER_MODEL_NAMES,
        _GENERATOR_MODEL_NAMES,
        _LOAD_MODEL_NAMES,
    )

    named = (
        (_GENERATOR_MODEL_NAMES, "generators"),
        (_LOAD_MODEL_NAMES, "loads"),
        (_CONTROLLER_MODEL_NAMES, "controllers"),
    )
    groups = {"Motor": "loads"}
    for names, listed in named:
        for name in names:
            # The first list that has a kind of the group: a voltage played back is listed among
            # the controllers and is in the group of the machines.
            groups.setdefault(str(kinds()[name]["group"]), listed)
    return groups


def listed_among(kind: str) -> str:
    """The list of a topology a device of ``kind`` is in."""
    from tensa.core.wrapper.params import _CONTROLLER_MODEL_NAMES

    if kind in _CONTROLLER_MODEL_NAMES:
        return "controllers"
    return _listed_groups().get(str(kinds()[kind]["group"]), "others")


def entry_of(
    held: HeldCase, key: str, ratings: Ratings | None = None, dead: Collection[int] | None = None
) -> TopologyEntry:
    """An element as the topology has it, from the case alone. A param the case does not give is
    not among its ``params``. ``dead`` has the buses that are off, for a caller that lists many."""
    from tensa.core.wrapper.results import TopologyEntry
    from tensa.engines.language.element_fields import fields_of
    from tensa.engines.language.held import params_with_idx

    record = held.records[key]
    kind, params = params_with_idx(held, key)
    idx = held.handles[key][1]
    name = str(params.pop("name", idx))
    if isinstance(record, GeneratorRecord) and (fact := unit_fact(record)) is not None:
        params |= params_of(fact)
    values = getattr(record, "values", None)
    if values is not None:
        params[_CONSTANTS] = "; ".join(map(str, values))
    return TopologyEntry(
        idx=idx,
        name=name,
        kind=kind,
        params={
            name: json.dumps(value) if isinstance(value, list) else value
            for name, value in params.items()
            if value is not None
        },
        defaults=taken_instead(
            held,
            kind,
            params,
            (ratings or Ratings(held.document)).of(record) if isinstance(record, DeviceRecord) else {},
        ),
        key=key,
        fields=fields_of(record),
        in_service=runs(record, dead_buses(held.document) if dead is None else dead),
    )


def taken_instead(
    held: HeldCase, kind: str, params: Mapping[str, Any], rated: Mapping[str, Any]
) -> dict[str, Any]:
    """What a run takes for each param of an element the case does not give, by name: what the
    case itself says of it (the frequency, the voltage of the bus of a branch, the rating
    ``rated`` of what a device is connected to) and else the usual value of the catalogue. One
    that has no usual value is not told of."""
    given = {name: value for name, value in params.items() if value is not None}
    known = kinds()[kind]["params"]
    taken = _usual(kind, known) | {**rated} | with_usual_values(held, kind, given)
    return {
        name: value
        for name, value in taken.items()
        if name in known and name not in given and name not in ("idx", "name") and value is not None
    }


def case_events(held: HeldCase) -> dict[str, tuple[CaseEvent, bool]]:
    """The events of the case by the key of the device each goes by, and whether it ever acts:
    not one that is switched off, or whose time is below zero."""
    from tensa.core.case_events import CaseEvent
    from tensa.engines.andes.events import SECOND, event_devices
    from tensa.engines.exchange import as_disturbance

    found: dict[str, tuple[CaseEvent, bool]] = {}
    needed = event_devices(held.document, held.handles)
    for event, acting in zip(held.document.events, needed, strict=True):
        name = event.get("name")
        for at, (kind, params) in enumerate(acting.devices):
            fault = kind == "Fault"
            when = params.get("tf" if fault else "t")
            t = float(when) if when is not None else -1.0
            clears = params.get("tc") if fault else None
            amount = params.get("amount")
            told = CaseEvent(
                source="case",
                kind="fault" if fault else "toggle" if kind == "Toggle" else "alter",
                t=t,
                name=str(name) if name else None,
                tc=float(clears) if clears is not None and float(clears) >= 0 else None,
                model="Bus" if fault else str(params["model"]),
                dev_idx=params["bus" if fault else "dev"],
                src=params.get("src"),
                method=params.get("method"),
                amount=None if amount is None else float(amount),
                disturbance=as_disturbance(event),
            )
            found[str(event["key"]) + SECOND * at] = (told, bool(event.get("in_service", True)) and t >= 0)
    return found


def topology_of(held: HeldCase) -> TopologySnapshot:
    """The open case as a topology lists it, before any run."""
    from tensa.core.wrapper.results import TopologySnapshot
    from tensa.engines.language.held import key_entry, split_key

    document, ratings = held.document, Ratings(held.document)
    dead = dead_buses(document)
    snapshot = TopologySnapshot(
        state="pre-setup",
        buses=[entry_of(held, bus.key, dead=dead) for bus in document.buses],
        lines=[entry_of(held, line.key, dead=dead) for line in document.lines],
        transformers=[entry_of(held, unit.key, dead=dead) for unit in document.transformers],
        generators=[entry_of(held, unit.key, dead=dead) for unit in document.generators],
        loads=[entry_of(held, load.key, dead=dead) for load in document.loads],
        shunts=[entry_of(held, shunt.key, dead=dead) for shunt in document.shunts],
        freq_hz=document.freq_hz,
        base_mva=document.base_mva,
        buses_without_vn=[held.handles[bus.key][1] for bus in document.buses if bus.vn_kv is None],
        events=sorted(
            (event for event, acts in case_events(held).values() if acts), key=lambda event: event.t
        ),
    )
    for load in document.loads:
        if split_key(load.key) in held.handles:
            snapshot.loads.append(_split_entry(held, load, dead))
    for device in document.devices:
        getattr(snapshot, listed_among(device.kind)).append(entry_of(held, device.key, ratings, dead))
    snapshot.has_dynamics = any(
        key_entry(held, device.key).bucket == "dynamic" for device in document.devices
    )
    return snapshot


def entry_at(held: HeldCase, key: str) -> TopologyEntry | None:
    """The entry of an element or of an event of the case, or ``None`` for one it has not."""

    if key in held.records:
        return entry_of(held, key)
    if key in held.handles and held.handles[key][0] in EVENT_KINDS:
        return _event_entry(held, key)
    load = held.records.get(key.removesuffix("/zip"))
    if key not in held.handles or not isinstance(load, LoadRecord):
        return None
    return _split_entry(held, load, dead_buses(held.document))


def _event_entry(held: HeldCase, key: str) -> TopologyEntry | None:
    """An event of the case as the device it goes by."""
    from tensa.core.wrapper.results import TopologyEntry
    from tensa.engines.andes.events import SECOND, event_devices

    kind, idx = held.handles[key]
    needed = event_devices(held.document, held.handles)
    for event, acting in zip(held.document.events, needed, strict=True):
        for at, (_, params) in enumerate(acting.devices):
            if str(event["key"]) + SECOND * at == key:
                given = {name: value for name, value in params.items() if value is not None}
                return TopologyEntry(
                    idx=idx, name=str(event.get("name") or idx), kind=kind, params=given, key=key
                )
    return None


def _split_entry(held: HeldCase, load: LoadRecord, dead: Collection[int]) -> TopologyEntry:
    """The split of a load, which the case has as a field of the load, as the device it is given as."""
    from tensa.core.wrapper.results import TopologyEntry
    from tensa.engines.language.held import split_key

    key = split_key(load.key)
    idx = held.handles[key][1]
    params: dict[str, Any] = {"pq": held.handles[load.key][1], **shares_held(held, key), "u": 1}
    return TopologyEntry(
        idx=idx,
        name=str(idx),
        kind=SPLIT,
        params=params,
        key=key,
        in_service=runs(load, dead),
    )
