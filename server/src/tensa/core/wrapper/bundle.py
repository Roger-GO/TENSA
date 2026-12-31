"""Reproducibility bundle import."""

from __future__ import annotations

from tensa.core.case_bundle import CaseBundles
from tensa.core.wrapper.case import CaseMixin


class BundleMixin(CaseMixin, CaseBundles):
    """Import a reproducibility bundle into an ANDES session."""
