"""``andes_models.json`` against the installed ANDES, and what the server makes of it."""

from __future__ import annotations

import importlib.util
import json
from types import ModuleType

import pytest

from tensa.core.andes_models import ANDES_MODELS, group_of
from tensa.core.wrapper.params import (
    _CONTROLLER_MODEL_NAMES,
    _GENERATOR_MODEL_NAMES,
    _LOAD_MODEL_NAMES,
    _OTHER_MODEL_NAMES,
    _PARAMS_BY_MODEL,
    _SHOWN_FIRST,
    _SHUNT_MODEL_NAMES,
)
from tensa.engines.language import kinds
from tests._repo import REPO_ROOT


@pytest.fixture(scope="module")
def script() -> ModuleType:
    path = REPO_ROOT / "scripts" / "build_andes_models.py"
    spec = importlib.util.spec_from_file_location("build_andes_models", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_file_is_what_the_installed_andes_gives(script: ModuleType) -> None:
    built = json.loads(script.dump(script.build()))
    held = json.loads(script.OUT.read_text(encoding="utf-8"))
    assert built["andes"] == held["andes"]
    assert list(built["models"]) == list(held["models"])
    for name, model in built["models"].items():
        assert held["models"][name] == model, (
            f"{name} differs: run python scripts/build_andes_models.py"
        )


def test_nothing_is_left_out_without_a_reason(script: ModuleType) -> None:
    """Every model and every parameter of ANDES is in the file, or in a list of the script."""
    import andes
    from andes.core.param import ExtParam

    system = andes.System(no_output=True, default_config=True)
    for name, model in system.models.items():
        if name not in ANDES_MODELS:
            assert script.LEFT_OUT_GROUPS[model.group]
            continue
        held = {param["name"] for param in ANDES_MODELS[name].params}
        own = {n for n, param in model.params.items() if not isinstance(param, ExtParam)}
        assert own - held <= set(script.LEFT_OUT_PARAMS), name
        assert held <= own, name


def test_every_model_is_in_one_bucket_of_the_topology() -> None:
    buckets = [
        ("Bus", "Line"),
        _GENERATOR_MODEL_NAMES,
        _LOAD_MODEL_NAMES,
        _SHUNT_MODEL_NAMES,
        _CONTROLLER_MODEL_NAMES,
        _OTHER_MODEL_NAMES,
    ]
    placed = [name for bucket in buckets for name in bucket]
    assert len(placed) == len(set(placed))
    assert set(placed) == set(ANDES_MODELS)
    # A kind ANDES has no model for is in the bucket of what it is by its group.
    beyond = set(_PARAMS_BY_MODEL) - set(ANDES_MODELS)
    assert set(ANDES_MODELS) < set(_PARAMS_BY_MODEL)
    assert beyond and all("andes" not in kinds()[name]["engines"] for name in beyond)
    # A motor or a DC node is no part of a generating unit, which is what the diagram
    # draws the controllers with.
    assert {"Motor3", "Node", "BusFreq", "Area", "PLL1"} <= set(_OTHER_MODEL_NAMES)
    assert {"IEEET1", "HYGOV4", "IEEEVC", "REGF1", "PVD1"} <= set(_CONTROLLER_MODEL_NAMES)


@pytest.mark.parametrize("model", list(_SHOWN_FIRST))
def test_a_common_model_keeps_what_it_shows_first(model: str) -> None:
    """The hand-written rows come first, in their order and with their kinds."""
    first = _SHOWN_FIRST[model]
    metas = _PARAMS_BY_MODEL[model]
    assert [(m.name, m.kind, m.required) for m in metas[: len(first)]] == [
        (m.name, m.kind, m.required) for m in first
    ]
    assert not any(m.more for m in metas[: len(first)])
    names = {m.name for m in metas}
    assert {param["name"] for param in ANDES_MODELS[model].params} <= names
    # What ANDES cannot do without is required, whoever wrote the row.
    needed = {p["name"] for p in ANDES_MODELS[model].params if p.get("required")}
    shown_as_needed = {m.name for m in metas if m.required}
    assert needed - {"M"} <= shown_as_needed


def test_a_reference_says_what_it_names() -> None:
    def target(model: str, name: str) -> str | None:
        return next(m.refers_to for m in _PARAMS_BY_MODEL[model] if m.name == name)

    assert target("GENROU", "gen") == "StaticGen"
    assert target("IEEEVC", "avr") == "Exciter"
    assert target("REECA1", "reg") == "RenGen"
    assert target("ZIP", "pq") == "StaticLoad"
    assert target("R", "node1") == "Node"
    assert target("WTARV1", "rego") == "RenGovernor"
    assert target("DGPRCT1", "dev") == "DG"
    assert target("REECA1G", "sg") == "SynGen"
    # The area of a bus is a code of its own, the one of an area control error is not.
    assert target("Bus", "area") is None
    for metas in _PARAMS_BY_MODEL.values():
        for meta in metas:
            if meta.kind in ("bus_idx", "gen_idx", "syn_idx"):
                assert meta.refers_to is not None


def test_what_andes_says_of_a_parameter_reaches_the_table() -> None:
    saturation = next(m for m in _PARAMS_BY_MODEL["GENROU"] if m.name == "S12")
    assert saturation.more
    assert saturation.default == 1
    assert saturation.info == "Saturation factor at 1.2 p.u. flux."
    status = next(m for m in _PARAMS_BY_MODEL["GENROU"] if m.name == "u")
    assert (status.default, status.more) == (1, False)
    assert group_of("HYGOV4") == "TurbineGov"
    assert group_of("no such model") is None
