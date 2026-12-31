"""A run that follows ``Wrapper.init_tds`` with an integrator of its own choosing.

``init_tds`` initialises with the case's own integrator (the trapezoidal method). A run that
follows starts from the case and not from there, so whatever integrator it names it records what
the same run from scratch does, on ANDES's bundled IEEE 14 case with a fault. They also hold that
a failed initialisation is reported by the run too, and that an ``init_tds`` after a run is of the
case.

Markers: ``integration``.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tensa.core import worker
from tensa.core.disturbance import FaultSpec
from tensa.core.stream import decode_batch
from tensa.core.wrapper import Wrapper

pytestmark = pytest.mark.integration

TF = 0.6
FAULT_AT = 0.2
H = 1 / 120
AUTO = {"rtol": 1e-3, "atol": 1e-6, "max_step": 0.05}
RECORDED = ["omega GENROU 1", "v Bus 4", "delta GENROU 2"]
ANDES_CLASS = {"backeuler": "BackEuler", "trap_adapt": "TrapezoidAdaptive", "qndf": "QNDF"}


def _cases() -> Path:
    pytest.importorskip("andes")
    import andes

    return Path(andes.__file__).parent / "cases"


def _ieee14() -> Wrapper:
    cases = _cases() / "ieee14"
    w = Wrapper()
    w.load_case(cases / "ieee14.raw", addfiles=[cases / "ieee14.dyr"])
    w.add_disturbance(FaultSpec(bus_idx=4, tf=FAULT_AT, tc=FAULT_AT + 0.1))
    return w


def _kundur(*, vmin: float | None = None) -> Wrapper:
    w = Wrapper()
    w.load_case(_cases() / "kundur" / "kundur_full.xlsx")
    if vmin is not None:
        w.edit_element("TGOV1", "1", {"VMIN": vmin})
    return w


def _request(integrator: str) -> dict[str, Any]:
    if integrator in ("trap_adapt", "qndf"):
        return {"integrator": integrator, "tds_config_overrides": AUTO}
    return {"integrator": integrator, "h": H}


def _batch(w: Wrapper, integrator: str) -> tuple[dict[str, Any], np.ndarray, np.ndarray]:
    args = {"tf": TF, "dae_vars": RECORDED, **_request(integrator)}
    result = worker._handle_run_tds(w, args, threading.Event())  # noqa: SLF001
    traces = result["traces"]
    values = np.column_stack([np.array(v["values"], dtype=float) for v in traces["variables"]])
    return result, np.array(traces["t"], dtype=float), values


@pytest.mark.parametrize("integrator", ["backeuler", "trap_adapt", "qndf"])
def test_a_run_after_init_steps_with_the_integrator_it_names(integrator: str) -> None:
    fresh_result, fresh_t, fresh_values = _batch(_ieee14(), integrator)

    w = _ieee14()
    w.init_tds()
    ss = w._require_loaded()  # noqa: SLF001
    # ``init_tds`` initialised with the case's own integrator.
    assert type(ss.TDS.method).__name__ == "Trapezoid"
    result, t, values = _batch(w, integrator)

    ss = w._require_loaded()  # noqa: SLF001
    assert type(ss.TDS.method).__name__ == ANDES_CLASS[integrator]
    assert (ss.TDS.qndf_cache is not None) is (integrator == "qndf")
    assert fresh_result["converged"] is True
    assert result["converged"] is True
    assert result["integrator"] == integrator
    assert result["final_t"] == fresh_result["final_t"] == TF
    assert fresh_t[0] == 0.0
    assert t.tolist() == fresh_t.tolist()
    np.testing.assert_allclose(values, fresh_values, rtol=0, atol=1e-9)
    # The fault is in the run.
    assert np.ptp(values[:, 0]) > 1e-3


@pytest.mark.parametrize("integrator", ["backeuler", "qndf"])
def test_a_failed_initialisation_is_reported_by_the_run_too(integrator: str) -> None:
    fresh = _kundur(vmin=0.99).run_tds(tf=0.5, **_request(integrator))
    w = _kundur(vmin=0.99)
    assert w.init_tds().test_ok is False
    after = w.run_tds(tf=0.5, **_request(integrator))

    assert type(w._require_loaded().TDS.method).__name__ == ANDES_CLASS[integrator]  # noqa: SLF001
    assert fresh.converged is False
    assert after.converged is False
    assert after.final_t == pytest.approx(fresh.final_t)


@pytest.mark.parametrize("integrator", ["backeuler", "trap_adapt", "qndf"])
def test_init_after_a_run_starts_from_the_case_again(integrator: str) -> None:
    fresh = _kundur()
    first = fresh.init_tds()
    w = _kundur()
    w.run_tds(tf=0.1, **_request(integrator))
    assert w.init_tds() == first
    ss, start = w._require_loaded(), fresh._require_loaded()  # noqa: SLF001
    assert type(ss.TDS.method).__name__ == "Trapezoid"
    assert float(ss.dae.t) == float(start.dae.t)
    np.testing.assert_allclose(ss.dae.x, start.dae.x, rtol=0, atol=1e-9)
    np.testing.assert_allclose(ss.dae.y, start.dae.y, rtol=0, atol=1e-9)


class _RecordingPipe:
    """Stands in for the worker's data Pipe; keeps every message sent."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def send(self, message: dict[str, Any]) -> None:
        self.sent.append(message)

    def rows(self) -> tuple[np.ndarray, np.ndarray]:
        decoded = [decode_batch(m["payload"]) for m in self.sent if m["type"] == "stream_frame"]
        return (
            np.concatenate([t for t, _ in decoded]),
            np.concatenate([values for _, values in decoded]),
        )


def _streamed(w: Wrapper, integrator: str) -> tuple[dict[str, Any], np.ndarray, np.ndarray]:
    pipe = _RecordingPipe()
    request = {
        "tf": TF, "stream": True, "decimation": "none", "vars": [], "dae_vars": RECORDED,
        **_request(integrator),
    }
    result = worker._handle_run_tds(w, request, threading.Event(), pipe, seq=1)  # type: ignore[arg-type]  # noqa: SLF001
    t, values = pipe.rows()
    return result, t, values


@pytest.mark.parametrize("integrator", ["trapezoidal", "backeuler"])
def test_a_streamed_run_after_init_records_the_rows_andes_stored(integrator: str) -> None:
    _, fresh_t, fresh_values = _streamed(_ieee14(), integrator)
    w = _ieee14()
    w.init_tds()
    result, t, values = _streamed(w, integrator)

    ss = w._require_loaded()  # noqa: SLF001
    assert result["converged"] is True
    assert t.tolist() == np.asarray(ss.dae.ts.t, dtype=float).tolist()
    assert t[-1] == TF == result["final_t"]
    assert fresh_t[0] == 0.0
    assert t.tolist() == fresh_t.tolist()
    np.testing.assert_allclose(values, fresh_values, rtol=0, atol=1e-9)
