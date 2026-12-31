"""The evidence of the known-difference register's entries.

``test_tgov1_torque`` is the check the ``tgov1-torque`` entry names: Kundur
with GENROU and TGOV1 only, both engines through the API. Sienna hands the
machine a torque of P_m / omega where ANDES hands it P_m, which is equivalent
to the machine's damping D raised by its P_m0 on the machine base. The test
reads each machine's P_m0 from the ANDES operating point after the power flow,
applies the raise through the edit route, and holds the electromechanical
modes of the two engines' eigenvalue answers to four significant digits. The
unadjusted ANDES run must NOT match to four digits: the difference the entry
documents is real. ``test_governor_torque`` does the same for GAST and HYGOV
(``gast-torque``, ``hygov-torque``), with the governors of PSID's benchmarks
on Kundur's machines, and ``test_hygov_integral_gain`` the other difference
of ANDES's HYGOV (its integral gain does not depend on Tr), which is what the
torque leaves of ``hygov-torque``.

The other entries are ANDES exciters that leave out part of the standard
model, each shown the same way on Kundur with the benchmark's exciter on every
machine: the parameter of the missing part changes nothing in ANDES, and
Sienna with that part taken out gives ANDES's modes to four digits
(``test_esac1a_rate_feedback``: KF; ``test_exac1_transducer``: TR), and
``test_esac1a_regulator_limits`` shows ANDES's ESAC1A run unchanged with VRMAX
under its operating point. EXST1's limiter is not small-signal:
``test_exst1_output_limiter`` holds the modes equal and shows, from ANDES's own
variables, the limiter hold the field voltage where its washout output sits on
a limit and let it pass a limit the regulator's output crosses.

Markers: ``sienna`` and ``integration``; skipped where the Sienna engine is
not available, as ``test_engines_agree.py`` is.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Final

import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tensa.core.examples import _andes_cases_dir
from tensa.engines.sienna.environment import sienna_unavailable_reason

_REASON = sienna_unavailable_reason()

pytestmark = [
    pytest.mark.integration,
    pytest.mark.sienna,
    pytest.mark.skipif(_REASON is not None, reason=f"the Sienna engine is not available: {_REASON}"),
]

# Four significant digits on a real or imaginary part.
_FOUR_DIGITS = 5e-5

# The idle time after which the server ends a session: Julia starts and runs meanwhile.
_IDLE_TIMEOUT_S = 3600.0


def _genrou_tgov1_only(text: str) -> str:
    """The GENROU and TGOV1 records of a PSS/E .dyr, each ended by its ``/``."""
    records = [r.strip() for r in text.split("/") if r.strip()]
    kept = [
        r
        for r in records
        if re.split(r"[\s,]+", r)[1].strip("'") in ("GENROU", "TGOV1")
    ]
    return "".join(f"{r} /\n" for r in kept)


def _ok(response: Any) -> Any:
    assert response.status_code == 200, response.text
    return response.json()


def _modes(payload: dict[str, Any]) -> list[complex]:
    """The electromechanical modes of an eig answer: the pairs whose frequency
    is above 0.05 Hz, as complex values."""
    out = []
    for pair, frequency in zip(payload["eigenvalues"], payload["frequencies_hz"], strict=True):
        if frequency > 0.05:
            out.append(complex(pair["real"], pair["imag"]))
    return out


def _closest(value: complex, candidates: list[complex]) -> complex:
    return min(candidates, key=lambda candidate: abs(candidate - value))


def _matches_four_digits(reference: list[complex], comparison: list[complex]) -> list[tuple[complex, complex, float, float]]:
    """The pairs that fail four digits: each mode of ``reference`` matched to
    the nearest of ``comparison``, with the relative differences of the real
    and imaginary parts."""
    failures = []
    for mode in reference:
        other = _closest(mode, comparison)
        re_diff = abs(mode.real - other.real) / max(abs(mode.real), 1e-12)
        im_diff = abs(mode.imag - other.imag) / max(abs(mode.imag), 1e-12)
        if re_diff >= _FOUR_DIGITS or im_diff >= _FOUR_DIGITS:
            failures.append((mode, other, re_diff, im_diff))
    return failures


class _Bench:
    """One session for every case and every engine, so that each engine has one process."""

    def __init__(self, client: TestClient, workspace: Path) -> None:
        self._client = client
        self._workspace = workspace
        created = client.post("/api/sessions")
        assert created.status_code == 201, created.text
        self._path = f"/api/sessions/{created.json()['session_id']}"
        self._open: tuple[str, str] | None = None

    def close(self) -> None:
        assert self._client.delete(self._path).status_code == 204

    def _stand_at(self, case: tuple[str, str]) -> None:
        """Open the case of a network and dynamic data, unless it is the one that is open."""
        if case == self._open:
            return
        network, dyr = case
        (self._workspace / "dynamics.dyr").write_text(dyr)
        body = {"primary_path": network, "addfiles": ["dynamics.dyr"]}
        _ok(self._client.post(f"{self._path}/case", json=body))
        self._open = case

    def ask(self, case: tuple[str, str], engine: str, analysis: str, **body: Any) -> dict[str, Any]:
        self._stand_at(case)
        return dict(_ok(self._client.post(f"{self._path}/{analysis}", json={"engine": engine, **body})))

    def eig(self, case: tuple[str, str], engine: str) -> dict[str, Any]:
        """The eigenvalues for loads that are impedances, as those of ANDES are if nothing is said."""
        return self.ask(case, engine, "eig", **({} if engine == "andes" else {"load_model": "impedance"}))

    def modes(self, case: tuple[str, str], engine: str) -> list[complex]:
        return _modes(self.eig(case, engine))

    def told(self, case: tuple[str, str], engine: str) -> dict[str, str]:
        """What is not exact in the engine: the state of each entry of its fidelity, by key."""
        self._stand_at(case)
        found = _ok(self._client.get(f"{self._path}/fidelity?engine={engine}"))
        assert found["engine"] == engine
        return {entry["key"]: entry["state"] for entry in found["entries"]}

    def raised_modes(self, case: tuple[str, str]) -> list[complex]:
        """The modes in ANDES with the D of each of the four machines raised by its P_m0.

        The topology lists the machines among the generators (kind ``GENROU``, with ``Sn``, the
        machine MVA base, and ``gen``, the static generator it stands on). P_m0 is the machine's
        mechanical power at the operating point: its static generator's output from the power
        flow, in MW, over ``Sn``.
        """
        flow = self.ask(case, "andes", "pflow")
        assert flow["converged"] is True
        machines = [
            entry
            for entry in _ok(self._client.get(f"{self._path}/topology"))["generators"]
            if entry["kind"] == "GENROU"
        ]
        assert len(machines) == 4
        for machine in machines:
            params = machine["params"]
            p_m0 = float(flow["generator_outputs"][str(params["gen"])]["p"]) / float(params["Sn"])
            _ok(
                self._client.put(
                    f"{self._path}/elements/GENROU/{machine['idx']}",
                    json={"params": {"D": float(params["D"]) + p_m0}},
                )
            )
        found = self.modes(case, "andes")
        self._open = None  # what is open is no longer the case of the files
        return found


@pytest.fixture(scope="module")
def bench(tmp_path_factory: pytest.TempPathFactory) -> Iterator[_Bench]:
    from tests.published._bench import CASES

    workspace = tmp_path_factory.mktemp("known") / "ws"
    workspace.mkdir(mode=0o700)
    (workspace / "kundur.raw").write_bytes((_kundur() / "kundur.raw").read_bytes())
    (workspace / "kundur12_6.raw").write_bytes((CASES / "kundur12_6.raw").read_bytes())
    app = make_app(
        workspace=workspace,
        bind_host="127.0.0.1",
        bind_port=8000,
        extra_allowed_hosts=frozenset({"testserver"}),
        extra_allowed_origins=frozenset({"http://testserver", "http://localhost"}),
        idle_timeout_seconds=_IDLE_TIMEOUT_S,
    )
    with TestClient(app) as client:
        opened = _Bench(client, workspace)
        yield opened
        opened.close()


def _kundur() -> Path:
    cases = _andes_cases_dir()
    assert cases is not None
    return cases / "kundur"


def _kundur_with(dyr: str, *models: str) -> tuple[str, str]:
    """Kundur's network with dynamic data that has each of the models on its four machines."""
    for model in ("GENROU", *models):
        assert dyr.count(f"'{model}'") == 4, model
    return "kundur.raw", dyr


def _full_dyr() -> str:
    return (_kundur() / "kundur_full.dyr").read_text()


def test_tgov1_torque(bench: _Bench) -> None:
    case = _kundur_with(_genrou_tgov1_only(_full_dyr()), "TGOV1")
    sienna_modes = bench.modes(case, "sienna")
    plain_modes = bench.modes(case, "andes")
    assert len(sienna_modes) == len(plain_modes)
    assert len(sienna_modes) > 0

    # The difference the entry documents: unadjusted, at least one mode is off
    # by more than four digits.
    assert _matches_four_digits(sienna_modes, plain_modes)

    raised_modes = bench.raised_modes(case)
    assert len(raised_modes) == len(sienna_modes)

    failures = _matches_four_digits(sienna_modes, raised_modes)
    assert failures == [], (
        f"{len(failures)} mode(s) off by more than four digits: "
        + "; ".join(
            f"{mode} vs {other} (re {re_diff:.2e}, im {im_diff:.2e})"
            for mode, other, re_diff, im_diff in failures
        )
    )

    # The fidelity endpoint reports the governors for Sienna and nothing for ANDES.
    told = bench.told(case, "sienna")
    assert {key: state for key, state in told.items() if key.endswith("/governor")} == {
        f"gen:{bus}-1/governor": "known-difference:tgov1-torque" for bus in (1, 2, 3, 4)
    }
    assert bench.told(case, "andes") == {}


# ---------------------------------------------------------------------------
# esac1a-rate-feedback
# ---------------------------------------------------------------------------

# The ESAC1A of PowerSimulationsDynamics's ESAC1A benchmark, in PSS/E's column
# order (TR TB TC KA TA VAMAX VAMIN TE KF TF KC KD KE E1 SE(E1) E2 SE(E2) VRMAX
# VRMIN), with the rate feedback gain KF and VRMAX left to the caller (the
# benchmark's are 0.02 and 10).
_ESAC1A_RECORD = (
    "{bus} 'ESAC1A' 1 0.01 0.1 0.0 200.0 0.05 7.0 -7.0 1.333 {kf} 0.8 "
    "0.0 0.0 1.0 0.0 0.0 0.0 0.0 {vrmax} -10.0 /\n"
)

# The cases of the ESAC1A checks: (KF, VRMAX).
# ``vrmax1`` puts VRMAX under the regulator output of the operating point
# (about 1.9 pu), where a clamp on V_R, which PSS/E and Sienna have, leaves the
# exciter no equilibrium; only ANDES runs it.
_ESAC1A_CASES: Final = {"kf": (0.02, 10.0), "no_kf": (0.0, 10.0), "vrmax1": (0.02, 1.0)}


def _genrou_esac1a(text: str, kf: float, vrmax: float) -> str:
    """The GENROU records of a PSS/E .dyr, each machine given the benchmark's
    ESAC1A with rate feedback gain ``kf`` and upper limit ``vrmax``."""
    machines = _genrou_tgov1_only(text)
    records = [r for r in machines.split("/\n") if "'GENROU'" in r]
    buses = [int(re.split(r"[\s,]+", r.strip())[0]) for r in records]
    exciters = "".join(_ESAC1A_RECORD.format(bus=bus, kf=kf, vrmax=vrmax) for bus in buses)
    return "".join(f"{r}/\n" for r in records) + exciters


def _esac1a_case(name: str) -> tuple[str, str]:
    return _kundur_with(_genrou_esac1a(_full_dyr(), *_ESAC1A_CASES[name]), "ESAC1A")


def test_esac1a_rate_feedback(bench: _Bench) -> None:
    """ANDES's ESAC1A computes the rate feedback (its washout ``WF`` of
    ``VFE``) and never subtracts it at the summing point, where IEEE 421.5 and
    Sienna subtract ``V_F``. So KF does nothing in ANDES, and Sienna with KF 0
    gives ANDES's modes to four digits while Sienna with the benchmark's KF
    does not."""
    kf, no_kf = _esac1a_case("kf"), _esac1a_case("no_kf")
    andes_kf, andes_no_kf = bench.modes(kf, "andes"), bench.modes(no_kf, "andes")
    sienna_kf, sienna_no_kf = bench.modes(kf, "sienna"), bench.modes(no_kf, "sienna")
    assert andes_kf and sienna_kf

    # KF moves nothing in ANDES: the feedback never reaches the regulator.
    assert _matches_four_digits(andes_kf, andes_no_kf) == []
    assert _matches_four_digits(andes_no_kf, andes_kf) == []
    # The difference the entry documents: with KF, at least one mode is off.
    assert _matches_four_digits(sienna_kf, andes_kf)
    # Without the feedback in Sienna, the two engines agree to four digits.
    for reference, comparison in ((sienna_no_kf, andes_kf), (andes_kf, sienna_no_kf)):
        failures = _matches_four_digits(reference, comparison)
        assert failures == [], (
            f"{len(failures)} mode(s) off by more than four digits: "
            + "; ".join(
                f"{mode} vs {other} (re {re_diff:.2e}, im {im_diff:.2e})"
                for mode, other, re_diff, im_diff in failures
            )
        )

    # The fidelity endpoint reports the exciters for Sienna.
    told = bench.told(kf, "sienna")
    assert {key: state for key, state in told.items() if key.endswith("/exciter")} == {
        f"gen:{bus}-1/exciter": "known-difference:esac1a-rate-feedback" for bus in (1, 2, 3, 4)
    }


def test_esac1a_regulator_limits(bench: _Bench) -> None:
    """ANDES's ESAC1A has VRMAX and VRMIN among its data and no limit on the
    regulator output V_R in its equations: the exciter's integrator takes
    ``LVG_y - VFE``, the gated ``LA_y`` (V_A), where IEEE 421.5 and Sienna
    clamp V_R to [VRMIN, VRMAX] first. So VRMAX under the operating point
    changes nothing in ANDES: the run is the one with VRMAX 10, and the
    exciter holds its equilibrium with V_A at 1.9 pu, above VRMAX 1, which a
    clamped V_R could not (the exciter voltage would fall at (VRMAX - VFE) /
    TE). Sienna's clamp is not exercised: inside the limits it is the
    identity, which is all the modes of ``test_esac1a_rate_feedback`` see."""
    variables = [f"{var} ESAC1A 1" for var in ("LA_y", "VFE", "INT_y", "vout")]

    def run(name: str) -> dict[str, list[float]]:
        answer = bench.ask(_esac1a_case(name), "andes", "tds", tf=0.5, dae_vars=variables)
        assert answer["converged"] is True
        return {
            str(v["name"]).split()[0]: [float(x) for x in v["values"]]
            for v in answer["traces"]["variables"]
        }

    limited, unlimited = run("vrmax1"), run("kf")
    assert set(limited) == set(unlimited)
    for name, series in limited.items():
        assert series == pytest.approx(unlimited[name], rel=1e-12, abs=1e-12), name
    vrmax = 1.0
    for va, vfe, ve in zip(limited["LA_y"], limited["VFE"], limited["INT_y"], strict=True):
        assert va > vrmax + 0.5
        assert va == pytest.approx(vfe, abs=1e-5)  # in equilibrium: V_R = VFE
        assert ve == pytest.approx(limited["INT_y"][0], abs=1e-6)


# ---------------------------------------------------------------------------
# gast-torque and hygov-torque
# ---------------------------------------------------------------------------

# The governors of PowerSimulationsDynamics's GAST and HYGOV benchmarks, in
# PSS/E's column order: GAST (R T1 T2 T3 AT KT VMAX VMIN DTURB) and HYGOV (R r
# TR TF TG VELM GMAX GMIN TW AT DTURB QNL).
_GOVERNOR_RECORDS = {
    "GAST": "{bus} 'GAST' 1 0.05 0.2 0.2 2.0 1.0 2.5 1.1 0.01 0.0 /\n",
    "HYGOV": "{bus} 'HYGOV' 1 0.05 0.075 12.0 0.5 20.5 0.1 1.0 0.0 15.0 1.5 0.0 0.08 /\n",
}


def _genrou_with(text: str, governor: str) -> str:
    """The GENROU records of a PSS/E .dyr, each machine given the benchmark's
    ``governor``."""
    machines = _genrou_tgov1_only(text)
    records = [r for r in machines.split("/\n") if "'GENROU'" in r]
    buses = [int(re.split(r"[\s,]+", r.strip())[0]) for r in records]
    governors = "".join(_GOVERNOR_RECORDS[governor].format(bus=bus) for bus in buses)
    return "".join(f"{r}/\n" for r in records) + governors


@pytest.mark.parametrize("governor", sorted(_GOVERNOR_RECORDS))
def test_governor_torque(bench: _Bench, governor: str) -> None:
    """The check of ``gast-torque`` and ``hygov-torque``: Sienna's GasTG and
    HydroTurbineGov hand the machine a torque of their power over omega, as
    its SteamTurbineGov1 does (``tgov1-torque``), where ANDES's GAST and HYGOV
    hand it the power. ANDES with each machine's D raised by its P_m0 gives
    Sienna's modes to four digits, and without the raise it does not."""
    case = _kundur_with(_genrou_with(_full_dyr(), governor), governor)
    sienna_modes, plain_modes = bench.modes(case, "sienna"), bench.modes(case, "andes")
    assert sienna_modes and len(sienna_modes) == len(plain_modes)
    assert _matches_four_digits(sienna_modes, plain_modes)

    raised_modes = bench.raised_modes(case)
    assert len(raised_modes) == len(sienna_modes)
    failures = _matches_four_digits(sienna_modes, raised_modes)
    if governor == "HYGOV":
        # What is left is the integral gain, 1 in ANDES and 1/(r Tr) in Sienna: it leaves the
        # 0.637 Hz mode 6e-5 apart in its real part (test_hygov_integral_gain).
        plain = {mode: (re_d, im_d) for mode, _, re_d, im_d in _matches_four_digits(sienna_modes, plain_modes)}
        for mode, _, re_diff, im_diff in failures:
            assert re_diff <= 1e-4 and im_diff <= 1e-5, (mode, re_diff, im_diff)
            assert mode in plain and re_diff < plain[mode][0], (mode, re_diff, plain.get(mode))
        failures = []
    assert failures == [], (
        f"{governor}: {len(failures)} mode(s) off by more than four digits: "
        + "; ".join(
            f"{mode} vs {other} (re {re_diff:.2e}, im {im_diff:.2e})"
            for mode, other, re_diff, im_diff in failures
        )
    )

    told = bench.told(case, "sienna")
    entry_id = f"{governor.lower()}-torque"
    assert {key: state for key, state in told.items() if key.endswith("/governor")} == {
        f"gen:{bus}-1/governor": f"known-difference:{entry_id}" for bus in (1, 2, 3, 4)
    }


# The HYGOV's permanent droop r and the reset time Tr of its PI, and the Tr at
# which ANDES's integral gain (1) equals PSS/E's and Sienna's (1 / (r * Tr)).
_HYGOV_R: Final = 0.075
_HYGOV_TR: Final = 12.0
_HYGOV_TR_UNIT_GAIN: Final = 1.0 / _HYGOV_R


def _genrou_hygov(text: str, tr: float) -> str:
    """The GENROU records of a PSS/E .dyr, each machine given the HYGOV
    benchmark's governor with reset time ``tr``."""
    record = _GOVERNOR_RECORDS["HYGOV"]
    field = f" {_HYGOV_R} {_HYGOV_TR} "
    assert record.count(field) == 1
    record = record.replace(field, f" {_HYGOV_R} {tr!r} ")
    machines = _genrou_tgov1_only(text)
    records = [r for r in machines.split("/\n") if "'GENROU'" in r]
    buses = [int(re.split(r"[\s,]+", r.strip())[0]) for r in records]
    return "".join(f"{r}/\n" for r in records) + "".join(record.format(bus=bus) for bus in buses)


def _eigenvalues(payload: dict[str, Any]) -> list[complex]:
    """Every eigenvalue of an eig answer, the real ones included."""
    return [complex(pair["real"], pair["imag"]) for pair in payload["eigenvalues"]]


def test_hygov_integral_gain(bench: _Bench) -> None:
    """ANDES's HYGOV integrates the filtered error with gain 1 (``gtpos`` has
    ``e_str='LG_y'`` and no time constant; its ``tr = r * Tr`` is computed and
    never used), so its PI is ``1/r + 1/s`` where PSS/E's and Sienna's is
    ``1/r + 1/(r Tr s)``; the two are one where ``r * Tr = 1``. Tr therefore
    moves no eigenvalue in ANDES and moves the slow governor poles in Sienna.

    It is what the torque leaves of the difference: with Tr = 1/r in both engines and the torque
    raise in ANDES the modes above 0.05 Hz agree to a few 1e-6, where with the benchmark's Tr the
    0.637 Hz mode is 6e-5 apart in its real part."""
    at_bench, at_unit = (
        _kundur_with(_genrou_hygov(_full_dyr(), tr), "HYGOV") for tr in (_HYGOV_TR, _HYGOV_TR_UNIT_GAIN)
    )

    # Tr moves nothing in ANDES, slow poles included: its integral gain does
    # not depend on it.
    andes_bench, andes_unit = (
        _eigenvalues(bench.eig(case, "andes")) for case in (at_bench, at_unit)
    )
    assert len(andes_bench) == len(andes_unit)
    for value in andes_bench:
        assert abs(_closest(value, andes_unit) - value) <= 1e-9 * max(abs(value), 1.0), value

    # Tr moves Sienna's slow governor poles (one by about a tenth: -0.0331 to
    # -0.0299 per second).
    sienna_unit_eig = bench.eig(at_unit, "sienna")
    sienna_bench = _eigenvalues(bench.eig(at_bench, "sienna"))
    sienna_unit = _eigenvalues(sienna_unit_eig)
    moved = max(
        abs(_closest(value, sienna_unit) - value) / max(abs(value), 1e-9) for value in sienna_bench
    )
    assert moved > 1e-2, moved

    # With the gains equal and the torque raise nothing is left of the difference.
    raised = bench.raised_modes(at_unit)
    apart = {}
    for name, found in (("bench", bench.modes(at_bench, "sienna")), ("unit", _modes(sienna_unit_eig))):
        assert len(found) == len(raised)
        pairs = [(mode, _closest(mode, raised)) for mode in found]
        apart[name] = max(abs(mode - other) / abs(mode) for mode, other in pairs)
    assert apart["unit"] < 1e-5, apart
    assert _matches_four_digits(_modes(sienna_unit_eig), raised) == []


# ---------------------------------------------------------------------------
# exst1-output-limiter
# ---------------------------------------------------------------------------

# The EXST1 of PowerSimulationsDynamics's EXST1 benchmark, in PSS/E's column
# order (TR VIMAX VIMIN TC TB KA TA VRMAX VRMIN KC KF TF), with VRMAX and VRMIN
# left to the caller (the benchmark's are 6 and 0). KF is 0, so the rate
# feedback's washout output is 0 throughout.
_EXST1_RECORD = (
    "{bus} 'EXST1' 1 0.01 5.0 -5.0 10.0 20.0 200.0 0.1 {vrmax} {vrmin} 0.0 0.0 0.1 /\n"
)

# The cases of the EXST1 check: (VRMAX, VRMIN).
# ``vrmax1`` puts the upper limit under the field voltage of the operating
# point (about 1.9 pu), which a limiter on the regulator's output could not
# hold; only ANDES runs it.
_EXST1_CASES: Final = {"vrmin0": (6.0, 0.0), "vrmin_low": (6.0, -1.0), "vrmax1": (1.0, -1.0)}

# The ANDES variables of the first machine's EXST1 that show its limiter: the
# regulator's output, the washout output the limiter is keyed on, the two
# limits and the field voltage.
_EXST1_VARS: Final = ("LR_y", "WF_y", "vfmin", "vfmax", "vout")


def _genrou_exst1(text: str, vrmax: float, vrmin: float) -> str:
    machines = _genrou_tgov1_only(text)
    records = [r for r in machines.split("/\n") if "'GENROU'" in r]
    buses = [int(re.split(r"[\s,]+", r.strip())[0]) for r in records]
    exciters = "".join(
        _EXST1_RECORD.format(bus=bus, vrmax=vrmax, vrmin=vrmin) for bus in buses
    )
    return "".join(f"{r}/\n" for r in records) + exciters


def test_exst1_output_limiter(bench: _Bench) -> None:
    """ANDES's EXST1 decides whether the field voltage is at a limit from its
    rate feedback's washout output (``HLR`` limits ``WF_y``), not from the
    regulator's output ``LR_y``, and its limits leave out the terminal
    voltage (``VRMAX - KC * XadIfd`` and ``VRMIN - KC * XadIfd`` where PSS/E
    and Sienna have ``VT * VRMAX - KC * IFD`` and ``VT * VRMIN - KC * IFD``).
    With KF 0 the washout output is 0, and ANDES's own variables show both
    sides of that: with VRMIN 0 and KC 0 the washout output sits on the lower
    limit, so the field voltage is held at 0 while the regulator's output is
    1.9 pu, inside both limits (the run starts from a failed initialisation,
    which Sienna's does not); with VRMAX 1 the regulator's output, 1.9 pu, is
    above the upper limit, and the field voltage follows it there. With VRMIN
    -1 and VRMAX 6 neither limit is reached at the operating point, and the
    modes agree to four digits: the difference is in the limiter alone."""
    cases = {
        name: _kundur_with(_genrou_exst1(_full_dyr(), *limits), "EXST1")
        for name, limits in _EXST1_CASES.items()
    }

    def andes_limiter(name: str) -> tuple[bool, dict[str, list[float]]]:
        """The run's convergence and the first machine's EXST1 variables."""
        answer = bench.ask(
            cases[name], "andes", "tds", tf=0.1, dae_vars=[f"{var} EXST1 1" for var in _EXST1_VARS]
        )
        series = {
            str(v["name"]).split()[0]: [float(x) for x in v["values"]]
            for v in answer["traces"]["variables"]
        }
        assert set(series) == set(_EXST1_VARS)
        return bool(answer["converged"]), series

    def steps(series: dict[str, list[float]]) -> list[tuple[float, ...]]:
        return list(zip(*(series[v] for v in _EXST1_VARS), strict=True))

    inside = cases["vrmin_low"]
    andes_low, sienna_low = bench.modes(inside, "andes"), bench.modes(inside, "sienna")
    assert andes_low and len(andes_low) == len(sienna_low)
    assert _matches_four_digits(sienna_low, andes_low) == []
    assert _matches_four_digits(andes_low, sienna_low) == []

    held_at = bench.ask(cases["vrmin0"], "sienna", "tds", tf=0.1, load_model="impedance")
    assert held_at["converged"] is True
    assert bench.ask(inside, "andes", "tds", tf=0.1)["converged"] is True

    # VRMIN 0: the limiter's input (the washout output, 0) sits on its lower
    # limit, so the field voltage is that limit, 0, at every step, while the
    # regulator's output stays inside both limits.
    converged, held = andes_limiter("vrmin0")
    assert converged is False
    for step, (_lr, wf, low, high, vout) in enumerate(steps(held)):
        assert wf == 0.0 and low == 0.0 and high == 6.0, step
        assert abs(vout) < 1e-9, (step, vout)
    assert 1.0 < held["LR_y"][0] < 6.0

    # VRMAX 1: the regulator's output is above the upper limit, the limiter's
    # input (0) is inside both limits, and the field voltage is the
    # regulator's output.
    converged, above = andes_limiter("vrmax1")
    assert converged is True
    for step, (lr, wf, low, high, vout) in enumerate(steps(above)):
        assert wf == 0.0 and low == -1.0 and high == 1.0, step
        assert vout == pytest.approx(lr, abs=1e-12) and vout > high + 0.5, (step, vout)


# ---------------------------------------------------------------------------
# exac1-transducer
# ---------------------------------------------------------------------------

# The EXAC1 of PowerSimulationsDynamics's EXAC1 benchmark, in the column order
# both engines read (TR TB TC KA TA VRMAX VRMIN TE KF TF KC KD KE E1 SE(E1) E2
# SE(E2)), with the transducer time constant TR left to the caller.
_EXAC1_RECORD = (
    "{bus} 'EXAC1' 1 {tr} 1.0 1.0 200.0 0.2 10.0 -10.0 0.1 0.001 0.1 "
    "1.0 1.0 1.0 1.0 0.0 1.2 0.0 /\n"
)


def _genrou_exac1(text: str, tr: float) -> str:
    machines = _genrou_tgov1_only(text)
    records = [r for r in machines.split("/\n") if "'GENROU'" in r]
    buses = [int(re.split(r"[\s,]+", r.strip())[0]) for r in records]
    exciters = "".join(_EXAC1_RECORD.format(bus=bus, tr=tr) for bus in buses)
    return "".join(f"{r}/\n" for r in records) + exciters


def test_exac1_transducer(bench: _Bench) -> None:
    """ANDES's EXAC1 computes the transducer lag (``LG``, time constant TR)
    and never uses it: the summing point takes the terminal voltage ``v``
    itself, where Sienna, like IEEE 421.5, takes the lagged one. So TR does
    nothing in ANDES, and Sienna with TR 0 gives ANDES's modes to four digits
    while Sienna with the benchmark's TR does not."""
    tr, no_tr = (_kundur_with(_genrou_exac1(_full_dyr(), lag), "EXAC1") for lag in (0.01, 0.0))
    andes_tr, andes_no_tr = bench.modes(tr, "andes"), bench.modes(no_tr, "andes")
    sienna_tr, sienna_no_tr = bench.modes(tr, "sienna"), bench.modes(no_tr, "sienna")
    assert andes_tr and sienna_tr

    assert _matches_four_digits(andes_tr, andes_no_tr) == []
    assert _matches_four_digits(andes_no_tr, andes_tr) == []
    assert _matches_four_digits(sienna_tr, andes_tr)
    for reference, comparison in ((sienna_no_tr, andes_tr), (andes_tr, sienna_no_tr)):
        failures = _matches_four_digits(reference, comparison)
        assert failures == [], (
            f"{len(failures)} mode(s) off by more than four digits: "
            + "; ".join(
                f"{mode} vs {other} (re {re_diff:.2e}, im {im_diff:.2e})"
                for mode, other, re_diff, im_diff in failures
            )
        )


#: Where the stabiliser goes in (VOS), its gain (KS) and its filter (A1 to A4).
_ESST1A_CASES: Final = {
    "before": (1, 20.0, "0.01 0.0001 0.01 0.0001"),
    "after": (2, 20.0, "0.01 0.0001 0.01 0.0001"),
    "none": (2, 0.0, "0.01 0.0001 0.01 0.0001"),
    "lags": (1, 20.0, "0.01 0 0.01 0"),
    "one_lag": (1, 20.0, "0.01 0 0 0"),
}


def _esst1a_case(name: str) -> tuple[str, str]:
    """Kundur's Example 12.6 with an ESST1A of gain 200 and an IEEEST on each machine."""
    from tests.published._bench import CASES

    vos, ks, filters = _ESST1A_CASES[name]
    controls = "".join(
        f"{bus} 'ESST1A' 1 1 {vos} 0.01 99 -99 1 1 1 1 200 0 99 -99 99 -99 0 0 1 0 0 /\n"
        f"{bus} 'IEEEST' 1 1 0 {filters} 0 0 0.05 0.02 3 5.4 10 10 {ks} 0.2 -0.2 0 0 /\n"
        for bus in (1, 2, 3, 4)
    )
    return "kundur12_6.raw", (CASES / "kundur12_6.dyr").read_text() + controls


def _slow_modes(bench: _Bench, name: str, engine: str) -> list[complex]:
    """The modes with an imaginary part under 60 rad/s."""
    found = bench.modes(_esst1a_case(name), engine)
    return [mode for mode in found if mode.imag > 0 and abs(mode) < 60.0]


def _between_areas(modes: list[complex]) -> complex:
    return min((mode for mode in modes if mode.imag > 2.5), key=lambda mode: mode.imag)


def test_ieeest_second_filter(bench: _Bench) -> None:
    """ANDES leaves the second filter of an IEEEST out when A4 is 0, its lag A3 with it: the case
    has the modes of one with A3 at 0, where Sienna has the lag. With A4 the two agree
    (``test_esst1a_stabiliser_input``)."""
    andes, sienna = (_slow_modes(bench, "lags", engine) for engine in ("andes", "sienna"))
    assert _matches_four_digits(andes, _slow_modes(bench, "one_lag", "andes")) == []
    assert _between_areas(andes) == pytest.approx(-0.6992 + 3.8598j, abs=1e-3)
    assert _between_areas(sienna) == pytest.approx(-0.7043 + 3.8899j, abs=1e-3)
    assert bench.told(_esst1a_case("lags"), "andes") == {
        f"gen:{bus}-1/pss": "known-difference:ieeest-second-filter" for bus in (1, 2, 3, 4)
    }
    assert bench.told(_esst1a_case("one_lag"), "andes") == {}


def test_esst1a_stabiliser_input(bench: _Bench) -> None:
    """ANDES adds the stabiliser's signal at the input of the regulator whatever VOS says, where
    VOS 2 puts it after the gain. So the modes of ANDES are the same with either, those of Sienna
    are ANDES's to four digits with VOS 1, and with VOS 2 the stabiliser does next to nothing in
    Sienna: its mode between the areas is that of a machine without one."""
    modes = {
        f"{engine}_{name}": _slow_modes(bench, name, engine)
        for name in ("before", "after", "none")
        for engine in ("andes", "sienna")
    }
    assert _matches_four_digits(modes["andes_before"], modes["andes_after"]) == []
    assert _matches_four_digits(modes["andes_before"], modes["sienna_before"]) == []
    assert _matches_four_digits(modes["andes_none"], modes["sienna_none"]) == []
    assert _between_areas(modes["andes_before"]).real < -0.5
    assert abs(_between_areas(modes["sienna_after"]) - _between_areas(modes["sienna_none"])) < 0.05
    # A session of ANDES says which exciters it is about, and only where the record asks for it.
    assert bench.told(_esst1a_case("after"), "andes") == {
        f"gen:{bus}-1/exciter": "known-difference:esst1a-stabiliser-input" for bus in (1, 2, 3, 4)
    }
    assert bench.told(_esst1a_case("before"), "andes") == {}
