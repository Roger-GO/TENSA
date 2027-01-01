"""A session is TENSA's: nothing a person or a program reads gives it an engine.

Section "A session is TENSA's" of ``design/multiengine/hub.md`` has the rules.
"""

from __future__ import annotations

import asyncio
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import tensa
from tensa.api.analysis_runs import run_on_engine
from tensa.api.app import make_app
from tensa.core.session import WorkerError
from tensa.core.session.calculate import refuse_unfit
from tensa.engines.case_doc import CaseDocument, DeviceRecord
from tensa.engines.language import kinds
from tensa.engines.needs import needs_of, view_of
from tests._bare_cases import whole_case, without_machine
from tests._repo import REPO_ROOT

pytestmark = pytest.mark.unit

_OF_A_SESSION = re.compile(
    r"\b(?:andes|sienna|pandapower|veragrid)[- ]sessions?\b"
    r"|\bhome[- ](?:engine|session)s?\b"
    r"|\bsession(?:'s|s') (?:own )?engine\b"
    r"|\bengine of (?:the|a|its|this|that|your) session\b"
    r"|\bsessions? of (?:the )?(?:andes|sienna|pandapower|veragrid|(?:an)?other engine)\b",
    re.IGNORECASE,
)


def _found(text: str) -> list[str]:
    # A sentence goes on over the end of a line, with the marks of a comment or a string there.
    return [found.group() for found in _OF_A_SESSION.finditer(re.sub(r"[\s\"#`*]+", " ", text))]


def test_the_search_finds_what_it_is_for() -> None:
    for text in ("an ANDES session", "the ``sienna`` session", "a Sienna\n    # session", "the session's own engine",
                 "the home engine", "the engine of the session", "a session of another engine"):  # fmt: skip
        assert _found(text), text
    assert not _found("the engine the session last ran, in a session with Sienna installed")


def test_no_text_gives_a_session_an_engine() -> None:
    source = Path(tensa.__file__).parent
    pages = [REPO_ROOT / "llms.txt", REPO_ROOT / "AGENTS.md", REPO_ROOT / "README.md"]
    read = [
        *source.rglob("*.py"),
        *source.rglob("*.jl"),
        *(REPO_ROOT / "docs").rglob("*.md"),
        *(REPO_ROOT / "examples").rglob("*.*"),
        *(REPO_ROOT / "scripts").glob("*.py"),
        *pages,
    ]
    assert len(read) > 200
    said = {
        str(path.relative_to(path.anchor)): found
        for path in read
        if path.suffix in (".py", ".jl", ".md", ".txt", ".sh")
        and (found := _found(path.read_text(encoding="utf-8")))
    }
    assert said == {}


def test_no_route_or_schema_gives_a_session_an_engine(tmp_path: Path) -> None:
    schema = make_app(workspace=tmp_path, bind_host="127.0.0.1", bind_port=8000).openapi()
    kept = schema["components"]["schemas"]
    assert "engine" not in kept["SessionDescriptor"]["properties"]
    assert "requestBody" not in schema["paths"]["/api/sessions"]["post"]

    texts: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            texts.extend(v for k, v in node.items() if k in ("description", "summary") and isinstance(v, str))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(schema)
    assert [text for text in texts if _found(text)] == []


def test_a_route_that_calculates_takes_an_engine_and_names_the_one_that_ran(tmp_path: Path) -> None:
    paths = make_app(workspace=tmp_path, bind_host="127.0.0.1", bind_port=8000).openapi()
    kept = paths["components"]["schemas"]

    def fields(schema: dict[str, Any]) -> set[str]:
        names: set[str] = set(schema.get("properties", {}))
        if "$ref" in schema:
            names |= fields(kept[schema["$ref"].rsplit("/", 1)[1]])
        for part in (*schema.get("anyOf", ()), *schema.get("allOf", ()), *schema.get("oneOf", ())):
            names |= fields(part)
        return names

    root = next(p for p in paths["paths"] if p.endswith("/sessions/{session_id}/pflow")).removesuffix("/pflow")
    asked = ["pflow", "eig", "eig/sweep", "cpf", "cpf/qv", "se/measurements/generate", "se", "tds", "tds/init",
             "sweep", "dispatch", "uc", "sim"]  # fmt: skip
    for route in asked:
        post = paths["paths"][f"{root}/{route}"]["post"]
        assert "engine" in fields(post["requestBody"]["content"]["application/json"]["schema"]), route
        answers = [answer for status, answer in post["responses"].items() if status.startswith("2")]
        assert any("engine" in fields(a["content"]["application/json"]["schema"]) for a in answers), route
    for route in ("network-matrix", "ybus", "connectivity", "dae-variables", "tds/controllers", "fidelity",
                  "report", "operating-point"):  # fmt: skip
        got = paths["paths"][f"{root}/{route}"]["get"]
        assert "engine" in {given["name"] for given in got["parameters"]}, route


_OPENED = """
import sys
from pathlib import Path
from tensa.core.open_case import OpenCase
from tensa.core.disturbance import FaultSpec
folder = Path(sys.argv[1])
case = OpenCase(workspace=folder)
case.load_case(folder / "case.m")
case.edit_element("Bus", 2, {"vmax": 1.07})
case.add_element("PQ", {"bus": 2, "p0": 0.1, "q0": 0.02})
case.add_disturbance(FaultSpec(kind="fault", bus_idx=2, tf=1.0, tc=1.1, xf=0.01, rf=0.0))
case.undo_last_edit()
case.save_snapshot("one")
case.restore_snapshot("one")
case.create_blank(replace=True)
print(sorted(name for name in ("andes", "juliacall", "pandapower", "VeraGridEngine") if name in sys.modules))
"""


def test_a_case_is_opened_changed_and_kept_with_no_engine_loaded(tmp_path: Path) -> None:
    from tests.unit.test_files_of_a_named_engine import _CASE

    (tmp_path / "case.m").write_text(_CASE, encoding="utf-8")
    ran = subprocess.run(
        [sys.executable, "-W", "ignore", "-c", _OPENED, str(tmp_path)],
        capture_output=True, text=True, timeout=120, check=False,
    )  # fmt: skip
    assert ran.returncode == 0, ran.stderr
    # ANDES reads a MATPOWER file, and nothing else is asked of it.
    assert ran.stdout.strip() in ("[]", "['andes']")


# ---- what an engine would refuse is refused before it is started ---------------------------


def _with_a_plant(**values: float) -> dict[str, Any]:
    """A case with a converter, its electrical control and a plant control on one unit."""
    unit = "gen:2-1"
    document = without_machine(whole_case(machines=True), unit)
    more = [
        DeviceRecord(key=f"{unit}/converter", kind="REGCA1", refs={"gen": unit, "bus": "bus:2"}, params={}),
        DeviceRecord(key=f"{unit}/control", kind="REECB1", refs={"reg": f"{unit}/converter"},
                     params={"PFFLAG": 0, "VFLAG": 0, "QFLAG": 0, "PQFLAG": 0} | values),
        DeviceRecord(key=f"{unit}/plant", kind="REPCA1",
                     refs={"ree": f"{unit}/control", "line": "branch:1-2-1"},
                     params={"VCFlag": 0, "RefFlag": 0, "Fflag": 0, "Rc": 0.0, "Xc": 0.0}),
    ]  # fmt: skip
    changed = document.model_copy(update={"devices": [*document.devices, *more]})
    return changed.model_dump(mode="json", by_alias=True)


def _said_by_the_needs(document: dict[str, Any], routine: str, engine: str) -> list[str]:
    needs = needs_of(view_of(CaseDocument.model_validate(document)), routine, (engine,))
    return [one.detail for one in (*needs.missing, *needs.conditional)]


class _NoEngineMayStart:
    async def side_session(self, *_args: Any) -> Any:
        raise AssertionError("the engine was started for a case it refuses")


def test_values_an_engine_does_not_take_are_refused_before_it_starts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # No engine is started, so it does not matter which are set up on this machine.
    monkeypatch.setattr("tensa.api.analysis_runs.routine_unavailable", lambda *_: None)
    document = _with_a_plant(PFFLAG=1, VFLAG=0, QFLAG=1)
    said = _said_by_the_needs(document, "eig", "veragrid")
    assert len(said) == 1 and "REECB1" in said[0]
    request = SimpleNamespace(routine="eig", engine_options={}, options={})
    outcome = asyncio.run(
        run_on_engine(_NoEngineMayStart(), "one", "veragrid", request, {"document": document})  # type: ignore[arg-type]
    )
    assert not outcome.ran and outcome.problem is not None
    assert outcome.problem["detail"].startswith(said[0])
    assert outcome.problem["status"] == 422
    with pytest.raises(WorkerError, match="REECB1"):
        refuse_unfit("veragrid", "eig", document, leave_out=False)


class _FindsNoSolution:
    async def side_session(self, *_args: Any) -> Any:
        raise WorkerError("SiennaError", "it did not solve")


@pytest.mark.parametrize("engine", ["sienna", "pandapower", "veragrid"])
def test_a_dispatch_without_a_solution_says_which_units_give_too_little(
    engine: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reason is of the case, so it is the same whichever engine did not find one."""
    # No engine is started, so it does not matter which are set up on this machine.
    monkeypatch.setattr("tensa.api.analysis_runs.routine_unavailable", lambda *_: None)
    whole = whole_case(machines=True)
    small = [
        with_op.model_copy(update={"op": with_op.op.model_copy(update={"p_max_mw": 0.5})})
        for with_op in whole.generators if with_op.op is not None
    ]
    assert len(small) == len(whole.generators)

    def detail(document: CaseDocument, **options: Any) -> str:
        request = SimpleNamespace(routine="opf", engine_options={engine: options}, options={})
        exchange = {"document": document.model_dump(mode="json", by_alias=True)}
        outcome = asyncio.run(run_on_engine(_FindsNoSolution(), "one", engine, request, exchange))  # type: ignore[arg-type]
        assert not outcome.ran and outcome.problem is not None
        return str(outcome.problem["detail"])

    short = whole.model_copy(update={"generators": small})
    assert "cannot carry its loads" in detail(short) and detail(short).endswith("(it did not solve)")
    # With no network the parts share, and a case that gives enough has another reason.
    assert detail(short, network_model="copper_plate") == "it did not solve"
    assert detail(whole) == "it did not solve"


def test_what_an_engine_can_run_without_refuses_nothing() -> None:
    document = whole_case(machines=True).model_dump(mode="json", by_alias=True)
    refuse_unfit("veragrid", "eig", document, leave_out=False)
    # Of the other engines, which take the values VeraGrid does not.
    refuse_unfit("andes", "eig", _with_a_plant(PFFLAG=1, VFLAG=0, QFLAG=1), leave_out=False)
    # A need that depends on what is asked is left to the engine that knows it.
    bare = whole_case()
    unlimited = [bus.model_copy(update={"v_min_pu": None, "v_max_pu": None}) for bus in bare.buses]
    document = bare.model_copy(update={"buses": unlimited}).model_dump(mode="json", by_alias=True)
    view = view_of(CaseDocument.model_validate(document))
    assert [one for one in needs_of(view, "opf", ("veragrid",)).conditional if one.when]
    refuse_unfit("veragrid", "opf", document, leave_out=False)


def test_values_no_engine_can_assume_are_told_once_for_the_engines_that_run_the_kind() -> None:
    """The general rule of the catalogue: a number or a switch with no usual value has to be given."""
    from tensa.engines.lacking import without_values

    document = whole_case(machines=True)
    bare = DeviceRecord(key="gen:1-1/exciter", kind="AC7B", refs={"syn": "gen:1-1/machine"}, params={"TR": 0.01})
    held = document.model_copy(update={"devices": [*document.devices, bare]})
    names = without_values("veragrid", held)["gen:1-1/exciter"]
    wanted = {name for name, item in kinds()["AC7B"]["params"].items() if item["type"] == "number"} - {"TR"}
    assert set(names) == wanted
    # ANDES and Sienna have no AC7B, so neither waits for its values.
    assert "gen:1-1/exciter" not in without_values("andes", held) | without_values("sienna", held)
    (told,) = [one for one in needs_of(view_of(held), "eig", ("andes", "veragrid")).conditional if one.id == "model-values"]
    assert told.engines == ("veragrid",) and "gen:1-1/exciter (AC7B) has no KPR" in told.detail
    with pytest.raises(WorkerError, match="has no KPR"):
        refuse_unfit("veragrid", "eig", held.model_dump(mode="json", by_alias=True), leave_out=False)

    # A stabiliser every engine has, without the switch none can choose for it.
    pss = DeviceRecord(key="gen:1-1/pss", kind="IEEEST", refs={"avr": "gen:1-1/exciter"}, params={})
    sexs = DeviceRecord(key="gen:1-1/exciter", kind="SEXS", refs={"syn": "gen:1-1/machine"}, params={})
    every = document.model_copy(update={"devices": [*document.devices, sexs, pss]})
    (told,) = [
        one for one in needs_of(view_of(every), "eig", ("andes", "sienna", "veragrid")).missing if one.id == "model-values"
    ]
    assert told.detail.count("MODE") == 1 and told.values == 1


def test_a_value_that_means_something_where_it_is_left_out_is_not_asked_for() -> None:
    """The drop compensation of a plant control is that of its line where none is given."""
    from tensa.engines.lacking import without_values
    from tensa.engines.language import kinds

    open_ones = {
        (kind, name)
        for kind, row in kinds().items()
        if "andes" in row["engines"]
        for name, item in row["params"].items()
        if item["type"] in ("number", "flag") and item["default"] is None and not item.get("required")
    }
    assert ("REPCA1", "Rc") in open_ones
    case = CaseDocument.model_validate(_with_a_plant())
    asked = {
        (next(one.kind for one in case.devices if one.key == key), name)
        for engine in ("andes", "sienna", "veragrid")
        for key, names in without_values(engine, case).items()
        for name in names
    }
    assert not asked & open_ones
