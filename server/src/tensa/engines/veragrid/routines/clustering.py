"""The steps of a load profile that stand for the rest, picked by VeraGrid's clustering."""

from __future__ import annotations

from typing import Any

import numpy as np

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import Answer


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Put the steps in groups of like load and answer the middlemost step of each.

    VeraGrid clusters the steps by the power of every bus. Here every load follows the one
    profile, so the buses' powers at two steps lie as far apart as the two factors, times a
    number that is the same for all steps: the groups of the factors are those of the buses.
    """
    from VeraGridEngine.Simulations.Clustering.clustering import kmeans_sampling

    _exchange, document, _grid, _keys = state.require()
    factors = np.asarray(options["load_profile"], dtype=float)
    points = int(options["points"])
    different = len(np.unique(factors))
    if points > different:
        raise ElementValidationError(
            f"points must not be more than the {different} different values of load_profile, "
            f"got {points}"
        )
    kept, weights, _groups = kmeans_sampling(x_input=factors[:, None], n_points=points)
    in_service = {bus.number for bus in document.buses if bus.in_service}
    load_mw = sum(
        load.p_mw or 0.0
        for load in document.loads
        if load.in_service and load.bus in in_service
    )
    mean = float(np.dot(weights, factors[kept]))
    return Answer(
        method=(
            "VeraGrid's k-means clustering, with ten starts and a fixed seed, puts the steps in "
            "groups of like load and keeps the step nearest the mean of each; its weight is "
            "the share of the steps in its group."
        ),
        tables={
            "steps": [
                {
                    "step": int(step),
                    "probability": float(weight),
                    "load_mw": load_mw * float(factors[step]),
                }
                for step, weight in zip(kept, weights, strict=True)
            ]
        },
        notes=[
            "Steps are counted from 0.",
            f"The steps kept have a weighted mean load of {load_mw * mean:.6g} MW; that of the "
            f"whole profile is {load_mw * float(factors.mean()):.6g} MW.",
        ],
    )
