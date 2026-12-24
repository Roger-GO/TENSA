"""Disturbances committed to the System, and the Alter sources of a model."""

from __future__ import annotations

import logging
import re
from typing import Any

from tensa.core.disturbance import AlterSpec, DisturbanceSpec, FaultSpec, ToggleSpec
from tensa.core.errors import (
    DisturbanceCommitError,
    DisturbanceValidationError,
    ElementValidationError,
    NoCaseLoadedError,
)
from tensa.core.wrapper.base import WrapperBase, _sanitize_message, held_text
from tensa.core.wrapper.params import _ALTERABLE_SERVICES

# The value the equations read where a governor's declared ``pref0`` is read by none.
_POWER_REFERENCE_READ = {"IEEEG1": "tm012", "HYGOV": "q0", "HYGOVDB": "q0"}


def _is_read(model: Any, name: str) -> bool:
    """Whether an equation of ``model`` that is evaluated during a run holds ``name``."""
    held = [getattr(item, "e_str", None) for item in model.cache.all_vars.values()]
    held += [getattr(item, "v_str", None) for item in model.services_var.values()]
    return any(text and re.search(rf"\b{re.escape(name)}\b", str(text)) for text in held)


class DisturbanceMixin(WrapperBase):
    """The disturbances committed to the System before ``setup()``, and the log
    of them that lets a reload add them again."""

    @staticmethod
    def _coerce_existing_idx(ss: Any, model_name: str, raw: int | str) -> int | str:
        """Resolve ``raw`` against a model's actual idx values, tolerating
        str/int representation differences.

        JSON clients (agents, curl) naturally send idx as strings while xlsx
        cases commonly carry integer idx — ANDES accepts the mismatched
        reference at ``add()`` time and only explodes later inside
        ``setup()`` ("device not exist with idx=7"). Returns the native idx
        when a stringwise match exists, else ``raw`` unchanged so ANDES
        produces its own error for genuinely unknown devices.
        """
        model = getattr(ss, model_name, None)
        idx_values = getattr(getattr(model, "idx", None), "v", None)
        if not idx_values:
            return raw
        try:
            if raw in idx_values:
                return raw
        except (TypeError, ValueError):  # pragma: no cover - exotic idx types
            pass
        raw_str = str(raw)
        for candidate in idx_values:
            if str(candidate) == raw_str:
                return candidate  # type: ignore[no-any-return]
        return raw

    @classmethod
    def _acting_on(cls, ss: Any, model_name: str, raw: int | str) -> int | str:
        """The idx of the device a disturbance acts on, or the refusal of one that is not
        there. ANDES would take it and fail in ``setup()``, which costs a reload."""
        held = getattr(getattr(getattr(ss, model_name, None), "idx", None), "v", None)
        if held is None:
            raise DisturbanceValidationError(f"there is no model {model_name!r} to disturb")
        idx = cls._coerce_existing_idx(ss, model_name, raw)
        if idx not in list(held):
            raise DisturbanceValidationError(
                f"no {model_name} with idx {raw!r} to disturb. {held_text(list(held))}"
            )
        return idx

    def add_disturbance(self, spec: DisturbanceSpec) -> int | str:
        """Add a disturbance to the pre-setup System. Returns the assigned
        ANDES idx of the created device.

        On success the spec is appended to ``self._disturbance_log`` so that
        ``replay_disturbances()`` can replay them after a future
        ``reload_case()`` (the only escape from the post-setup ``add()``
        rejection ANDES enforces). Failures (``ANDES rejected …``) leave the
        log untouched — atomic from the caller's perspective.

        Raises ``DisturbanceCommitError`` if setup has been committed; the
        caller must call ``reload_case()`` to add more.
        """
        if self._ss is None:
            raise NoCaseLoadedError("no case has been loaded")
        if self._ss.is_setup:
            raise DisturbanceCommitError()

        if isinstance(spec, FaultSpec):
            kwargs = {
                "bus": self._acting_on(self._ss, "Bus", spec.bus_idx),
                "tf": spec.tf,
                "tc": spec.tc,
                "xf": spec.xf,
                "rf": spec.rf,
            }
            model_name = "Fault"
        elif isinstance(spec, ToggleSpec):
            kwargs = {
                "model": spec.model,
                "dev": self._acting_on(self._ss, spec.model, spec.dev_idx),
                "t": spec.t,
            }
            model_name = "Toggle"
        elif isinstance(spec, AlterSpec):
            # ANDES Alter has NO ``value`` param — the change is driven by
            # ``method`` (mandatory: one of + - * / =) applied with ``amount``
            # to the current value of ``src``. The old code passed ``value`` and
            # every Alter failed at add() with "Mandatory parameter method
            # missing", so load-increase / parameter-alter were 100% broken.
            if not hasattr(getattr(self._ss, spec.model, None), spec.src):
                raise DisturbanceValidationError(
                    f"{spec.model} has no parameter {spec.src!r} to change. It has "
                    f"{', '.join(self.alterable_params(spec.model))}."
                )
            kwargs = {
                "model": spec.model,
                "dev": self._acting_on(self._ss, spec.model, spec.dev_idx),
                "src": spec.src,
                "t": spec.t,
                "method": spec.method,
                "amount": spec.amount,
            }
            model_name = "Alter"
        else:  # pragma: no cover — Pydantic discriminator should prevent this
            raise DisturbanceValidationError(
                f"unknown disturbance kind: {type(spec).__name__}"
            )

        try:
            idx: int | str = self._ss.add(model_name, kwargs)
        except Exception as exc:  # noqa: BLE001
            # Don't pollute the replay log on rejection — the caller saw
            # an exception, ``list_disturbances`` must reflect that.
            raise DisturbanceValidationError(
                f"ANDES rejected {model_name} spec: {_sanitize_message(str(exc))}"
            ) from exc
        self._disturbance_log.append(spec)
        self._client_events.append((model_name, idx))
        return idx

    def in_service_at(self, model: str, dev_idx: int | str, t: float) -> bool:
        """Whether a device is in service just before ``t`` of the next run.

        A ``Toggle`` changes a status whatever it is, so what one does depends on the
        status the device starts with and on every switch of it that comes before.
        """
        ss = self._require_loaded()
        found = getattr(ss, model)
        idx = self._coerce_existing_idx(ss, model, dev_idx)
        on = bool(found.u.v[list(found.idx.v).index(idx)])
        toggle = ss.Toggle
        rows = zip(toggle.u.v, toggle.model.v, toggle.dev.v, toggle.t.v, strict=True)
        flips = sum(
            1 for u, name, dev, at in rows if u and name == model and str(dev) == str(idx) and at <= t
        )
        return on != bool(flips % 2)

    def setpoint_target(self, key: str, signal: str) -> dict[str, Any]:
        """The device and the value an ``Alter`` changes to move a unit's reference.

        ANDES names the references a model takes (``_setpoints``) and finds the
        controller of a machine or a converter that has one. ``key`` is a generating
        unit; ``signal`` is ``p_ref``, ``q_ref``, ``v_ref`` or ``omega_ref``. A unit
        without a governor takes ``p_ref`` as its mechanical power, and one without an
        exciter has no voltage reference.

        ``per_unit`` is what one per unit of the reference is in the value found. It is
        ``None`` where the value is the reference itself; where it is a number the value
        has an offset too, and only a step of it can be told.

        Some governors declare a reference that none of their equations read (contract 17
        in ``ANDES_VERSIONS.md``): the value they do read is taken, or the reference is
        refused, so that a step never passes without effect.
        """
        ss = self._require_loaded()
        for entry in self.keys().entries():
            if not entry.key.startswith(f"{key}/"):
                continue
            model = getattr(ss, entry.model, None)
            group = ss.groups.get(getattr(model, "group", ""))
            if group is None or not hasattr(type(group), "_setpoint_priority"):
                continue
            name = "pref" if signal == "omega_ref" else signal.replace("_", "")
            try:
                found, idx = group._resolve_setpoint(ss, entry.idx, name)  # noqa: SLF001
            except KeyError:
                continue
            finally:
                # ANDES keeps the lookup, and an element may still be added.
                group.__dict__.pop("_ctrl_cache", None)
            per_unit: float | None = None
            if signal == "omega_ref":
                source = "wref0"
            elif signal == "v_ref" and found.class_name == entry.model and found.group == "SynGen":
                # The machine's own is its field voltage.
                continue
            else:
                source = found._setpoints[name]  # noqa: SLF001
            if signal == "p_ref" and not _is_read(found, source):
                source = _POWER_REFERENCE_READ.get(found.class_name, source)
                if source == "q0":
                    # The flow of a hydro turbine: the power is At (q0 - qNL).
                    per_unit = 1.0 / float(found.At.v[list(found.idx.v).index(idx)])
            if not _is_read(found, source):
                raise DisturbanceValidationError(
                    f"{key} has no reference {signal} to move: none of the equations of "
                    f"{found.class_name} in ANDES reads one"
                )
            return {
                "model": found.class_name,
                "dev_idx": idx,
                "src": source,
                "per_unit": per_unit,
            }
        raise DisturbanceValidationError(f"{key} has no model that takes the reference {signal}")

    def list_disturbances(self) -> list[DisturbanceSpec]:
        """Return a defensive copy of the currently-recorded disturbance specs.

        The list reflects every spec that was successfully accepted by
        ``add_disturbance`` since the most recent ``load_case`` /
        ``reload_case`` / ``clear_disturbances`` call. The route layer
        consumes this for the ``GET /sessions/{id}/disturbances`` sync
        endpoint.
        """
        return list(self._disturbance_log)

    def clear_disturbances(self) -> None:
        """Clear the disturbance log without touching the loaded System.

        Does NOT remove the actual ``Fault`` / ``Toggle`` / ``Alter`` devices
        that were already added to ``self._ss`` — only the replay log. The
        Wrapper has no public delete-disturbance API on the System (ANDES
        ``ss.add`` rejects post-setup; pre-setup it offers no removal hook
        either). To fully purge, callers must ``reload_case()`` and
        re-replay only what they want to keep.
        """
        self._disturbance_log = []

    def silence_events(self) -> int:
        """Take every timed event out of service, and answer how many there were.

        For a System that is to go through a list of disturbances and nothing
        else: the ``Fault``, ``Toggle`` and ``Alter`` devices its file holds stay
        in it and do nothing. The disturbances added so far are among them, so the
        log is emptied.
        """
        if self._ss is None:
            raise NoCaseLoadedError("no case has been loaded")
        if self._ss.is_setup:
            raise DisturbanceCommitError()
        silenced = 0
        for name in ("Fault", "Toggle", "Alter"):
            status = getattr(self._ss, name).u
            silenced += sum(1 for value in status.v if value)
            status.v = [0.0] * len(status.v)
        self._disturbance_log = []
        return silenced

    def replay_disturbances(self) -> int:
        """Re-add every spec in ``self._disturbance_log`` to the current System.

        Intended use: ``reload_case()`` (which clears the log because
        it ``load_case``s a fresh System) → ``replay_disturbances()``
        (re-adds them on the new pre-setup System). Returns the number
        of specs replayed.

        No-op (returns 0, logs a warning) if the System is post-setup —
        ANDES rejects ``add()`` calls then. No-op if the log is empty.
        On individual replay failure raises ``DisturbanceValidationError``;
        already-replayed specs remain on the System and the log is rebuilt
        only for those entries that succeeded BEFORE the failure.
        """
        log = logging.getLogger("tensa.wrapper.disturbance-replay")
        if self._ss is None:
            raise NoCaseLoadedError("no case has been loaded")
        if self._ss.is_setup:
            log.warning(
                "replay_disturbances called post-setup; no-op. "
                "Call reload_case() first to return to pre-setup."
            )
            return 0
        # Snapshot before reset — re-calling ``add_disturbance`` re-appends to
        # ``self._disturbance_log``; without the snapshot the iteration would
        # double-count and grow without bound.
        pending = list(self._disturbance_log)
        self._disturbance_log = []
        for spec in pending:
            self.add_disturbance(spec)
        return len(pending)

    # ----- introspection (Unit 1b of v0.2) -----

    def alterable_params(self, model: str) -> list[str]:
        """Return the ordered list of parameter names that ANDES will accept
        as ``src`` for an ``Alter`` disturbance on the given model.

        The rule mirrors ANDES's ``alter()`` contract: a parameter is
        alterable iff it is a ``NumParam`` instance AND not an ``ExtParam``
        (which is a derived/external value sourced off another model).
        Topology refs (``IdxParam``: ``bus``, ``bus1``, ``area``, etc.) and
        string identifiers (``DataParam``: ``idx``, ``name``) are excluded.

        Raises ``NoCaseLoadedError`` if no case is loaded on the session.
        Raises ``ElementValidationError`` if the model name is not a known
        attribute on the loaded ``System`` (404 at the API layer).

        Works pre- or post-setup — ``model.params`` is populated at parse
        time.
        """
        from andes.core.param import ExtParam, NumParam

        ss = self._require_loaded()
        model_obj = getattr(ss, model, None)
        # ANDES populates a ``params`` OrderedDict on every Model instance at
        # ``__init__``. Reject not-a-model attributes like ``ss.config`` or
        # ``ss.dae`` (which exist on the System but aren't ANDES models) by
        # checking that ``params`` exists and is dict-shaped.
        params_dict: Any = (
            getattr(model_obj, "params", None) if model_obj is not None else None
        )
        if not isinstance(params_dict, dict):
            raise ElementValidationError(
                f"unknown model {model!r} on the loaded System"
            )
        out: list[str] = []
        for name, param in params_dict.items():
            if not isinstance(param, NumParam):
                continue
            if isinstance(param, ExtParam):
                continue
            out.append(str(name))
        # ANDES applies time-domain alterations to certain ConstService values,
        # NOT the NumParam set-points: a PQ load's TDS power is Ppf/Qpf, while
        # p0/q0 only feed power flow and are silent no-ops in TDS. Those services
        # are not NumParams so the loop above misses them — surface a small,
        # conservative whitelist of TDS-relevant services so "increase a load"
        # offers the source that actually moves the simulation.
        services: Any = getattr(model_obj, "services", None)
        if isinstance(services, dict):
            for svc_name in _ALTERABLE_SERVICES.get(model, ()):
                if svc_name in services and svc_name not in out:
                    out.append(svc_name)
        return out
