"""Unit tests for the engine seam (unit P3-A): the ops table, the registry, the
capabilities, the two new error classes and the session request schema.

No subprocess is spawned here; the integration coverage of the routes lives in
``tests/integration/test_engines_api.py``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from tensa.api.app import make_app
from tensa.api.error_mapping import WORKER_ERROR_HTTP_MAP
from tensa.api.schemas import CreateSessionRequest, PflowRunRequest, TdsRunRequest
from tensa.core.errors import EngineUnavailableError, EngineUnsupportedError, PflowRequestError
from tensa.core.worker import HANDLERS
from tensa.engines import (
    ENGINE_NAMES,
    ENGINE_OPS,
    engine_capabilities,
    engine_unavailable_reason,
    engines_with_op,
    is_engine,
    load_runtime,
)
from tensa.engines.arguments import arguments_for
from tensa.engines.export_formats import EXPORT_FORMATS
from tensa.engines.ops import CASE_OPS, HANDED_OVER, READS, STREAMING_ENGINES


def test_the_worker_of_the_case_answers_what_is_done_with_a_case_and_what_andes_runs() -> None:
    """The literal sets cannot drift from the worker's table and special cases."""
    assert CASE_OPS | ENGINE_OPS["andes"] | HANDED_OVER["andes"] == frozenset(
        set(HANDLERS) | {"run_tds", "run_sweep", "run_sweep_iteration"}
    )


def test_what_is_done_with_a_case_is_an_op_of_no_engine() -> None:
    for engine in ENGINE_NAMES:
        assert not CASE_OPS & ENGINE_OPS[engine], engine
        assert not HANDED_OVER[engine] & ENGINE_OPS[engine], engine


def test_sienna_ops_match_the_handler_table() -> None:
    """The Sienna runtime's table cannot drift from the ops table. ``run_tds``
    is dispatched directly (it needs the abort event), not through the table."""
    from tensa.engines.sienna.runtime import _HANDLERS

    assert ENGINE_OPS["sienna"] | HANDED_OVER["sienna"] == frozenset(_HANDLERS) | {"run_tds"}


def test_engines_with_op() -> None:
    assert engines_with_op("run_pflow") == ["andes", "sienna", "pandapower", "veragrid"]
    assert engines_with_op("network_matrix") == ["sienna", "pandapower", "veragrid"]
    assert engines_with_op("run_eig") == ["andes", "sienna", "veragrid"]
    assert engines_with_op("eig_participation") == ["andes", "sienna"]
    assert engines_with_op("run_eig_sweep") == ["andes"]
    assert engines_with_op("eig_state_matrix") == ["andes"]
    assert engines_with_op("run_tds") == ["andes", "sienna", "veragrid"]
    assert engines_with_op("init_tds") == ["andes", "sienna"]
    # What is done with the case is asked of no engine.
    assert engines_with_op("add_disturbance") == []
    assert engines_with_op("no-such-op") == []
    # ENGINE_NAMES order, in case a later engine shares an op.
    assert list(ENGINE_NAMES) == ["andes", "sienna", "pandapower", "veragrid"]


def test_fidelity_is_an_op_of_both_engines() -> None:
    assert "fidelity" in ENGINE_OPS["andes"]
    assert "fidelity" in ENGINE_OPS["sienna"]
    assert engines_with_op("fidelity") == ["andes", "sienna"]


def test_engines_with_op_lists_engines_in_engine_names_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When two engines share an op, the list follows ``ENGINE_NAMES``: the error
    that names the engines with an op reads the same every time."""
    monkeypatch.setitem(ENGINE_OPS, "sienna", frozenset({"run_pflow"}))
    assert engines_with_op("run_pflow") == ["andes", "sienna", "pandapower", "veragrid"]


def test_every_engine_name_has_an_ops_entry() -> None:
    """The two tables name the same engines, so asking either is one question."""
    assert set(ENGINE_OPS) == set(ENGINE_NAMES)
    assert len(ENGINE_NAMES) == len(set(ENGINE_NAMES))


def test_is_engine() -> None:
    assert is_engine("andes")
    assert is_engine("sienna")
    assert not is_engine("nope")


def test_engine_unavailable_reason() -> None:
    assert engine_unavailable_reason("andes") is None
    # Sienna's reason comes from the environment check: None when Julia and
    # the project are set up, the reason otherwise.
    from tensa.engines.sienna.environment import sienna_unavailable_reason

    assert engine_unavailable_reason("sienna") == sienna_unavailable_reason()
    with pytest.raises(ValueError, match="unknown engine"):
        engine_unavailable_reason("nope")


def test_load_runtime_andes() -> None:
    runtime = load_runtime("andes")
    assert runtime.name == "andes"


def test_load_runtime_sienna_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When the environment says Sienna cannot start, ``load_runtime`` raises
    with the environment's reason."""
    from tensa.engines.sienna import environment

    monkeypatch.setattr(
        environment, "sienna_unavailable_reason", lambda: "no Julia here"
    )
    with pytest.raises(EngineUnavailableError) as excinfo:
        load_runtime("sienna")
    assert excinfo.value.engine == "sienna"
    # The error says why, in the words GET /engines gives for it.
    assert excinfo.value.reason == engine_unavailable_reason("sienna")


def test_no_engine_reads_a_file_and_each_writes_only_its_own() -> None:
    written = {name: engine_capabilities(name)["formats"] for name in ENGINE_NAMES}
    for name in ENGINE_NAMES:
        assert written[name]["read"] == [], name
        if engine_unavailable_reason(name) is None:
            own = [item.format for item in EXPORT_FORMATS if item.written_by == name]
            assert written[name]["write"] == own, name


def test_andes_routines_are_the_runs_it_has_a_route_for(tmp_path: Path) -> None:
    """A routine is listed when the API has ``POST /sessions/{id}/<routine>`` and the
    worker answers ``run_<routine>``. A sensitivity sweep repeats those routines and
    is not one of them."""
    paths = make_app(workspace=tmp_path, static_override=tmp_path).openapi()["paths"]
    prefix = "/api/sessions/{session_id}/"
    routed = {
        path[len(prefix):]
        for path, methods in paths.items()
        if path.startswith(prefix) and "/" not in path[len(prefix):] and "post" in methods
    }
    runs = {name for name in routed if f"run_{name}" in ENGINE_OPS["andes"]} - {"sweep"}
    routines = engine_capabilities("andes")["routines"]
    assert len(routines) == len(set(routines))
    assert set(routines) == runs


def test_engine_capabilities_andes() -> None:
    caps = engine_capabilities("andes")
    assert set(caps) == {
        "name",
        "available",
        "unavailable_reason",
        "versions",
        "formats",
        "routines",
        "routine_options",
        "ops",
        "models",
    }
    # The power flow methods of core/pflow_options.py, by name, the load models of
    # core/wrapper/load_model.py and the fields of a run request, as the tests of the page
    # read them: a control hides when the engine does not list its field.
    fixture = Path(__file__).parents[3] / "web/tests/fixtures/andes-routine-options.json"
    assert caps["routine_options"] == json.loads(fixture.read_text(encoding="utf-8"))
    assert set(caps["routine_options"]["tds"]["fields"]) <= set(TdsRunRequest.model_fields)
    assert caps["available"] is True
    assert caps["unavailable_reason"] is None
    assert isinstance(caps["versions"]["andes"], str)
    assert caps["versions"]["andes"]
    assert caps["ops"] == sorted(ENGINE_OPS["andes"])


@pytest.mark.parametrize("engine", ["pandapower", "veragrid"])
def test_engine_capabilities_say_what_a_run_takes(engine: str) -> None:
    """The page offers what is listed, so each of it is a field of the request and is taken."""
    reason = engine_unavailable_reason(engine)
    if reason is not None:
        pytest.skip(reason)
    options = engine_capabilities(engine)["routine_options"]
    fields = options["pflow"]["fields"]
    assert "distributed_slack" in fields and set(fields) <= set(PflowRunRequest.model_fields)
    given = dict.fromkeys(fields, True) | {"method": options["pflow"]["methods"][-1]}
    assert arguments_for(engine, "run_pflow", given) == given
    if "tds" in options:
        assert options["tds"]["streaming"] is (engine in STREAMING_ENGINES)


@pytest.mark.parametrize("engine", ["andes", "sienna"])
def test_a_shared_slack_is_refused_where_there_is_none(engine: str) -> None:
    with pytest.raises(PflowRequestError, match="distributed_slack"):
        arguments_for(engine, "run_pflow", {"distributed_slack": True})
    assert arguments_for(engine, "run_pflow", {"distributed_slack": False})


@pytest.mark.parametrize("engine", ENGINE_NAMES)
def test_an_engine_lists_whether_its_start_takes_settings(engine: str) -> None:
    """``pflow`` is a field of a routine where a request may give it, and only there."""
    if engine_unavailable_reason(engine) is not None:
        pytest.skip("not here")
    options = engine_capabilities(engine)["routine_options"]
    ops = {"eig": "run_eig", "tds": "run_tds", "cpf": "run_cpf", "se": "generate_measurements_from_pflow"}
    given = {"pflow": {"enforce_q_limits": True}}
    for routine, op in ops.items():
        if op not in ENGINE_OPS[engine]:
            continue
        if "pflow" in options[routine].get("fields", []):
            assert arguments_for(engine, op, given)["pflow"] == given["pflow"]
        else:
            with pytest.raises(PflowRequestError):
                arguments_for(engine, op, given)


def test_engine_capabilities_sienna_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tensa.engines.sienna import environment

    monkeypatch.setattr(
        environment, "sienna_unavailable_reason", lambda: "no Julia here"
    )
    caps = engine_capabilities("sienna")
    assert set(caps) == {
        "name",
        "available",
        "unavailable_reason",
        "versions",
        "formats",
        "routines",
        "ops",
        "models",
    }
    assert caps["available"] is False
    assert caps["unavailable_reason"] == engine_unavailable_reason("sienna")
    assert caps["versions"] == {}
    assert caps["formats"] == {"read": [], "write": []}
    assert caps["routines"] == []
    assert caps["ops"] == []
    assert caps["models"] == {}


def test_engine_capabilities_sienna_available(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from tensa.engines.sienna import environment

    monkeypatch.setattr(environment, "sienna_unavailable_reason", lambda: None)
    # A project folder with no Manifest: the versions are what it holds, none.
    monkeypatch.setattr(environment, "sienna_project", lambda: tmp_path)
    caps = engine_capabilities("sienna")
    assert caps["available"] is True
    assert caps["unavailable_reason"] is None
    assert caps["versions"] == {}
    assert caps["formats"] == {"read": [], "write": ["sienna"]}
    assert caps["routines"] == ["matrices", "pflow", "eig", "tds", "dispatch", "uc", "sim"]
    assert caps["routine_options"] == {
        "pflow": {
            "methods": [
                "ac",
                "newton",
                "trust_region",
                "levenberg_marquardt",
                "robust_homotopy",
                "gradient_descent",
                "dc",
                "ptdf-dc",
            ],
            "fields": ["enforce_q_limits"],
        },
        "dispatch": {"network_models": ["copper_plate", "dc", "ptdf", "ac"]},
        "uc": {
            "network_models": ["copper_plate", "dc", "ptdf"],
            "resolutions_min": [15, 30, 60],
            "horizon_h": {"min": 1, "max": 168},
            "overrides": ["startup_cost", "min_up_h", "min_down_h", "must_run"],
        },
        "eig": {
            "options": {"load_model": ["impedance", "power", "as-case"]},
            "fields": ["pflow"],
        },
        "sim": {
            "network_models": ["copper_plate", "dc", "ptdf"],
            "profile_steps": 96,
            "profile_step_minutes": 15,
        },
        "tds": {
            "streaming": True,
            "abort": True,
            "disturbances": [
                "branch_trip",
                "branch_close",
                "bus_fault",
                "gen_trip",
                "load_step",
                "setpoint",
                "set",
            ],
            "options": {"load_model": ["impedance", "power", "as-case"]},
            "fields": ["pflow"],
            # The ext.sienna block of a run: dynamic branches and the PSID
            # inverter parameter sets a generator can be given.
            "ext": {
                "dynamic_branches": True,
                "inverters": {"parameter_sets": ["gfl-omib", "gfm-omib"]},
            },
        },
    }
    assert "run_eig" in caps["ops"]
    assert "run_tds" in caps["ops"]
    assert caps["ops"] == sorted(ENGINE_OPS["sienna"])
    assert caps["models"]["TGOV1"] == "known-difference:tgov1-torque"
    # GENROU agreed in its audit (model_audits.json).
    assert caps["models"]["GENROU"] == "exact"
    assert len(caps["models"]) == 14


def test_every_sienna_op_has_a_dispatch_path(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each op of the Sienna set reaches a handler; an op outside it is a
    KeyError, which the worker's dispatch refuses before the engine sees it."""
    from tensa.engines.sienna import runtime as module

    reached: list[str] = []
    for op in module._HANDLERS:  # noqa: SLF001
        monkeypatch.setitem(module._HANDLERS, op, lambda *_, op=op: reached.append(op))  # noqa: SLF001
    monkeypatch.setattr(module, "_handle_run_tds", lambda *_: reached.append("run_tds"))
    runtime = module.sienna_runtime()
    ops = ENGINE_OPS["sienna"] | HANDED_OVER["sienna"]
    for op in ops:
        runtime.dispatch(object(), op, {}, None, None, 1)
    assert sorted(reached) == sorted(ops)
    with pytest.raises(KeyError):
        runtime.dispatch(object(), "run_cpf", {}, None, None, None)


def test_engine_unsupported_error_message_and_attributes() -> None:
    exc = EngineUnsupportedError("run_cpf", "sienna", ["andes"])
    assert str(exc) == (
        "'run_cpf' is not available with the sienna engine; "
        "engines that have it: andes"
    )
    assert exc.op == "run_cpf"
    assert exc.engine == "sienna"
    assert exc.engines_with_op == ["andes"]
    assert exc.recovery_kind == "none"


def test_engine_unavailable_error_message_and_attributes() -> None:
    exc = EngineUnavailableError("sienna", "the Sienna engine is not part of this build yet")
    assert str(exc) == (
        "the sienna engine is not available: "
        "the Sienna engine is not part of this build yet"
    )
    assert exc.engine == "sienna"
    assert exc.reason == "the Sienna engine is not part of this build yet"
    assert exc.recovery_kind == "none"


def test_engine_errors_map_to_409() -> None:
    assert WORKER_ERROR_HTTP_MAP["EngineUnsupportedError"] == 409
    assert WORKER_ERROR_HTTP_MAP["EngineUnavailableError"] == 409
    assert WORKER_ERROR_HTTP_MAP["JuliaUnavailableError"] == 409


def test_create_session_request_body_shapes() -> None:
    CreateSessionRequest.model_validate({})
    # A client of the time a session was made for an engine still names one, whichever it is.
    for name in ("andes", "sienna", "x"):
        CreateSessionRequest.model_validate({"engine": name})
    with pytest.raises(ValidationError):
        CreateSessionRequest.model_validate({"session_id": "x"})


def test_every_read_is_of_the_case_or_of_some_engine() -> None:
    assert CASE_OPS.union(*ENGINE_OPS.values()) >= READS
