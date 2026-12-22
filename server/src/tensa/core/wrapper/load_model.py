"""What the loads are in a time-domain run or an eigenvalue analysis on ANDES."""

from __future__ import annotations

from tensa.core.errors import TdsRequestError
from tensa.core.wrapper.base import WrapperBase

#: The parts of ``PQ.config`` that weigh a load's power as constant power, current and
#: impedance once a run starts (contract 16 in ``ANDES_VERSIONS.md``).
_WEIGHTS = {
    "impedance": {"p2p": 0.0, "p2i": 0.0, "p2z": 1.0, "q2q": 0.0, "q2i": 0.0, "q2z": 1.0},
    "power": {"p2p": 1.0, "p2i": 0.0, "p2z": 0.0, "q2q": 1.0, "q2i": 0.0, "q2z": 0.0},
}


class LoadModelMixin(WrapperBase):
    """The load model of the runs of a session."""

    def set_load_model(self, load_model: str | None) -> None:
        """Make the loads constant impedance or constant power from the start of a run.

        ``None`` leaves them as they are, which is constant impedance unless the System was
        told otherwise. The choice stays with the System, so a run that carries on from
        another keeps its loads; one that asks to change them on the way is refused, since
        the loads would jump at the voltages the run has reached.
        """
        if load_model is None:
            return
        if load_model not in _WEIGHTS:
            raise TdsRequestError(
                f"load_model {load_model!r} is not available with ANDES, which has "
                + " and ".join(repr(name) for name in _WEIGHTS)
                + ": its loads are PQ loads, with no parts of their own"
            )
        ss = self._require_loaded()
        config = ss.PQ.config
        wanted = _WEIGHTS[load_model]
        if all(float(getattr(config, name)) == value for name, value in wanted.items()):
            return
        if float(ss.dae.t) > 0.0:
            raise TdsRequestError(
                "the loads of a run cannot change their model on the way; reload the case "
                f"to start one with load_model {load_model!r}"
            )
        for name, value in wanted.items():
            setattr(config, name, value)
        if bool(getattr(ss.TDS, "initialized", False)):
            # An initialised System works on copies of the weights and holds the Jacobian it
            # made with them, which an eigenvalue analysis reads. At the start of a run the
            # loads draw the same power by either model, so the state stands.
            ss.PQ.refresh_inputs()
            ss.PQ.refresh_inputs_arg()
            models = ss.exist.pflow_tds
            ss.TDS.fg_update(models)
            ss.j_update(models=models)


__all__ = ["LoadModelMixin"]
