"""VeraGrid's sigma analysis against the two-bus equation and an admittance matrix of our own."""

from __future__ import annotations

import cmath
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._engines import need
from tests._exchange import make_exchange

need("veragrid")

SOURCE_PU = 1.05
R, X = 0.02, 0.1


def _document(p_mw: float, q_mvar: float, **changes: Any) -> dict[str, Any]:
    """Two units hold bus 1 at 1.05 pu, and one line feeds the load of bus 2."""
    return {
        "name": "two-bus", "base_mva": 100.0,
        "buses": [
            {"key": "bus:1", "number": 1, "vn_kv": 110.0, "type": "ref", "v_pu": SOURCE_PU,
             "angle_deg": 0.0},
            {"key": "bus:2", "number": 2, "vn_kv": 110.0, "type": "pq", "v_pu": 1.0,
             "angle_deg": 0.0}],
        "lines": [{"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": R, "x_pu": X,
                   "b_pu": 0.0}],
        "generators": [
            {"key": f"gen:1-{ident}", "bus": 1, "id": ident, "p_mw": 10.0, "q_mvar": 0.0,
             "v_set_pu": SOURCE_PU, "q_min_mvar": -900.0, "q_max_mvar": 900.0}
            for ident in "12"],
        "loads": [{"key": "load:2-1", "bus": 2, "id": "1", "p_mw": p_mw, "q_mvar": q_mvar}],
        **changes,
    }


def _state(folder: Path, document: dict[str, Any]) -> Any:
    checked = validate_case_document(document)
    return _loaded({
        "document": checked.model_dump(mode="json", by_alias=True),
    })


def _loaded(exchange: dict[str, Any]) -> Any:
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange(exchange)
    return state


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> Any:
    folder = tmp_path_factory.mktemp("sigma")
    return _loaded(make_exchange(folder, "ieee14/ieee14.raw", "ieee14/ieee14.dyr"))


def _run(state: Any, **options: Any) -> dict[str, Any]:
    return run_routine("veragrid", state, {"routine": "sigma", "options": options})


def _rows(answer: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {row["key"]: row for row in answer["tables"]["buses"]}


def _distance(sigma: complex) -> float:
    """The distance to the parabola by looking along it, a point every 1e-5."""
    y = np.arange(-2.0, 2.0, 1e-5)
    return float(np.min(np.hypot(y**2 - 0.25 - sigma.real, y - sigma.imag)))


@pytest.mark.parametrize("embedding", ["dpr", "classical"])
def test_two_buses_have_the_sigma_of_their_equation(tmp_path: Path, embedding: str) -> None:
    answer = _run(_state(tmp_path, _document(120.0, 50.0)), embedding=embedding)
    # V2 = V1 - Z conj(S / V2) with u = V2 / V1 is u = 1 + sigma / conj(u), where
    # sigma = -Z conj(S) / V1^2.
    sigma = -complex(R, X) * complex(1.2, -0.5) / SOURCE_PU**2
    row = _rows(answer)["bus:2"]
    # The voltages behind it are solved to 1e-9 pu and the series to about 1e-7.
    assert complex(row["sigma_re"], row["sigma_im"]) == pytest.approx(sigma, abs=1e-6)
    assert row["distance"] == pytest.approx(_distance(sigma), abs=1e-6)
    assert answer["summary"]["critical_key"] == "bus:2"
    reference = _rows(answer)["bus:1"]
    # The parabola's nearest point to 0 is its tip at -1/4.
    assert (reference["sigma_re"], reference["sigma_im"]) == (0.0, 0.0)
    assert reference["distance"] == pytest.approx(0.25, abs=1e-12)


@pytest.mark.parametrize("embedding", ["dpr", "classical"])
@pytest.mark.parametrize("shares", [(1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.2, 0.3, 0.5)])
def test_a_load_that_follows_the_voltage_counts_with_what_it_draws(
    tmp_path: Path, embedding: str, shares: tuple[float, float, float]
) -> None:
    """The shares are those of constant impedance, constant current and constant power."""
    document = _document(60.0, 25.0)
    document["loads"][0]["zip"] = {"p": list(shares), "q": list(shares)}
    v = 1.0 + 0j
    for _ in range(200):
        size = abs(v)
        drawn = complex(0.6, 0.25) * (shares[0] * size**2 + shares[1] * size + shares[2])
        v = SOURCE_PU - complex(R, X) * (drawn / v).conjugate()
    answer = _run(_state(tmp_path, document), embedding=embedding)
    assert answer["converged"], answer["status"]
    row = _rows(answer)["bus:2"]
    sigma = -complex(R, X) * drawn.conjugate() / SOURCE_PU**2
    assert complex(row["sigma_re"], row["sigma_im"]) == pytest.approx(sigma, abs=1e-6)
    assert any("depend on the voltage: 1" in note for note in answer["notes"])


def test_the_distance_runs_out_where_the_load_can_grow_no_more(tmp_path: Path) -> None:
    # 1/4 + Re(sigma) - Im(sigma)^2 = 0 for the load k (120 + j50) MVA gives the largest k.
    sigma = -complex(R, X) * complex(1.2, -0.5) / SOURCE_PU**2
    a, b = -(sigma.imag**2), sigma.real
    most = (-b - math.sqrt(b * b - a)) / (2 * a)
    distances = []
    for index, share in enumerate((0.5, 0.9, 0.999, 1.01)):
        folder = tmp_path / str(index)
        folder.mkdir()
        k = share * most
        answer = _run(_state(folder, _document(120.0 * k, 50.0 * k)))
        if share > 1.0:
            assert not answer["converged"]
            assert "did not converge" in answer["status"]
        else:
            assert answer["converged"], answer["status"]
            distances.append(_rows(answer)["bus:2"]["distance"])
    assert distances[0] > distances[1] > distances[2] > 0.0
    assert distances[2] < 0.001


def test_without_load_nothing_is_used_up(tmp_path: Path) -> None:
    row = _rows(_run(_state(tmp_path, _document(0.0, 0.0))))["bus:2"]
    # The bus is at the 1.05 pu of its source, which is no loading.
    assert (row["sigma_re"], row["sigma_im"]) == pytest.approx((0.0, 0.0), abs=1e-8)
    assert row["distance"] == pytest.approx(0.25, abs=1e-8)


def _expected(document: dict[str, Any]) -> dict[str, complex]:
    """Sigma from pandapower's voltages and from no-load voltages of a matrix made here."""
    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", {"document": document}, None, None, None)
    solved = runtime.dispatch(state, "run_pflow", {}, None, None, None)
    assert solved["converged"]
    voltage = {
        bus["number"]: cmath.rect(solved["bus_voltages"][bus["key"]], solved["bus_angles"][bus["key"]])
        for bus in document["buses"] if solved["bus_voltages"].get(bus["key"]) is not None
        and math.isfinite(solved["bus_voltages"][bus["key"]])
    }
    place = {number: i for i, number in enumerate(voltage)}
    y = np.zeros((len(place), len(place)), dtype=complex)
    for branch in [*document["lines"], *document["transformers"]]:
        if not branch["in_service"] or branch["from"] not in place:
            continue
        f, t = place[branch["from"]], place[branch["to"]]
        series = 1.0 / complex(branch["r_pu"] or 0.0, branch["x_pu"])
        tap = cmath.rect(branch.get("tap") or 1.0, math.radians(branch.get("shift_deg") or 0.0))
        y[f, f] += series / abs(tap) ** 2
        y[t, t] += series
        y[f, t] -= series / tap.conjugate()
        y[t, f] -= series / tap
    held = [place[bus["number"]] for bus in document["buses"] if bus["type"] == "ref"]
    free = [i for i in range(len(place)) if i not in held]
    v = np.array(list(voltage.values()))
    source = v.copy()
    source[free] = np.linalg.solve(y[np.ix_(free, free)], -y[np.ix_(free, held)] @ v[held])
    u = v / source
    return {f"bus:{number}": complex(u[i].conjugate() * (u[i] - 1.0)) for number, i in place.items()}


def _hold(answer: dict[str, Any], expected: dict[str, complex]) -> None:
    rows = _rows(answer)
    for key, sigma in expected.items():
        # pandapower's and VeraGrid's voltages agree to about 1e-6 pu.
        given = complex(rows[key]["sigma_re"], rows[key]["sigma_im"])
        assert given == pytest.approx(sigma, abs=1e-5)
        assert rows[key]["distance"] == pytest.approx(_distance(sigma), abs=1e-5)


def test_ieee14(ieee14: Any) -> None:
    answer = _run(ieee14)
    expected = _expected(ieee14.exchange["document"])
    assert len(expected) == 14
    _hold(answer, expected)
    nearest = min((key for key in expected if key != "bus:1"), key=lambda k: _distance(expected[k]))
    assert answer["summary"]["critical_key"] == nearest


def test_two_references_a_phase_shift_and_buses_without_supply(tmp_path: Path) -> None:
    document = _document(80.0, 30.0)
    names = {3: "pq", 4: "ref", 5: "pq", 6: "pq"}
    document["buses"] += [
        {"key": f"bus:{n}", "number": n, "vn_kv": 110.0, "type": kind,
         "v_pu": 1.0 if n != 4 else 0.98, "angle_deg": 0.0} for n, kind in names.items()]
    line = document["lines"][0]
    document["lines"] += [
        {**line, "key": "branch:1-2-2", "ckt": "2", "in_service": False},
        {**line, "key": "branch:3-4-1", "from": 3, "to": 4, "b_pu": 0.04},
        {**line, "key": "branch:5-6-1", "from": 5, "to": 6}]
    document["transformers"] = [
        {**line, "key": "branch:2-3-1", "from": 2, "to": 3, "tap": 0.97, "shift_deg": 8.0}]
    document["generators"].append(
        {**document["generators"][0], "key": "gen:4-1", "bus": 4, "v_set_pu": 0.98})
    document["loads"] += [
        {"key": f"load:{n}-1", "bus": n, "id": "1", "p_mw": 20.0, "q_mvar": 5.0} for n in (3, 5)]
    state = _state(tmp_path, document)
    answer = _run(state)
    assert answer["converged"], answer["status"]
    expected = _expected(state.exchange["document"])
    assert set(expected) == {f"bus:{n}" for n in (1, 2, 3, 4)}
    _hold(answer, expected)
    for key in ("bus:5", "bus:6"):
        assert _rows(answer)[key] == {
            "key": key, "sigma_re": None, "sigma_im": None, "distance": None}
    assert any("reaches bus:5, bus:6" in note for note in answer["notes"])


def test_reactive_limits_bring_the_collapse_nearer(ieee14: Any) -> None:
    free, held = _rows(_run(ieee14)), _rows(_run(ieee14, enforce_q_limits=True))
    assert held["bus:14"]["distance"] < free["bus:14"]["distance"] - 0.01


def test_an_embedding_it_does_not_have_is_refused(ieee14: Any) -> None:
    with pytest.raises(ElementValidationError, match="embedding must be one of dpr, classical"):
        _run(ieee14, embedding="newton")


@pytest.mark.parametrize(("kind", "unit"), [("pv", True), ("ref", False), ("pq", False)])
def test_a_part_without_a_reference_is_left_out_by_name(
    tmp_path: Path, kind: str, unit: bool
) -> None:
    """Buses 3 and 4 have a unit but no reference, a reference but no unit, or neither. The
    sigma of the rest is the one it has alone."""
    alone = _document(120.0, 50.0)
    made = _document(120.0, 50.0)
    made["buses"] += [
        {"key": "bus:3", "number": 3, "vn_kv": 110.0, "type": kind, "v_pu": 1.0, "angle_deg": 0.0},
        {"key": "bus:4", "number": 4, "vn_kv": 110.0, "type": "pq", "v_pu": 1.0, "angle_deg": 0.0},
    ]
    made["lines"].append({"key": "branch:3-4-1", "from": 3, "to": 4, "ckt": "1", "r_pu": R,
                          "x_pu": X, "b_pu": 0.0})
    made["generators"].append(
        {"key": "gen:3-1", "bus": 3, "id": "1", "p_mw": 10.0, "q_mvar": 0.0, "v_set_pu": 1.0,
         "q_min_mvar": -90.0, "q_max_mvar": 90.0, "in_service": unit})
    made["loads"].append({"key": "load:4-1", "bus": 4, "id": "1", "p_mw": 10.0, "q_mvar": 1.0})
    folders = [tmp_path / "alone", tmp_path / "both"]
    for folder in folders:
        folder.mkdir()
    expected = _rows(_run(_state(folders[0], alone)))["bus:2"]
    answer = _run(_state(folders[1], made))
    assert answer["converged"], answer["status"]
    rows = _rows(answer)
    assert rows["bus:2"]["distance"] == pytest.approx(expected["distance"], abs=1e-6)
    assert rows["bus:3"]["distance"] is None and rows["bus:4"]["distance"] is None
    assert any("reaches bus:3, bus:4" in note for note in answer["notes"])
    assert answer["summary"]["critical_key"] == "bus:2"
