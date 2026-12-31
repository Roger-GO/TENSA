"""What the loads are in a time-domain run or an eigenvalue analysis on ANDES."""

from __future__ import annotations

from typing import Any

from tensa.core.errors import TdsRequestError, short_repr
from tensa.core.wrapper.base import WrapperBase
from tensa.engines.andes.loads import give_one_law, give_shares_back
from tensa.engines.load_shares import load_notes

#: The parts of ``PQ.config`` that weigh a load's power as constant power, current and
#: impedance once a run starts (contract 16 in ``ANDES_VERSIONS.md``).
_WEIGHTS = {
    "impedance": {"p2p": 0.0, "p2i": 0.0, "p2z": 1.0, "q2q": 0.0, "q2i": 0.0, "q2z": 1.0},
    "power": {"p2p": 1.0, "p2i": 0.0, "p2z": 0.0, "q2q": 1.0, "q2i": 0.0, "q2z": 0.0},
}

#: Where a System keeps what was asked for its loads.
_ASKED = "_tensa_load_model"

#: What the loads can be asked to be. ``None`` is nothing asked, which is ``as-case``.
LOAD_MODELS = ("impedance", "power", "as-case")

#: What a change of a load's power acts on where the load is a constant impedance, and how much
#: of it one of power is at the voltage ``v0`` the run starts from.
_AS_IMPEDANCE = {"Ppf": "Req", "Qpf": "Xeq"}


def aim_load_steps(ss: Any) -> None:
    """Make the case's changes of a load's power act on a load that is a constant impedance.

    A step of a load is an ``Alter`` of ``Ppf`` and ``Qpf``, the powers a run starts from. The
    equations of a constant impedance load do not read them (contract 16 in
    ``ANDES_VERSIONS.md``), so the step goes to the conductance and the susceptance that draw
    that power at the voltage of the power flow. A load with a ``ZIP`` is left alone, since
    :func:`~tensa.engines.andes.loads.let_events_reach_zip` reads its powers. For a System whose power flow is solved and
    whose run has not started; a second call changes nothing.
    """
    config = ss.PQ.config
    if float(config.p2z) != 1.0 or float(config.q2z) != 1.0:
        return
    alter, split = ss.Alter, set(ss.ZIP.pq.v)
    for at in range(alter.n):
        aimed = _AS_IMPEDANCE.get(alter.src.v[at])
        if aimed is None or alter.model.v[at] not in ("PQ", "StaticLoad") or alter.attr.v[at] != "v":
            continue
        if alter.dev.v[at] in split:
            continue
        v0 = float(ss.Bus.get(src="v", idx=ss.PQ.get(src="bus", idx=alter.dev.v[at], attr="v"), attr="v"))
        alter.src.v[at] = aimed
        if alter.method.v[at] in ("=", "+", "-"):
            alter.amount.v[at] /= v0**2
        for bound in (alter.lb, alter.ub):
            bound.v[at] /= v0**2


def hold_load_model(ss: Any) -> None:
    """Make the loads of ``ss`` what was asked for them, or what the case says.

    A load the case gives shares of constant impedance, current and power has a ``ZIP``, which
    follows them; any other is a ``PQ``, whose weights are here a constant impedance. Where
    ``impedance`` or ``power`` was asked both kinds follow that. For a System that is set up,
    whose power flow is solved and whose run has not started: the shares are of the power at
    the voltage found, which the power flow writes.
    """
    asked = getattr(ss, _ASKED, None)
    if asked in _WEIGHTS:
        give_one_law(ss, "z" if asked == "impedance" else "p")
    else:
        give_shares_back(ss)
    for name, value in _WEIGHTS["power" if asked == "power" else "impedance"].items():
        setattr(ss.PQ.config, name, value)
    if bool(getattr(ss.TDS, "initialized", False)):
        # An initialised System works on copies of the weights, on services made of the shares,
        # and holds the Jacobian it made with them, which an eigenvalue analysis reads. At the
        # start of a run the loads draw the same power by any model, so the state stands.
        ss.PQ.refresh_inputs()
        ss.PQ.refresh_inputs_arg()
        if ss.ZIP.n:
            ss.ZIP.s_update()
        models = ss.exist.pflow_tds
        ss.TDS.fg_update(models)
        ss.j_update(models=models)


class LoadModelMixin(WrapperBase):
    """The load model of the runs of a session."""

    def set_load_model(self, load_model: str | None) -> None:
        """Say what the loads are from the start of a run.

        ``None`` and ``as-case`` are what the case says: a load follows the shares it is given,
        and one that is given none is a constant impedance. ``impedance`` and ``power`` make
        that of every load. What an earlier analysis asked for does not stay. A run that
        carries on from another keeps its loads with ``None``; one that asks to change them on
        the way is refused, since the loads would jump at the voltages the run has reached.
        """
        if load_model is not None and load_model not in LOAD_MODELS:
            raise TdsRequestError(
                f"unknown load_model {short_repr(load_model)}; expected "
                + ", ".join(repr(name) for name in LOAD_MODELS)
            )
        if self._setup_failed:
            # Such a System is of no use, and the one a run builds in its place would not know.
            self._rebuild()
        ss = self._require_loaded()
        if float(ss.dae.t) > 0.0:
            # Without shares, what the case says is a constant impedance as well.
            plain = "as-case" if ss.ZIP.n else "impedance"
            now, wanted = (
                plain if name in (None, "as-case") else name
                for name in (getattr(ss, _ASKED, None), load_model)
            )
            if load_model is None or wanted == now:
                return
            raise TdsRequestError(
                "the loads of a run cannot change their model on the way. Call reload with "
                f"keep_edits=true and start the run again from 0 s with load_model {load_model!r}"
            )
        setattr(ss, _ASKED, load_model)
        if ss.is_setup:
            hold_load_model(ss)

    def _load_notes(self) -> list[str]:
        """What the loads are in the run or analysis of the System, by the keys of the case."""
        document = self.held.document
        loads = {load.key for load in document.loads}
        own = {
            str(ref)
            for device in document.devices
            if device.in_service
            for ref in device.refs.values()
            if ref in loads
        }
        return load_notes(document, getattr(self._require_loaded(), _ASKED, None), own)


__all__ = ["LOAD_MODELS", "LoadModelMixin", "aim_load_steps", "hold_load_model"]
