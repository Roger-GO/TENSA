"""One server and one session for the checks of this folder; see ``_bench.py``."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from tests.published._bench import Bench


@pytest.fixture(scope="session")
def bench(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Bench]:
    with Bench.started(tmp_path_factory.mktemp("published") / "workspace") as running:
        yield running
