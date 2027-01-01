"""The network matrices of pandapower and VeraGrid, against numpy and against each other."""

from __future__ import annotations

import cmath
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi import HTTPException

from tensa.api.routes.analyses import _checked, _engine_out
from tensa.api.schemas.analyses import AnalysisRunRequest
from tensa.core.errors import ElementValidationError
from tensa.engines.analyses import analysis
from tensa.engines.case_doc import BusRecord, CaseDocument, validate_case_document
from tensa.engines.compare import ComparisonInput, compare_documents
from tensa.engines.matrix_answer import KINDS, check_size, kinds_of
from tensa.engines.results_doc import EngineBlock, matrix_document
from tests._awkward import AWKWARD, opened
from tests._engines import need
from tests._exchange import exchange_of

ENGINES = ("pandapower", "veragrid")
SHARED = [kind for kind in KINDS if set(ENGINES) <= set(KINDS[kind].engines)]


def _runtime(engine: str) -> Any:
    from tensa.engines.pandapower.runtime import pandapower_runtime
    from tensa.engines.veragrid.runtime import veragrid_runtime

    return {"pandapower": pandapower_runtime, "veragrid": veragrid_runtime}[engine]()


def _states(exchange: dict[str, Any], *engines: str) -> dict[str, Any]:
    need(*engines)
    states = {}
    for engine in engines:
        states[engine] = _runtime(engine).make_state(None, "test", None)
        _runtime(engine).dispatch(states[engine], "load_exchange", exchange, None, None, None)
    return states


def _ask(states: dict[str, Any], engine: str, **args: Any) -> dict[str, Any]:
    answer = _runtime(engine).dispatch(states[engine], "network_matrix", args, None, None, None)
    assert isinstance(answer, dict)
    return answer


def _document() -> CaseDocument:
    """A ring of three buses with a shifting transformer in it, a bus that hangs on it by one
    line, a circuit beside one of the ring's, one out of service and one to a dead bus."""
    lines = [
        ("branch:1-2-1", 1, 2, 0.01, 0.1, 0.04, True),
        ("branch:2-3-1", 2, 3, 0.02, 0.2, 0.02, True),
        ("branch:2-3-2", 2, 3, 0.0, 0.4, 0.0, True),
        ("branch:3-1-9", 3, 1, 0.0, 0.3, 0.0, False),
        ("branch:4-3-1", 4, 3, 0.0, 0.5, 0.0, True),
        ("branch:3-5-1", 3, 5, 0.0, 0.5, 0.0, True),
    ]
    return validate_case_document({
        "tensa_case": 1, "name": "ring", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [
            {"key": f"bus:{n}", "number": n, "vn_kv": 110.0, "type": kind, "v_pu": 1.0,
             "in_service": n != 5}
            for n, kind in ((1, "ref"), (2, "pq"), (3, "pq"), (4, "pq"), (5, "pq"))
        ],
        "lines": [
            {"key": key, "from": a, "to": b, "ckt": key[-1], "r_pu": r, "x_pu": x, "b_pu": charge,
             "rate_a_mva": 100.0, "in_service": on}
            for key, a, b, r, x, charge, on in lines
        ],
        "transformers": [
            {"key": "branch:3-1-1", "from": 3, "to": 1, "ckt": "1", "r_pu": 0.01, "x_pu": 0.25,
             "b_pu": 0.06, "rate_mva": 100.0, "vn_from_kv": 110.0, "vn_to_kv": 110.0,
             "tap": 0.95, "shift_deg": 5.0, "rate_a_mva": 100.0},
        ],
        "generators": [
            {"key": "gen:1-1", "bus": 1, "id": "1", "p_mw": 0.0, "q_mvar": 0.0, "v_set_pu": 1.0},
        ],
        "loads": [{"key": "load:4-1", "bus": 4, "id": "1", "p_mw": 20.0, "q_mvar": 0.0}],
        "shunts": [{"key": "shunt:2-1", "bus": 2, "id": "1", "g_mw": 2.0, "b_mvar": 10.0}],
    })


def _branches(document: CaseDocument) -> list[Any]:
    return [*document.lines, *document.transformers]


def _expected(document: CaseDocument, lost: str | None = None) -> dict[str, Any]:
    """Every matrix by its definition, the branch ``lost`` left out, in the document's order."""
    branches = _branches(document)
    n, m = len(document.buses), len(branches)
    place = {bus.number: i for i, bus in enumerate(document.buses)}
    ends = [(place[b.from_bus], place[b.to_bus]) for b in branches]
    out = {name: np.zeros((m, n)) for name in ("incidence", "bf")}
    out |= {name: np.zeros((m, n), dtype=complex) for name in ("yf", "yt")}
    joined = np.zeros((n, n))
    for i, (branch, (a, b)) in enumerate(zip(branches, ends, strict=True)):
        if not branch.in_service or branch.key in (lost, "branch:3-5-1"):
            continue
        tap = getattr(branch, "tap", None) or 1.0
        turn = cmath.rect(tap, math.radians(getattr(branch, "shift_deg", None) or 0.0))
        series, charge = 1.0 / complex(branch.r_pu, branch.x_pu), 0.5j * branch.b_pu
        out["incidence"][i, [a, b]] = 1.0, -1.0
        out["bf"][i, [a, b]] = np.array([1.0, -1.0]) / (branch.x_pu * tap)
        out["yf"][i, [a, b]] = (series + charge) / tap**2, -series / turn.conjugate()
        out["yt"][i, [a, b]] = -series / turn, series + charge
        joined[np.ix_([a, b], [a, b])] += 1.0
    first = np.maximum(out["incidence"].real, 0.0)
    second = np.maximum(-out["incidence"].real, 0.0)
    out["ybus"] = first.T @ out["yf"] + second.T @ out["yt"]
    for shunt in document.shunts:
        at = place[shunt.bus]
        out["ybus"][at, at] += complex(shunt.g_mw, shunt.b_mvar) / document.base_mva
    out["bbus"], out["adjacency"] = out["incidence"].T @ out["bf"], joined
    out["ptdf"] = np.zeros((m, n))
    # The first bus is the reference and the last one is dead.
    if np.linalg.matrix_rank(out["bbus"][1:-1, 1:-1]) == n - 2:
        out["ptdf"][:, 1:-1] = out["bf"][:, 1:-1] @ np.linalg.inv(out["bbus"][1:-1, 1:-1])
    else:
        out["ptdf"][:] = np.nan
    return out


def _outages(document: CaseDocument) -> Any:
    """The LODF column by column, each from the network without the branch."""
    branches = _branches(document)
    place = {bus.number: i for i, bus in enumerate(document.buses)}
    whole = _expected(document)["ptdf"]
    columns = []
    for i, branch in enumerate(branches):
        # The flows of a MW from one end to the other, before and after.
        way = np.zeros(len(place))
        way[place[branch.from_bus]], way[place[branch.to_bus]] = 1.0, -1.0
        before, after = whole @ way, _expected(document, branch.key)["ptdf"] @ way
        column = (after - before) / before[i] if before[i] else np.zeros(len(branches))
        column[i] = -1.0
        columns.append(column)
    return np.array(columns).T


def _dense(answer: dict[str, Any], document: CaseDocument) -> Any:
    """The matrix of an answer in the order of the document."""
    order = {
        "bus": [bus.key for bus in document.buses],
        "branch": [branch.key for branch in _branches(document)],
    }
    what = KINDS[answer["kind"]]
    axes = [
        [entry["key"] if side == "bus" else entry["keys"][0] for entry in answer[axis]]
        for axis, side in (("rows", what.rows), ("cols", what.cols))
    ]
    if answer["complex"]:
        found = np.zeros((answer["n_rows"], answer["n_cols"]), dtype=complex)
        for entry in answer["entries"]:
            found[entry["row"], entry["col"]] = complex(entry["re"], entry["im"])
    else:
        found = np.array(answer["values"], dtype=float)
    rows, cols = (
        [axis.index(key) for key in order[side]]
        for axis, side in zip(axes, (what.rows, what.cols), strict=True)
    )
    return found[np.ix_(rows, cols)]


def _exchange(document: CaseDocument, folder: Path) -> dict[str, Any]:
    return {
        "document": document.model_dump(mode="json", by_alias=True),
    }


@pytest.fixture(scope="module")
def ring(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    return _exchange(_document(), tmp_path_factory.mktemp("ring"))


@pytest.mark.parametrize(
    ("engine", "kind"),
    [(engine, kind) for engine in ENGINES for kind in kinds_of(engine) if kind != "otdf"],
)
def test_a_small_network_by_definition(ring: dict[str, Any], engine: str, kind: str) -> None:
    document = _document()
    expected = _outages(document) if kind == "lodf" else _expected(document)[kind]
    if kind == "lodf":
        # Nothing takes over from the line that bus 4 hangs on.
        assert np.isnan(np.delete(expected[:, 4], 4)).all() and expected[4, 4] == -1.0
    answer = _ask(_states(ring, engine), engine, kind=kind)
    np.testing.assert_allclose(_dense(answer, document), expected, atol=1e-9)
    assert answer["ref_buses"] == (["bus:1"] if kind == "ptdf" else None)


@pytest.mark.parametrize("engine", ENGINES)
def test_a_network_in_parts(engine: str, tmp_path: Path) -> None:
    data = _document().model_dump(mode="json", by_alias=True)
    # Buses 3 and 4 are left to themselves, and then bus 4 is a reference as well.
    for line in data["lines"][1:3]:
        line["in_service"] = False
    data["transformers"][0]["in_service"] = False
    apart = validate_case_document(data)
    answer = _ask(_states(_exchange(apart, tmp_path), engine), engine, kind="ptdf")
    expected = np.zeros((7, 5))
    expected[0, 1] = -1.0
    np.testing.assert_allclose(_dense(answer, apart), expected, atol=1e-12)


@pytest.mark.parametrize("engine", ENGINES)
def test_the_factors_of_a_network_with_two_references(engine: str, tmp_path: Path) -> None:
    """They are for power taken out at one of them, the one with the largest units."""
    data = _document().model_dump(mode="json", by_alias=True)
    data["buses"][3]["type"] = "ref"
    data["generators"][0]["mbase_mva"] = 100.0
    unit = data["generators"][0]
    data["generators"].append({**unit, "key": "gen:4-1", "bus": 4, "mbase_mva": 1.0})
    document = validate_case_document(data)
    states = _states(_exchange(document, tmp_path), engine)
    answer = _ask(states, engine, kind="ptdf")
    np.testing.assert_allclose(_dense(answer, document), _expected(_document())["ptdf"], atol=1e-9)
    assert answer["ref_buses"] == ["bus:1"]
    assert "taken out at" in answer["notes"][0] and "bus:1" in answer["notes"][0]
    # An outage moves the flows the same way wherever power is taken out.
    answer = _ask(states, engine, kind="lodf")
    np.testing.assert_allclose(_dense(answer, document), _outages(_document()), atol=1e-9)
    assert not answer.get("notes")


def test_the_factors_after_an_outage(ring: dict[str, Any]) -> None:
    states = _states(ring, "pandapower")
    document = _document()
    for lost in ("branch:1-2-1", "branch:3-1-1"):
        answer = _ask(states, "pandapower", kind="otdf", outage=lost)
        expected = _expected(document, lost)["ptdf"]
        assert np.abs(expected - _expected(document)["ptdf"]).max() > 0.1
        np.testing.assert_allclose(_dense(answer, document), expected, atol=1e-9)


@pytest.mark.parametrize("name", ["npcc", *sorted(AWKWARD)])
def test_the_engines_agree(name: str, tmp_path: Path) -> None:
    case = AWKWARD.get(name, ("npcc/npcc.raw", None))
    exchange = exchange_of(opened(tmp_path, *case), tmp_path)
    states = _states(exchange, *ENGINES)
    size = len(exchange["document"]["buses"])
    for kind in SHARED:
        sides = [
            ComparisonInput.from_document(
                matrix_document(
                    _ask(states, engine, kind=kind),
                    engine=EngineBlock(name=engine, versions={}), study=None,
                )
            )
            for engine in ENGINES
        ]
        found = compare_documents(*sides, tolerances={}).matrix
        assert found is not None and found.kind == kind
        assert (found.outside_tolerance, found.notes) == (0, []), kind
        assert found.compared_entries >= size * size - size, kind
        assert not found.unmatched_rows.missing_in_comparison, kind
        assert not found.unmatched_cols.missing_in_comparison, kind


@pytest.mark.parametrize(
    ("engine", "args", "words"),
    [
        ("veragrid", {"kind": "otdf"}, "veragrid has no otdf matrix"),
        ("pandapower", {"kind": "adjacency"}, "pandapower has no adjacency matrix"),
        ("pandapower", {"kind": "nodal"}, "unknown network matrix 'nodal'"),
        ("pandapower", {"kind": "otdf"}, "needs outage"),
        ("pandapower", {"kind": "otdf", "outage": "branch:7-8-1"}, "no branch 'branch:7-8-1'"),
        ("pandapower", {"kind": "otdf", "outage": "branch:3-1-9"}, "out of service already"),
        ("pandapower", {"kind": "otdf", "outage": "branch:4-3-1"}, "splits the network"),
        ("pandapower", {"kind": "ptdf", "outage": "branch:1-2-1"}, "for the otdf matrix alone"),
    ],
)
def test_what_cannot_be_made_is_refused(
    ring: dict[str, Any], engine: str, args: dict[str, Any], words: str
) -> None:
    states = _states(ring, engine)
    with pytest.raises(ElementValidationError, match=words):
        _ask(states, engine, **args)


def test_a_matrix_too_large_for_an_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tensa.engines.matrix_answer.MAX_VALUES", 30)
    check_size(_document(), "ybus")
    with pytest.raises(ElementValidationError, match="7 rows and 5 columns"):
        check_size(_document(), "ptdf")


def test_a_run_is_refused_before_it_starts_and_the_listing_says_why() -> None:
    item = analysis("matrices")
    bare = CaseDocument(name="bare", buses=[BusRecord(key="bus:1", number=1, type="ref")])
    listed = {engine: _engine_out(item, engine, bare).choices["kind"] for engine in item.engines}
    assert listed["sienna"] == ["ptdf", "lodf", "ybus", "incidence"]
    assert "otdf" in listed["pandapower"] and "otdf" not in listed["veragrid"]
    assert "adjacency" in listed["veragrid"] and "adjacency" not in listed["pandapower"]
    assert _engine_out(analysis("dcpf"), "sienna", bare).choices == {}
    for engine, kinds in listed.items():
        for kind in KINDS:
            body = AnalysisRunRequest(routine="matrices", engines=[engine], options={"kind": kind})
            if kind in kinds:
                assert _checked(body)[1].options["kind"] == kind
                continue
            with pytest.raises(HTTPException, match=f"{engine} has no {kind} matrix") as refused:
                _checked(body)
            assert refused.value.status_code == 422
