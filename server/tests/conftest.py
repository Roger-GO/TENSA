"""What every test process does before its first test."""

from __future__ import annotations

from contextlib import suppress

# A test can run an engine in the test process, where a session has a worker for each. ANDES solves
# with a libopenblas of kvxopt, and Ipopt, which Julia loads for the optimisation studies, brings
# another of the same name. Windows gives the second to ask the one that is there: with Julia's
# first, ANDES solved with it and the process ended with an access violation. With this one first
# each has its own.
with suppress(ImportError):
    import kvxopt  # noqa: F401
