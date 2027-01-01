"""Three-phase and unbalanced faults against worked examples, and IEC 60909 in closed form.

pandapower works out the currents of IEC 60909, which are not those of the network before the
fault: the standard puts a voltage factor behind corrected impedances. VeraGrid puts the fault
on the voltages of the power flow. Each is held to its own method, and to the book where the
two methods come to the same.
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from tests._engines import need
from tests.published._bench import CASES, Bench
from tests.published._network import Branch, Machine, Network, fault_currents

pytestmark = pytest.mark.integration

_SRM = (
    "SRM Institute, EE0308 Power System Analysis, chapter 4, {} (network of problem 9), "
    "https://webstor.srmist.edu.in/web_assets/srm_mainsite/files/files/Chapter4.pdf"
)
_NPTEL = (
    "NPTEL 108107028 Computer Aided Power System Analysis (IIT Roorkee), module 4, {}, "
    "https://archive.nptel.ac.in/content/storage2/courses/108107028/module4/"
)
_IEC = "IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test"
_SUPERPOSED = "the fault on the power flow by superposition, Zbus and power flow of tests/published/_network.py"

#: The ratios of the two-machine network: X0 = 0.04 + 3 x 0.05 of a machine, 0.5 of the line.
_RATIOS = {
    "line_r0_r1": 1.0, "line_x0_x1": 0.5 / 0.15, "line_b0_b1": 1.0, "transformer_connection": "YNyn",
    "transformer_x0_x1": 1.0, "machine_x2_x1": 1.0, "machine_x0_x1": 0.95,
}
#: pandapower with the pre-fault voltage of the power flow, which is what the books take.
_AS_THE_BOOK = {"pandapower": {"method": "power_flow"}}
_FAULTS = ("line_to_ground", "line_to_line", "double_line_to_ground")


def _currents(network: Network, tables: dict[str, Any], table: str = "study") -> dict[str, float]:
    """The currents per unit by bus, from the answer in kA."""
    rows = tables["study"]["tables"]["buses"] if table == "study" else tables[table]["buses"]
    return {row["key"]: row["ik_ka"] / network.kiloamperes(int(row["key"][4:])) for row in rows}


def test_the_faults_of_two_machines_and_a_line(bench: Bench) -> None:
    """The book works with impedances of four decimals, one of which is 0.1437."""
    network = Network.read(CASES / "srm4.raw")
    bench.open("Two machines, one line (SRM)", "srm4.raw", "srm4.dyr")
    for fault, connection, bus, value, example in (
        ("line_to_ground", "YNyn", "bus:3", 5.5648, "example 6"),
        ("line_to_line", "YNyn", "bus:3", 5.1061, "example 7"),
        ("double_line_to_ground", "Dyn", "bus:4", math.hypot(6.0266, 2.8642), "example 8"),
    ):
        options = {**_RATIOS, "fault_type": fault, "transformer_connection": connection}
        found = bench.run("unbalanced_fault", options=options, engine_options=_AS_THE_BOOK)
        for engine, tables in found.items():
            bench.check("unbalanced_fault", engine, f"{fault} current", _currents(network, tables)[bus],
                        value, unit="pu", rel=4e-4, source=_SRM.format(example))


def test_every_bus_and_fault_of_the_two_machine_network(bench: Bench) -> None:
    """With an impedance in the fault, unequal sequences and each transformer connection."""
    network = Network.read(CASES / "srm4.raw")
    bench.open("Two machines, one line (SRM)", "srm4.raw", "srm4.dyr")
    z1, z2 = network.zbus(1), network.zbus(2, machine=1.3)
    for connection in ("YNyn", "Dyn", "YNd", "Yy"):
        z0 = network.zbus(0, line=complex(1.0, 0.5 / 0.15), machine=0.95, connection=connection)
        for fault in _FAULTS:
            options = {**_RATIOS, "fault_type": fault, "transformer_connection": connection,
                       "machine_x2_x1": 1.3, "r_fault_pu": 0.02, "x_fault_pu": 0.05}
            expected = {
                f"bus:{bus}": fault_currents(z1[i, i], z2[i, i], z0[i, i], zf=0.02 + 0.05j)[fault]
                for bus, i in network.index.items()
            }
            found = bench.run("unbalanced_fault", options=options, engine_options=_AS_THE_BOOK)
            for engine, tables in found.items():
                bench.check("unbalanced_fault", engine, f"{fault} through an impedance, {connection}",
                            _currents(network, tables), expected, unit="pu", abs=1e-6, rel=1e-5,
                            kind="closed-form", source="sequence networks joined at the fault, Zbus in the test")


def test_the_faults_of_the_five_bus_example(bench: Bench) -> None:
    """A three-phase fault in the book is at 1 pu, which IEC 60909 multiplies by c = 1.1.

    At a rated power factor of 1 its correction of a machine is c as well and takes that out
    again, so what is left of the standard is the correction of the transformers.
    """
    network = Network.read(CASES / "nptel5.raw")
    bench.open("Five buses (NPTEL)", "nptel5.raw", "nptel5.dyr")
    for engine, tables in bench.run("short_circuit", engines=["veragrid"]).items():
        bench.check("short_circuit", engine, "three-phase fault at bus 5",
                    _currents(network, tables, "short_circuit")["bus:5"], 5.7143, unit="pu", abs=5e-5,
                    source=_NPTEL.format("lecture 10, Z(1) at bus 5 = j0.175"))
    options = {**_RATIOS, "fault_type": "line_to_line", "x_fault_pu": 0.1}
    for engine, tables in bench.run("unbalanced_fault", options=options, engine_options=_AS_THE_BOOK).items():
        bench.check("unbalanced_fault", engine, "line-to-line current through j0.1",
                    _currents(network, tables)["bus:5"], 3.849, unit="pu", abs=5e-4,
                    source=_NPTEL.format("lecture 11, line-to-line fault at bus 5"))


#: The reactance on the machine's own base, and the rating of each transformer over the system's.
_WSCC9 = ({1: 0.0608, 2: 0.1198, 3: 0.1813}, {})
_MESH6 = ({1: 0.25, 2: 0.20}, {"branch:3-1-1": 2.5, "branch:4-2-1": 1.5})
_FILES = {"wscc9_classical": ("WSCC 9, classical", _WSCC9),
          "mesh6": ("Six buses with taps, a shifter and parallel circuits", _MESH6)}


def _iec(system: str, power_factor: float) -> dict[str, Any]:
    """The factors of IEC 60909-0 on a machine and on a transformer, for the largest current."""
    own, rating = _FILES[system][1]
    sine = math.sqrt(1.0 - power_factor**2)

    def machine(unit: Machine) -> float:
        return 1.1 / (1.0 + own[unit.bus] * sine)

    def transformer(branch: Branch) -> float:
        return 0.95 * 1.1 / (1.0 + 0.6 * branch.z.imag * rating.get(branch.key, 1.0))

    return {"machine_factor": machine, "transformer_factor": transformer}


@pytest.mark.parametrize("system", _FILES)
def test_iec_60909_in_closed_form(bench: Bench, system: str) -> None:
    """Loads, shunts and charging are left out, the machines and transformers corrected."""
    network = Network.read(CASES / f"{system}.raw")
    bench.open(_FILES[system][0], f"{system}.raw", f"{system}.dyr")
    for power_factor in (0.85, 1.0):
        factors = _iec(system, power_factor)
        # pandapower leaves the phase shifts out, and says so.
        z1 = network.unshifted().zbus(1, charging=False, **factors)
        given = {"engines": ["pandapower"], "engine_options": {"pandapower": {"rated_power_factor": power_factor}}}
        for impedance in (0.0, 0.01 + 0.02j):
            options = {"r_fault_pu": impedance.real, "x_fault_pu": impedance.imag}
            tables = bench.run("short_circuit", options=options, **given)["pandapower"]
            expected = {f"bus:{b}": 1.1 / abs(z1[i, i] + impedance) for b, i in network.index.items()}
            bench.check("short_circuit", "pandapower",
                        f"initial current, cos(phi) = {power_factor}, fault impedance {impedance}",
                        _currents(network, tables, "short_circuit"), expected, unit="pu", rel=1e-6,
                        kind="closed-form", source=_IEC)
        z0 = network.zbus(0, **_ZERO, **factors)
        for fault in _FAULTS:
            tables = bench.run("unbalanced_fault", options={**_UNLIKE, "fault_type": fault, "machine_x2_x1": 1.0},
                               **given)["pandapower"]
            expected = {f"bus:{b}": fault_currents(z1[i, i], z1[i, i], z0[i, i], 1.1)[fault]
                        for b, i in network.index.items()}
            bench.check("unbalanced_fault", "pandapower", f"IEC {fault}, cos(phi) = {power_factor}",
                        _currents(network, tables), expected, unit="pu", rel=1e-5, kind="closed-form", source=_IEC)


#: Sequences that differ from one another in every device, for the request and for ``zbus``.
_UNLIKE = {"line_r0_r1": 2.0, "line_x0_x1": 3.0, "line_b0_b1": 0.6, "transformer_connection": "YNyn",
           "transformer_x0_x1": 0.9, "machine_x2_x1": 1.2, "machine_x0_x1": 0.5}
_ZERO: dict[str, Any] = {"line": complex(2.0, 3.0), "line_b": 0.6, "transformer": 0.9, "machine": 0.5}


@pytest.mark.parametrize("system", _FILES)
def test_faults_on_the_voltages_of_the_power_flow(bench: Bench, system: str) -> None:
    """A loaded network: each fault starts from the voltage its bus had."""
    network = Network.read(CASES / f"{system}.raw")
    v = network.power_flow()
    bench.open(_FILES[system][0], f"{system}.raw", f"{system}.dyr")
    z1 = network.zbus(1, shunts=True)
    for impedance in (0.0, 0.01 + 0.02j):
        options = {"r_fault_pu": impedance.real, "x_fault_pu": impedance.imag}
        tables = bench.run("short_circuit", engines=["veragrid"], options=options)["veragrid"]
        expected = {f"bus:{b}": abs(v[i] / (z1[i, i] + impedance)) for b, i in network.index.items()}
        bench.check("short_circuit", "veragrid", f"current of the fault, impedance {impedance}",
                    _currents(network, tables, "short_circuit"), expected, unit="pu", rel=1e-5,
                    kind="independent", source=_SUPERPOSED)
    # VeraGrid leaves the loads out of the impedances, and the shunts out of those of the negative
    # and the zero sequence, and says so. pandapower has both in the first two sequences.
    for engine, second, more in (("veragrid", {}, {"shunts": True}),
                                 ("pandapower", {"loads": v, "shunts": True}, {"loads": v, "shunts": True})):
        first, negative = network.zbus(1, **more), network.zbus(2, machine=1.2, **second)
        z0 = network.zbus(0, **_ZERO)
        for fault in _FAULTS:
            tables = bench.run("unbalanced_fault", engines=[engine], options={**_UNLIKE, "fault_type": fault},
                               engine_options={k: o for k, o in _AS_THE_BOOK.items() if k == engine})[engine]
            expected = {f"bus:{b}": fault_currents(first[i, i], negative[i, i], z0[i, i], abs(v[i]))[fault]
                        for b, i in network.index.items()}
            bench.check("unbalanced_fault", engine, f"{fault} on the power flow", _currents(network, tables),
                        expected, unit="pu", rel=1e-5, kind="independent", source=_SUPERPOSED)


def test_a_user_of_both_engines_is_told_why_the_currents_differ(bench: Bench) -> None:
    need("pandapower", "veragrid")
    bench.open(_FILES["mesh6"][0], "mesh6.raw", "mesh6.dyr")
    relay = {"key": "branch:3-5-1", "end": "from", "curve": "standard", "pickup_ka": 0.3, "time_multiplier": 0.1}
    for analysis, options in (
        ("short_circuit", {}),
        ("unbalanced_fault", {**_UNLIKE, "fault_type": "line_to_ground"}),
        ("protection", {"relays": [relay], "fault_bus": "bus:5"}),
    ):
        answer = bench.request("POST", "analyses", {
            "routine": analysis, "engines": ["pandapower", "veragrid"], "options": options,
            "engine_options": {"pandapower": {"rated_power_factor": 0.85}}})
        for outcome in answer["outcomes"]:
            assert outcome["ran"], outcome["problem"]
            assert any("IEC 60909" in note and "power flow" in note for note in outcome["notes"]), outcome["notes"]
            # The shifters of this case are in a loop, which only one of the two methods sees.
            left_out = [note for note in outcome["notes"] if note.startswith("The phase shift of these")]
            assert bool(left_out) == (outcome["engine"] == "pandapower"), outcome["notes"]
