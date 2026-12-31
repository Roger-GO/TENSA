"""The topology of the loaded case: its elements, the events its file defines and the
edits made to it."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from tensa.core.wrapper import ParamValue
from tensa.engines.language import kinds


class TopologyEntry(BaseModel):
    """One element in a topology summary."""

    idx: int | str = Field(
        ...,
        description=(
            "What the element goes by in the case, beside its ``key``. "
            "Used as the stable handle in subsequent operations (e.g., "
            "Fault.bus references this idx)."
        ),
    )
    name: str = Field(..., description="Human-readable name of the element.")
    kind: str = Field(
        ...,
        description=(
            "The kind of the element in TENSA's catalogue (e.g., ``Bus``, ``Line``, ``GENROU``, "
            "``PV``, ``Slack``, ``PQ``)."
        ),
    )
    group: str | None = Field(
        default=None,
        description=(
            "The group of the kind (``Exciter``, ``TurbineGov``, ``RenGen``, "
            "``Motor``), which says what the element is without a list of models. "
            "``null`` for a kind that is in no group."
        ),
    )
    params: dict[str, ParamValue] = Field(
        default_factory=dict,
        description=(
            "Flat dict of model-input parameters for this element (e.g., for "
            "a Bus: ``Vn`` rated voltage in kV, ``vmax``/``vmin`` voltage "
            "limits, ``area``, ``zone``; for a Line: ``r``, ``x``, ``b``, "
            "``g``, ``tap``, ``phi``; for a generator: ``Sn`` rated MVA, "
            "``Vn``, ``bus``, plus model-specific params). The Inspector "
            "Properties tab in the v0.1 UI consumes this dict. Only what the case "
            "states is here; ``defaults`` has the rest."
        ),
    )
    defaults: dict[str, ParamValue] = Field(
        default_factory=dict,
        description=(
            "What a run takes for each parameter the case does not give, by name: the value the "
            "case itself settles (its frequency, the rated voltage of the bus of a branch) or "
            "else the usual value of TENSA's catalogue. A parameter with no usual value is in "
            "neither dict."
        ),
    )
    key: str | None = Field(
        default=None,
        description=(
            "The element's key: a string that names it the same way in every "
            "engine that loads the case (``bus:7``, ``branch:7-8-1``, "
            "``gen:1-1``, ``gen:1-1/exciter``), built from the case by the "
            "rule of section 4 of ``design/multiengine/spec.md``. ``idx`` "
            "stays the handle of the routes. ``null`` where the entry was "
            "built away from the key book."
        ),
    )
    fields: dict[str, ParamValue] = Field(
        default_factory=dict,
        description=(
            "What the case gives of an element of the network, by the case's own names and "
            "units (``p_mw``, ``vn_kv``, ``r_pu``): ``fields`` of ``GET /topology/schema`` "
            "says what each is. A field the case does not give is not there. Empty for any "
            "other element."
        ),
    )
    in_service: bool | None = Field(
        default=None,
        description=(
            "Whether a run has the element: it is in service itself, and so is every bus it "
            "stands on. ``u`` of ``params`` is its own state alone, which it goes back to when "
            "the bus is put back in service. ``null`` for an entry made away from the case."
        ),
    )
    job_id: str | None = Field(
        default=None,
        description=(
            "Job-registry id mirroring the mutation that produced this entry. "
            "Populated only when this ``TopologyEntry`` is the "
            "top-level response of an edit / PMU-add / profile-add routine; "
            "``null`` for nested entries inside a ``TopologySummary``."
        ),
    )

    @model_validator(mode="after")
    def _with_group(self) -> TopologyEntry:
        """The group follows from the model, whichever engine the entry comes from."""
        if self.group is None:
            self.group = kinds().get(self.kind, {}).get("group")
        return self


class CaseEvent(BaseModel):
    """A timed event the next time-domain run applies that the client did not
    schedule: one the case's files define, or one a bundle import or a snapshot
    restore replayed."""

    source: Literal["case", "restored"] = Field(
        ...,
        description=(
            "``case``: a ``Fault``, ``Toggle`` or ``Alter`` device the case "
            "file or one of its add-on files defines. ``restored``: a disturbance a bundle import or a "
            "snapshot restore replayed onto the system."
        ),
    )
    kind: Literal["fault", "toggle", "alter"] = Field(
        ..., description="Which ANDES event model it is."
    )
    t: float = Field(
        ...,
        description=(
            "Time the event starts, in seconds: a fault's ``tf``, otherwise "
            "the time the toggle or alteration fires."
        ),
    )
    name: str | None = Field(
        default=None,
        description=(
            "The device's name in the case file. ``null`` for a restored "
            "disturbance, which has none."
        ),
    )
    tc: float | None = Field(
        default=None,
        description=(
            "Fault only: time the fault is cleared, in seconds. ``null`` when "
            "the case gives none, which leaves the fault on."
        ),
    )
    model: str | None = Field(
        default=None,
        description=(
            "ANDES model of the device the event acts on: ``Bus`` for a fault, "
            "the toggled or altered model otherwise (a group name is possible "
            "in a case file)."
        ),
    )
    dev_idx: int | str | None = Field(
        default=None,
        description="ANDES idx of the device within ``model`` (the bus, for a fault).",
    )
    src: str | None = Field(
        default=None, description="Alter only: the parameter the event changes."
    )
    method: str | None = Field(
        default=None,
        description=(
            "Alter only: how ``amount`` is combined with the parameter's "
            "current value (``=``, ``+``, ``-``, ``*`` or ``/``)."
        ),
    )
    amount: float | None = Field(
        default=None, description="Alter only: the operand applied via ``method``."
    )
    disturbance: dict[str, Any] | None = Field(
        default=None,
        description=(
            "The event in the form of a study document, which names its element by key and has "
            "powers in MW and MVAr. A change of both powers of a load is one of these and two "
            "events. ``null`` for a restored one: ``GET /sessions/{id}/disturbances`` has those."
        ),
    )


class EditStep(BaseModel):
    """One edit to the system made before a run: an element added, changed or
    deleted, or values filled in for an analysis. What ``undo`` and ``redo`` of
    a topology summary name."""

    op: Literal["add", "edit", "delete", "fill"] = Field(
        ..., description="What the edit did to the element."
    )
    model: str = Field(
        ..., description="ANDES model of the element; ``Case`` for a ``fill``."
    )
    idx: int | str | None = Field(
        default=None,
        description="The element's idx; for a ``fill`` the key of the first element it is on.",
    )
    params: list[str] = Field(
        default_factory=list,
        description="``edit`` and ``fill``: the params or fields whose values it changed.",
    )
    also: int = Field(
        default=0,
        ge=0,
        description=(
            "``delete``: how many more devices went with the element because "
            "they depended on it. ``fill``: how many more elements it is on."
        ),
    )


class TopologySummary(BaseModel):
    """Substrate's structural view of the loaded case.

    Some
    fields on individual elements are only populated after setup.
    """

    state: Literal["pre-setup", "committed"] = Field(
        ...,
        description=(
            "``committed`` once something has run on the case as it stands, so "
            "that the results of the last run are its own; ``pre-setup`` before "
            "that, and again after a change of the case. A change can be made in "
            "either state."
        ),
    )
    buses: list[TopologyEntry] = Field(..., description="Bus elements.")
    lines: list[TopologyEntry] = Field(..., description="Line elements.")
    transformers: list[TopologyEntry] = Field(
        ...,
        description=(
            "Transformer elements split out from the ANDES ``Line`` bucket: "
            "a branch with ``tap != 1.0`` or ``phi != 0.0``, one the case "
            "flags as a transformer (``trans``) and one whose two ends are "
            "rated at different voltages (``Vn1`` and ``Vn2``). Pure "
            "transmission lines remain in ``lines``."
        ),
    )
    generators: list[TopologyEntry] = Field(
        ...,
        description="Generator elements (PV, Slack, GENROU, GENCLS, etc.).",
    )
    loads: list[TopologyEntry] = Field(
        ...,
        description=(
            "Load elements: the static ones (``PQ``) and the dynamic ones that take a "
            "static load over in a time-domain run (``ZIP``, ``FLoad``)."
        ),
    )
    shunts: list[TopologyEntry] = Field(
        default_factory=list,
        description=(
            "Shunt elements (capacitors and reactors): ANDES's ``Shunt``, "
            "``ShuntTD`` and the switched ``ShuntSw``; rendered with the IEC 60617 shunt-cap or "
            "shunt-reactor icon depending on the sign of ``b``."
        ),
    )
    controllers: list[TopologyEntry] = Field(
        default_factory=list,
        description=(
            "Dynamic devices that hang on a generating unit: exciters, "
            "governors, stabilizers, voltage compensators and shafts of a "
            "machine, and the converters, plant controls and wind turbine "
            "parts of a renewable plant. A distributed resource "
            "(``PVD1``, ``ESD1``, ``EV1``) is listed here as well: like ``REGCA1`` it "
            "takes over a static generator (its ``gen``) in a time-domain run. "
            "``PMU`` and ``TimeSeries`` devices are here too. ``group`` says which "
            "of these an entry is. Empty "
            "for cases that carry no dynamics addfile (stock IEEE 14 .raw "
            "alone)."
        ),
    )
    others: list[TopologyEntry] = Field(
        default_factory=list,
        description=(
            "Every other device of the case: motors, frequency measurements and "
            "phase-locked loops, the DC network (``Node``, ``R``, ``VSCShunt``), "
            "jumpers, areas, and what is worked out over them (``ACE``, ``COI``). "
            "The diagram does not draw them. A disturbance of the case is in "
            "``events``, not here."
        ),
    )
    freq_hz: float | None = Field(
        default=None,
        description=(
            "System nominal frequency in Hz, as the case sets it: the header "
            "of a PSS/E RAW file, or the ``_config`` section of an xlsx or "
            "json file. A MATPOWER file, and any other case that sets none, "
            "keeps ANDES's default of 60. A per-unit rotor speed ``omega`` "
            "times this is the speed in Hz. ``null`` when the configuration "
            "has no usable value."
        ),
    )
    base_mva: float | None = Field(
        default=None,
        description=(
            "System MVA base, as the case sets it: the header of a PSS/E RAW "
            "file, ``baseMVA`` of a MATPOWER file, or the ``_config`` section "
            "of an xlsx or json file. Any other case, and a blank system, "
            "keeps ANDES's default of 100. A power in per unit on the system "
            "base times this is the power in MW or MVAr. A device with its own "
            "rating ``Sn`` gives some values per unit of that instead; an "
            "``ESD1`` battery reads alike on both only when its ``Sn`` equals "
            "this. ``null`` when the configuration has no usable value."
        ),
    )
    buses_without_vn: list[int | str] = Field(
        default_factory=list,
        description=(
            "Idx of the buses whose rated voltage (``Vn`` in the bus's "
            "params) the case file does not give: it is absent, blank or "
            "zero there, and ANDES fills in 110 kV. That 110 is not the "
            "bus's voltage base, so a client must not use it to turn a "
            "per-unit voltage into kV. Empty when every bus has a rated "
            "voltage. A bus whose ``Vn`` has been edited since the case was "
            "loaded is no longer listed."
        ),
    )
    events: list[CaseEvent] = Field(
        default_factory=list,
        description=(
            "Timed events the next time-domain run applies besides the "
            "disturbances a client commits through "
            "``POST /sessions/{id}/disturbances``: the ``Fault``, ``Toggle`` "
            "and ``Alter`` devices the case's files define (the bundled "
            "``kundur_full.xlsx`` trips ``Line_8`` at 2 s), and the "
            "disturbances a bundle import or snapshot restore replayed. A "
            "client that says what a run will do must count these. A device "
            "that cannot act (switched off with ``u = 0``, or a time below "
            "zero) is not listed. Empty when there are none."
        ),
    )
    undo: EditStep | None = Field(
        default=None,
        description=(
            "The edit ``POST /sessions/{id}/undo-last-edit`` would take back: "
            "the last element added, changed or deleted since the case was "
            "loaded. ``null`` when there is none. Edits are taken back while "
            "``state`` is ``pre-setup``."
        ),
    )
    redo: EditStep | None = Field(
        default=None,
        description=(
            "The edit ``POST /sessions/{id}/redo-edit`` would put back: the "
            "one taken back last. ``null`` when there is none, which is the "
            "case after any new edit."
        ),
    )
    # ``None`` as the schema's default, not ``False``: a default the schema states
    # makes the field required in the generated web types, which every typed
    # topology literal in the web tests would then have to carry. The server
    # always sends true or false.
    has_dynamics: bool | None = Field(
        default=None,
        description=(
            "Whether the case carries dynamic models (a synchronous machine, "
            "an exciter, a governor, ...), so a client need not infer it from "
            "the model names in ``generators`` and ``controllers``. This server "
            "always sends true or false; ``null`` only means a server that does "
            "not report it."
        ),
    )
    job_id: str | None = Field(
        default=None,
        description=(
            "Job-registry id mirroring the routine that produced this topology "
            "snapshot: case load / reload, element delete / "
            "undo / redo, or blank-system create. ``null`` when the summary is "
            "a plain read (``GET /topology``)."
        ),
    )
