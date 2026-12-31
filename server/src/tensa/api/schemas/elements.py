"""Add, edit and delete an element of the case, and the form the element builder draws."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from tensa.api.schemas.topology import TopologyEntry, TopologySummary
from tensa.core.wrapper import ParamValue


class AddElementRequest(BaseModel):
    """Request body for ``POST /sessions/{id}/elements``.

    Adds a single topology element (Bus, Line, generator, load, shunt) to the
    case. The wrapper validates the model name + param keys
    against an internal whitelist BEFORE invoking ANDES; unknown keys
    surface as 422 ``ProblemDetails`` listing both the rejected and the
    allowed sets.
    """

    model_config = ConfigDict(extra="forbid")

    model: str = Field(
        ...,
        description=(
            "The kind of element: ``Bus``, ``Line``, ``Transformer``, ``Load``, "
            "``Generator``, ``Grid`` (the reference generator) or ``Shunt``, or "
            "an ANDES model class name. It must be one of the buildable models "
            "listed by ``GET /api/topology/schema`` (buses, lines, "
            "generators, loads, shunts, exciters, governors, the ``ESD1`` "
            "battery, and other controllers). Unknown models are rejected "
            "with 422."
        ),
        min_length=1,
    )
    params: dict[str, ParamValue] = Field(
        ...,
        description=(
            "Flat dict of model parameters. An element of the network takes "
            "the fields of the case (``p_mw``, ``vn_kv``, ``length_km``: "
            "``fields`` of the schema) as well as the names of its model "
            "(``p0``, ``Vn``). Keys are validated against the "
            "per-model whitelist; values pass through to ``ss.add()``. "
            "A reference to another device (``bus``, ``gen``, ``syn``) may be "
            "sent as text or as a number: it is matched to the idx the case "
            "holds. "
            "A request that leaves out a parameter ANDES has no default for "
            "is rejected with 422 and adds nothing. "
            "Required keys vary per model — query "
            "``GET /api/topology/schema`` for the live form metadata."
        ),
    )


class EditElementRequest(BaseModel):
    """Request body for ``PUT /sessions/{id}/elements/{model}/{idx}``.

    Updates one or more parameters on an existing element. The same
    whitelist as for ``AddElementRequest`` applies. ``idx`` and
    ``name`` cannot be edited (what names the element would be left with the old one);
    create a new element if you need to reassign topology references.
    """

    model_config = ConfigDict(extra="forbid")

    params: dict[str, ParamValue] = Field(
        ...,
        description=(
            "Subset of model parameters to overwrite. An element of the network "
            "takes the fields of the case (``p_mw``) as an add does. Each key must be in "
            "the per-model whitelist; ``idx`` / ``name`` are explicitly "
            "rejected (create a new element instead)."
        ),
    )


class ElementCreated(BaseModel):
    """Response body for ``POST /sessions/{id}/elements`` (201).

    Carries the newly-built ``TopologyEntry`` so the client can update its
    cache without re-fetching the full topology. Web-side mutation hooks
    use this to optimistically update bus dropdowns before the topology
    re-fetch resolves.
    """

    element: TopologyEntry = Field(
        ...,
        description=(
            "The element that was just added, with its assigned idx + the "
            "parameters the case has of it."
        ),
    )
    job_id: str | None = Field(
        default=None,
        description=(
            "Job-registry id mirroring the element-add routine (kind "
            "``element-add``). ``null`` on legacy responses."
        ),
    )


class TopologyParamMeta(BaseModel):
    """One parameter row in a model's add/edit form schema."""

    name: str = Field(..., description="ANDES parameter name (e.g., ``Vn``).")
    kind: Literal["string", "number", "bus_idx", "gen_idx", "syn_idx", "bool"] = Field(
        ...,
        description=(
            "Form-input kind. ``string`` and ``number`` map to text/number "
            "inputs; ``bus_idx`` renders as a dropdown of existing buses; "
            "``gen_idx`` a dropdown of existing static generators; "
            "``syn_idx`` a dropdown of existing synchronous machines "
            "(GENROU/GENCLS) for an exciter/governor's machine link; "
            "``bool`` is a checkbox. A ``string`` with a ``refers_to`` names a device too, of "
            "the group or model given there."
        ),
    )
    required: bool = Field(
        False,
        description=(
            "Whether the field is required when adding a new element. "
            "Optional fields collapse under the form's ``More parameters`` "
            "disclosure."
        ),
    )
    unit: str | None = Field(
        None,
        description=(
            "Display unit suffix (``kV``, ``pu``, ``MVA``, ``s, machine base``, "
            "``rad``). Rendered inline next to numerical inputs."
        ),
    )
    label: str | None = Field(
        None,
        description=(
            "What the parameter is, for one that is TENSA's own and not ANDES's "
            "(``cost_c1`` is the energy cost). Null for an ANDES parameter."
        ),
    )
    group: Literal["operation"] | None = Field(
        None,
        description=(
            "``operation`` for what a generator costs and how it may move, which the "
            "optimal power flow, the unit commitment and the planning studies read. A "
            "device without a value for one has none, and an empty text takes a value away."
        ),
    )
    info: str | None = Field(
        None, description="What ANDES says the parameter is. Null where it says nothing."
    )
    default: float | str | None = Field(
        None,
        description=(
            "The value ANDES gives the parameter when it is left out. Null where it has "
            "none. A line or a transformer added without ``Sn``, ``Vn1`` or ``Vn2`` gets the "
            "MVA base of the system and the voltages of its buses in their place."
        ),
    )
    refers_to: str | None = Field(
        None,
        description=(
            "For a parameter that names another device: the group (``StaticGen``, "
            "``Exciter``, ``RenGen``) or the model (``Node``, ``Area``) of ANDES the device "
            "has to belong to. ``kinds`` gives the group of every model. ``<model>`` is the "
            "``dev`` of a ``TimeSeries``, whose model is the one its ``model`` names. Null for "
            "a parameter that names none."
        ),
    )
    more: bool = Field(
        False,
        description=(
            "``true`` for a parameter that is seldom set, which a form or a table keeps out "
            "of sight until it is asked for."
        ),
    )


class ElementFieldMeta(TopologyParamMeta):
    """One field of an element of the network, in TENSA's own words and units."""

    name: str = Field(..., description="The name the case has for it (``p_mw``).")
    label: str = Field(..., description="What it is, in plain words (``Active power``).")
    info: str | None = Field(None, description="A line on what to give. Null where there is none.")
    default: float | str | None = Field(
        None, description="What is taken where it is left out. Null where nothing is."
    )
    param: str | None = Field(
        None, description="The parameter of ``models`` it is kept in (``p0``). Null where it is none."
    )
    given_as: list[str] = Field(
        default_factory=list,
        description=(
            "For the impedance of a branch: the ways of giving it (``given_as`` of the schema) "
            "the field belongs to. It is asked for, and required, only with one of them."
        ),
    )


class GivenAsMeta(BaseModel):
    """A way to give the impedance of a line or a transformer."""

    name: str = Field(..., description="Its name in ``given_as`` of a field.")
    label: str = Field(..., description="What a form calls it.")


class TopologyModelMeta(BaseModel):
    """What one model is."""

    group: str = Field(
        ...,
        description="The ANDES group of the model (``SynGen``, ``Exciter``, ``DCLink``).",
    )
    info: str | None = Field(None, description="One or two lines on the model, from ANDES.")
    engines: list[str] | None = Field(
        None,
        description=(
            "The engines that have this model. ``null`` for an element of the network, which "
            "every engine has."
        ),
    )
    andes_runs_it_as: str | None = Field(
        None,
        description=(
            "The model ANDES runs in its place, with its usual values, where ANDES has none "
            "of this name. ``null`` where it has the model, or leaves the element out."
        ),
    )


class DeletedDisturbance(BaseModel):
    """A disturbance that acts on an element a delete removes, or would remove."""

    source: Literal["case", "restored", "committed"] = Field(
        ...,
        description=(
            "``case``: a ``Fault``, ``Toggle`` or ``Alter`` device the case's "
            "files define. ``restored``: one a bundle import or a snapshot "
            "restore replayed. ``committed``: one a client committed through "
            "``POST /sessions/{id}/disturbances``."
        ),
    )
    kind: Literal["fault", "toggle", "alter"] = Field(
        ..., description="Which ANDES event model it is."
    )
    model: str | None = Field(
        default=None,
        description="ANDES model of the device it acts on: ``Bus`` for a fault.",
    )
    dev_idx: int | str | None = Field(
        default=None, description="Idx of the device it acts on."
    )
    t: float | None = Field(
        default=None,
        description=(
            "Time it starts, in seconds: a fault's ``tf``. ``null`` for a "
            "device of the case that never fires (switched off, or a time "
            "below zero); it names the element all the same, so it goes too."
        ),
    )
    name: str | None = Field(
        default=None,
        description="The device's name in the case file, for a ``case`` one.",
    )


class DeleteBlockedResponse(BaseModel):
    """Response body for ``DELETE /sessions/{id}/elements/{model}/{idx}``
    when the element cannot be deleted alone (HTTP 422): other elements
    depend on it, or disturbances act on it or on one of those.

    Sending the delete again with ``cascade=true`` deletes them all with it.
    Each list is capped at 25 entries; ``total`` and ``disturbances_total``
    report the full counts so the UI can render a "Showing 25 of N" footer
    when truncated.
    """

    model_config = ConfigDict(extra="forbid")

    dependents: list[TopologyEntry] = Field(
        ...,
        description=(
            "Up to 25 of the elements that cannot stay without the target: "
            "the ones that name it (the lines and generators on a bus, the "
            "machine on a static generator), the ones that name those, and "
            "so on. The nearest come first. Empty when only disturbances "
            "stand in the way."
        ),
        max_length=25,
    )
    total: int = Field(
        ...,
        description=(
            "Full count of dependent elements. Equals "
            "``len(dependents)`` when ``total <= 25``; greater when "
            "the list was truncated."
        ),
        ge=0,
    )
    disturbances: list[DeletedDisturbance] = Field(
        default_factory=list,
        description=(
            "Up to 25 of the disturbances that act on the target or on one "
            "of its dependents, and would be removed with them."
        ),
        max_length=25,
    )
    disturbances_total: int = Field(
        default=0,
        description="Full count of those disturbances.",
        ge=0,
    )
    detail: str | None = Field(
        default=None,
        description="The refusal in one sentence, with the way out.",
    )


class DeleteElementResponse(TopologySummary):
    """Response body for ``DELETE /sessions/{id}/elements/{model}/{idx}``: the
    topology after the delete, with what the delete removed."""

    deleted: list[TopologyEntry] = Field(
        default_factory=list,
        description=(
            "Every element the delete removed, as it was: the dependents a "
            "``cascade`` took, then the element asked for, last."
        ),
    )
    disturbances: list[DeletedDisturbance] = Field(
        default_factory=list,
        description=(
            "Every disturbance the delete removed because it acted on one of "
            "``deleted``. A client that keeps its own list of disturbances "
            "to commit should drop the matching ones too."
        ),
    )


class TopologySchema(BaseModel):
    """Per-model parameter metadata, used by the web client's polymorphic
    form generator.

    Returned from ``GET /api/topology/schema``. Mirrors the wrapper-side
    ``_PARAMS_BY_MODEL`` table — adding a new model on the server
    automatically expands the form picker.
    """

    models: dict[str, list[TopologyParamMeta]] = Field(
        ...,
        description=(
            "Mapping from ANDES model class name to ordered parameter "
            "metadata. Order is the rendering order in the form."
        ),
    )
    kinds: dict[str, TopologyModelMeta] = Field(
        default_factory=dict,
        description="The group of each model of ``models`` and what the model is.",
    )
    fields: dict[str, list[ElementFieldMeta]] = Field(
        default_factory=dict,
        description=(
            "The elements of the network in TENSA's own words, by kind (``Bus``, ``Line``, "
            "``Transformer``, ``PQ`` a load, ``PV`` a generator, ``Slack`` the grid or reference "
            "generator, ``Shunt``), in the order a form asks for them. An add and an edit take "
            "these names as they take those of ``models``."
        ),
    )
    given_as: dict[str, list[GivenAsMeta]] = Field(
        default_factory=dict,
        description="The ways of giving the impedance of a ``Line`` and of a ``Transformer``.",
    )
    called: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "What a person calls a kind of ``fields``, in lower case, to its name there "
            "(``load`` to ``PQ``). An add takes either."
        ),
    )
