"""Which engines a test asks for.

pandapower, VeraGrid and Sienna are extras. ``server.yml`` runs the tests with ANDES alone, as a
plain ``pip install tensa`` has it, and ``engines.yml`` runs those that name pandapower or VeraGrid
with both installed, where a skip for one of them fails the job. A test says here which engines it
asks for, and no error is turned into a skip on its own: one that ANDES alone runs into would pass
for a missing extra.
"""

from __future__ import annotations

import pytest

from tensa.engines.registry import engine_unavailable_reason


def need(*engines: str) -> None:
    """Skip the test that runs, or the file that is being imported, without one of the engines."""
    for engine in engines:
        reason = engine_unavailable_reason(engine)
        if reason is not None:
            pytest.skip(reason, allow_module_level=True)


def needs(*engines: str) -> pytest.MarkDecorator:
    """The mark of a test, or of one of its parameters, that skips without one of the engines."""
    reasons = [reason for engine in engines if (reason := engine_unavailable_reason(engine))]
    return pytest.mark.skipif(bool(reasons), reason="; ".join(reasons) or "every engine is here")
