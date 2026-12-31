"""Every kind of dynamic model the catalogue says VeraGrid runs is run, and held to ANDES where that
has the same kind.

The catalogue's list is made from the trial of ``scripts/try_veragrid_kinds.py``, which is the
one of the first test here: a kind that no longer runs fails it, and leaves the list with a
reason in ``scripts/veragrid_not_run.json``. About twenty seconds a kind.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from tensa.engines.case_doc import CaseDocument
from tensa.engines.language import kinds
from tests._dynamic_kinds import FAULT, network, opened, simulate, try_kind

pytest.importorskip("VeraGridEngine")
pytestmark = pytest.mark.acceptance

_RUN = sorted(name for name, kind in kinds().items() if "veragrid" in kind["engines"])

#: Constants that take away what ANDES's model of the kind has otherwise, and what that is.
_ALIKE: dict[str, tuple[dict[str, float], str]] = {
    "EXAC1": ({"TR": 1e-4}, "ANDES takes the voltage itself and not the measured one"),
    "EXAC2": ({"TR": 1e-4}, "ANDES takes the voltage itself and not the measured one"),
    "ESDC2A": ({"TR": 1e-4}, "ANDES takes the voltage itself and not the measured one"),
    "ESAC1A": ({"KF": 0.0, "KA": 50.0}, "ANDES does not subtract the rate feedback"),
    "ESAC5A": ({"KF": 0.0}, "ANDES feeds back the regulator's output, VeraGrid the exciter's demand"),
    "REECB1": (
        {"QFLAG": 0.0, "Trv": 1e-3},
        "ANDES finds no steady state with the voltage loop on, and takes the voltage itself",
    ),
    "IEEEVC": ({"rc": 0.0, "xc": 0.0}, "ANDES starts the regulator from the voltage of the bus alone"),
}
#: The same for a kind that needs another one on its unit.
_PLANT = ({"VFLAG": 0.0, "QFLAG": 0.0}, "ANDES finds no steady state with the voltage loop on")
_NOT_COMPARED = {
    "ESDC1A": "ANDES does not set the model up",
    **dict.fromkeys(
        ("WTDTA1", "WTARA1", "WTPTA1", "WTTQA1"),
        "ANDES has no REPCTA1, and the turbine starts out of balance without it",
    ),
}
_SHARED = [k for k in _RUN if "andes" in kinds()[k]["engines"] and k not in _NOT_COMPARED]


@pytest.mark.parametrize("kind", _RUN)
def test_a_kind_veragrid_is_listed_for_runs(kind: str) -> None:
    assert try_kind(kind) is None


def _comparable(kind: str) -> CaseDocument:
    document = network(kind)
    plant = any(device.kind == "REECA1" for device in document.devices)
    changed, _why = _PLANT if plant else _ALIKE.get(kind, ({}, ""))
    for device in document.devices:
        if device.kind == ("REECA1" if plant else kind):
            assert changed.keys() <= device.params.keys()
            device.params.update(changed)
    return document


@pytest.mark.parametrize("kind", _SHARED)
def test_a_kind_andes_has_too_gives_the_same_run(kind: str, tmp_path: Path) -> None:
    pytest.importorskip("andes")
    from tensa.core.disturbance import FaultSpec
    from tensa.core.wrapper import Wrapper

    document = _comparable(kind)
    # A fault far enough away that no limit is reached: ANDES leaves some of them otherwise.
    far, step = 5.0, 1.0 / 240.0
    reference = Wrapper(workspace=tmp_path)
    reference.load_document(document)
    reference.add_disturbance(
        FaultSpec(bus_idx=3, tf=FAULT["t_on"], tc=FAULT["t_clear"], xf=far, rf=0.0)
    )
    reference.run_pflow()
    reference.run_tds(tf=3.0, h=step)
    system = reference._ss
    assert system is not None
    record = system.dae.ts
    times, series = simulate(opened(document), {**FAULT, "x_pu": far}, until=3.0, step=step)

    # The two have the row at the moment of a switching on either side of it.
    apart = (times < 0.19) | (times > 0.35)
    gaps, swings = [], []
    for place, bus in enumerate(system.Bus.idx.v):
        mine = series[f"voltage|bus:{bus}"][apart]
        gaps.append(np.max(np.abs(np.interp(times[apart], record.t, record.y[:, system.Bus.v.a[place]]) - mine)))
        swings.append(np.ptp(series[f"voltage|bus:{bus}"]))
    # The voltages swing by a hundredth per unit and the two are a hundred-thousandth apart.
    assert min(swings) > 5e-3
    assert max(gaps) < 5e-5
