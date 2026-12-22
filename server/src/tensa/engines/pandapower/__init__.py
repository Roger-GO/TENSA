"""The pandapower analysis engine.

The runtime is imported without importing pandapower itself. The engine package is
loaded only when a worker starts a pandapower side session.
"""

from tensa.engines.pandapower.runtime import pandapower_runtime

__all__ = ["pandapower_runtime"]
