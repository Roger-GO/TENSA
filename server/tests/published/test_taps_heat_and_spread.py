"""Power flows with something more in them: tap changers, warm conductors, loads that are not
known exactly, and how near each bus is to collapse."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest
from scipy.optimize import brentq, minimize_scalar
from scipy.stats import norm

from tests.published._bench import CASES, Bench
from tests.published._net import BS, GS, KV, PD, QD, RATE, RATIO, B, Net, R, X
from tests.published._run import column

pytestmark = pytest.mark.integration

_NEWTON = "a power flow at each position by Newton's method, tests/published/_net.py"


@pytest.mark.parametrize(
    ("bus", "v_set", "lowest"), [("bus:5", 1.03, -10), ("bus:5", 1.03, -1), ("bus:5", 0.96, -10)]
)
def test_a_tap_goes_to_the_first_position_in_the_band(
    bench: Bench, bus: str, v_set: float, lowest: int
) -> None:
    """The transformer 2-5 holds bus 5. Every position is solved here, and the tap has to be at
    the first one from 0 that is in the band, or at its last where none is."""
    bench.open("7 buses with a phase shifter", "shifter7.m")
    net = Net(CASES / "shifter7.m")
    at, place = net.branch_keys().index("branch:2-5-1"), net.bus_keys().index(bus)
    step, band, before = 0.0125, 0.02, float(net.branch[at, RATIO])
    volts = {}
    for position in range(lowest, 11):
        net.branch[at, RATIO] = before * (1 + position * step)
        volts[position] = float(abs(net.solve())[place])
    held = [p for p, v in volts.items() if abs(v - v_set) <= band / 2 + 1e-9]
    # A lower ratio on the from side raises the voltage behind it.
    position = min(held, key=abs) if held else (lowest if volts[0] < v_set else 10)
    control = {"key": "branch:2-5-1", "bus": bus, "v_set_pu": v_set, "band_pu": band,
               "step_pct": 100 * step, "lowest": lowest, "highest": 10}
    for engine, tables in bench.run("tap_control", options={"controls": [control]}).items():
        study = tables["study"]
        row = study["tables"]["taps"][0]
        for name, expected, unit, room in (
            ("position", position, "1", 0.0), ("ratio", before * (1 + position * step), "1", 1e-9),
            ("v_pu", volts[position], "pu", 1e-5), ("v_before_pu", volts[0], "pu", 1e-5),
        ):
            bench.check("tap_control", engine, f"{name}, set to {v_set}, from {lowest}", row[name],
                        expected, unit=unit, abs=room, kind="independent", source=_NEWTON)
        assert row["held"] is bool(held)
        assert study["summary"] == {"held": int(bool(held)), "at_limit": int(not held)}


_IEEE = (
    "the heat balance of IEEE Std 738-2012, equations 3a, 3b, 4a, 5a, 13a, 14a and 15a as in "
    "https://github.com/statnett/linerate, solved in the test"
)
_KM, _OHM_KM = 40.0, 0.07283


def _ieee_738(amperes: float, ohm_m: float, alpha: float, reference: float, diameter: float,
              air: float, wind: float, angle: float, sun: float, surface: float) -> float:
    """The temperature in degrees at which a metre of conductor gives off what it takes up."""
    turn = math.radians(angle)
    across = 1.194 - math.cos(turn) + 0.194 * math.cos(2 * turn) + 0.368 * math.sin(2 * turn)

    def left(t: float) -> float:
        film, rise = (t + air) / 2, t - air
        density = 1.293 / (1 + 0.00367 * film)
        viscosity = 1.458e-6 * (film + 273) ** 1.5 / (film + 383.4)
        carries = 2.424e-2 + 7.477e-5 * film - 4.407e-9 * film**2
        reynolds = diameter * density * wind / viscosity
        forced = across * carries * rise * max(1.01 + 1.35 * reynolds**0.52, 0.754 * reynolds**0.6)
        still = 3.645 * density**0.5 * diameter**0.75 * max(rise, 0.0) ** 1.25
        glow = math.pi * diameter * 5.67e-8 * surface * ((t + 273) ** 4 - (air + 273) ** 4)
        heat = amperes**2 * ohm_m * (1 + alpha * (t - reference)) + surface * diameter * sun
        return heat - max(forced, still) - glow

    return float(brentq(left, air, 400.0))


@pytest.mark.parametrize("model", ["rated_rise", "weather"])
@pytest.mark.parametrize("file", ["ww6.m", "shifter7.m"])
def test_the_temperature_of_two_lines(bench: Bench, model: str, file: str) -> None:
    """The network and the conductors are solved together here as well: the resistance of each
    line at the temperature of its current, until neither moves."""
    bench.open({"ww6.m": "Wood and Wollenberg 6-bus", "shifter7.m": "7 buses with a phase shifter"}[file], file)
    net = Net(CASES / file)
    keys = net.branch_keys()
    named = ["branch:1-2-1", "branch:2-3-1"]
    at = [keys.index(key) for key in named]
    alpha, reference, air, rise = 0.00403, 20.0, 40.0, 35.0
    weather = {"wind_m_s": 0.61, "wind_angle_deg": 60.0, "sun_w_m2": 900.0}
    before, warm = net.branch[:, R].copy(), dict.fromkeys(named, air)
    kv = net.bus[net.f, KV]
    lines: list[dict[str, Any]] = []
    for key, m in zip(named, at, strict=True):
        row: dict[str, Any] = {"key": key, "r_ref_celsius": reference, "alpha": alpha}
        if model == "weather":
            # The length at which the line has the resistance of a Drake conductor.
            ohm = before[m] * kv[m] ** 2 / net.base
            row |= {"length_km": ohm / _OHM_KM, "diameter_mm": 28.14}
        else:
            row["rated_rise_k"] = rise
        lines.append(row)
    r = before.copy()
    for _ in range(100):
        v = net.solve(r=r)
        series = np.abs(v[net.f] / np.where(net.branch[:, RATIO] == 0, 1, net.branch[:, RATIO]) - v[net.t]) / abs(
            r + 1j * net.branch[:, X])
        last = dict(warm)
        for key, m in zip(named, at, strict=True):
            if model == "weather":
                amperes = series[m] * net.base * 1e3 / (math.sqrt(3) * kv[m])
                warm[key] = _ieee_738(amperes, _OHM_KM / 1e3, alpha, reference, 0.02814, air,
                                      weather["wind_m_s"], weather["wind_angle_deg"],
                                      weather["sun_w_m2"], 0.5)
            else:
                # The losses over those at the rating, where the rise is the rated one.
                rated = 1 + alpha * (air + rise - reference)
                now = r[m] / before[m] * (series[m] * net.base / net.branch[m, RATE]) ** 2
                warm[key] = air + rise * now / rated
            r[m] = before[m] * (1 + alpha * (warm[key] - reference))
        if max(abs(warm[key] - last[key]) for key in named) < 1e-9:
            break
    ends = net.flows(net.solve(r=r), r)
    losses = float((ends[0] + ends[1]).real.sum())
    options = {"lines": lines, "air_celsius": air, "model": model, **(weather if model == "weather" else {})}
    source = _IEEE if model == "weather" else "the rise in proportion to the losses, solved in the test"
    for engine, tables in bench.run("line_temperature", options=options).items():
        study = tables["study"]
        rows = study["tables"]["lines"]
        room = {"weather": 1.0, "rated_rise": 1e-3}[model]
        bench.check("line_temperature", engine, f"temperature of the lines, {model}",
                    column(rows, "celsius"), warm, unit="°C", abs=room,
                    kind="independent" if model == "weather" else "closed-form", source=source)
        bench.check("line_temperature", engine, f"losses with the lines warm, {model}",
                    study["summary"]["loss_mw"], losses, unit="MW",
                    rel=2e-3 if model == "weather" else 1e-6,
                    kind="independent" if model == "weather" else "closed-form", source=source)


@pytest.mark.parametrize("method", ["latin_hypercube", "monte_carlo"])
def test_the_spread_of_voltages_and_flows(bench: Bench, method: str) -> None:
    """With loads that vary little the network is linear, so the deviation of a voltage or a
    flow is the root of the sum of the squares of what each load does to it. The room is four
    standard errors of the number of samples."""
    bench.open("7 buses with a phase shifter", "shifter7.m")
    net = Net(CASES / "shifter7.m")
    samples, spread, load = 4000, 0.02, net.load.copy()

    def found() -> tuple[Any, Any, Any]:
        v = net.solve()
        one, two = net.flows(v)
        return abs(v), one.real, np.maximum(abs(one), abs(two))

    middle = found()
    moves: list[list[Any]] = [[], [], []]
    for bus in np.flatnonzero(net.bus[:, [PD, QD]].any(axis=1)):
        sides = []
        for sign in (1, -1):
            net.load = load.copy()
            net.load[bus] *= 1 + sign * spread
            sides.append(found())
        for part in range(3):
            moves[part].append((sides[0][part] - sides[1][part]) / 2)
    std = [np.sqrt((np.array(part) ** 2).sum(axis=0)) for part in moves]
    free = std[0] > 1e-9
    options = {"method": method, "samples": samples, "load_sigma_pct": 100 * spread, "seed": 3}
    source = "the slopes of the power flow by each load, tests/published/_net.py, added as squares"
    buses, branches = net.bus_keys(), net.branch_keys()
    for engine, tables in bench.run("stochastic_pflow", options=options).items():
        study = tables["study"]
        assert study["summary"]["samples"] == samples
        for table, name, unit, keys, mean, deviation, which in (
            ("buses", "v", "pu", buses, middle[0], std[0], free),
            ("branches", "p", "mw", branches, middle[1], std[1], net.on),
        ):
            rows = study["tables"][table]
            for i in np.flatnonzero(which):
                # One check for each, because the room is that of its own deviation.
                room = 4 * float(deviation[i]) / math.sqrt(samples)
                bench.check("stochastic_pflow", engine, f"mean at {keys[i]}, {method}",
                            column(rows, f"{name}_mean_{unit}")[keys[i]], float(mean[i]), unit=unit,
                            abs=room + 1e-4 * abs(float(mean[i])), kind="independent", source=source)
            chosen = np.flatnonzero(which)
            bench.check("stochastic_pflow", engine, f"deviations of the {table}, {method}",
                        column(rows, f"{name}_std_{unit}"),
                        {keys[i]: float(deviation[i]) for i in chosen}, unit=unit,
                        rel=4 / math.sqrt(2 * samples) + 0.01, kind="independent", source=source)
        near = {}
        for i in np.flatnonzero(net.on):
            if std[2][i] > 0:
                near[branches[i]] = float(norm.sf((net.branch[i, RATE] - middle[2][i]) / std[2][i]))
        bench.check("stochastic_pflow", engine, f"chance of overload, {method}",
                    column(study["tables"]["branches"], "overload_probability"), near, unit="1",
                    abs=4 * 0.5 / math.sqrt(samples), kind="independent", source=source)


def _distance(sigma: complex) -> float:
    """How far sigma is from the curve Re = Im^2 - 1/4, looked for along the curve."""
    best = min(
        (minimize_scalar(lambda y: abs(sigma - complex(y * y - 0.25, y)), bounds=(low, low + 0.5),
                         method="bounded", options={"xatol": 1e-12}) for low in np.arange(-3, 3, 0.5)),
        key=lambda found: found.fun)
    return float(best.fun)


@pytest.mark.parametrize(
    ("system", "file"), [("2 buses", "two2.m"), ("7 buses with a phase shifter", "shifter7.m")]
)
@pytest.mark.parametrize("embedding", ["dpr", "classical"])
def test_sigma_at_every_bus(bench: Bench, system: str, file: str, embedding: str) -> None:
    """u = 1 + sigma / conj(u), with u the voltage over the one without injections."""
    bench.open(system, file)
    net = Net(CASES / file)
    v = net.solve()
    net.branch[:, B] = net.bus[:, BS] = net.bus[:, GS] = 0.0
    y = net.ybus()
    inner = [i for i in range(net.n) if i != net.ref]
    none = np.full(net.n, v[net.ref])
    none[inner] = np.linalg.solve(y[np.ix_(inner, inner)], -y[inner, net.ref] * v[net.ref])
    u = v / none
    sigma = u.conj() * (u - 1)
    if file == "two2.m":
        # A load p + jq behind z at 1 pu: sigma is -z (p - jq).
        assert sigma[1] == pytest.approx(-0.2j * (0.8 - 0.3j), abs=1e-9)
    kind = "closed-form" if file == "two2.m" else "independent"
    source = "the definition of sigma on the solved voltages, tests/published/_net.py"
    keys = net.bus_keys()
    engine_options = {"veragrid": {"embedding": embedding}}
    for engine, tables in bench.run("sigma", engine_options=engine_options).items():
        study = tables["study"]
        rows = study["tables"]["buses"]
        for name, values in (("sigma_re", sigma.real), ("sigma_im", sigma.imag),
                             ("distance", [_distance(complex(one)) for one in sigma])):
            bench.check("sigma", engine, f"{name}, {embedding}", {k: column(rows, name)[k] for k in keys[1:]},
                        dict(zip(keys[1:], map(float, values[1:]), strict=True)), unit="1", abs=1e-5,
                        kind=kind, source=source)
        near = min(keys[1:], key=lambda k: _distance(complex(sigma[keys.index(k)])))
        assert study["summary"]["critical_key"] == near
