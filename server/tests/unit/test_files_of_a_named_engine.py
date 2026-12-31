"""A session has no engine, and what it writes names none.

Snapshots and bundles written while a session had one name it. They are read like any other,
whichever it is.
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest

from tensa.core.disturbance import FaultSpec
from tensa.core.open_case import OpenCase
from tensa.core.worker import HANDLERS

_CASE = """function mpc = two
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
 1 3  0  0 0 0 1 1.0 0 230 1 1.1 0.9;
 2 1 50 10 0 0 1 1.0 0 230 1 1.1 0.9;
];
mpc.gen = [
 1 50 0 100 -100 1.0 100 1 200 0 0 0 0 0 0 0 0 0 0 0 0;
];
mpc.branch = [
 1 2 0.01 0.1 0.02 0 0 0 0 0 1 -360 360;
];
"""


@pytest.fixture
def case(tmp_path: Path) -> OpenCase:
    (tmp_path / "two.m").write_text(_CASE, encoding="utf-8")
    case = OpenCase(workspace=tmp_path)
    case.load_case(tmp_path / "two.m")
    case.edit_element("Bus", 2, {"vmax": 1.07})
    case.add_disturbance(FaultSpec(kind="fault", bus_idx=2, tf=1.0, tc=1.1, xf=0.01, rf=0.0))
    return case


@pytest.mark.parametrize("engine", ["andes", "sienna", "one of tomorrow", None])
def test_a_snapshot_that_names_an_engine_is_read(case: OpenCase, tmp_path: Path, engine: str | None) -> None:
    case.save_snapshot("s1")
    (sidecar,) = tmp_path.glob("snapshots/*/s1.json")
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    assert "engine" not in data
    if engine is not None:
        sidecar.write_text(json.dumps({**data, "engine": engine}), encoding="utf-8")

    other = OpenCase(workspace=tmp_path)
    other.load_case(tmp_path / "two.m")
    other.restore_snapshot("s1")
    assert other.held.document == case.held.document
    assert other.told() == case.told()


@pytest.mark.parametrize("engine", ["andes", "sienna", "one of tomorrow", None])
def test_a_bundle_that_names_an_engine_is_read(case: OpenCase, tmp_path: Path, engine: str | None) -> None:
    content = HANDLERS["export_bundle"](case, {})
    with zipfile.ZipFile(io.BytesIO(content)) as read:
        entries = {name: read.read(name) for name in read.namelist()}
    manifest = json.loads(entries["manifest.json"])
    assert "engine" not in manifest
    if engine is not None:
        entries["manifest.json"] = json.dumps({**manifest, "engine": engine}).encode()
        held = io.BytesIO()
        with zipfile.ZipFile(held, "w") as written:
            for name, data in entries.items():
                written.writestr(name, data)
        content = held.getvalue()

    folder = tmp_path / "other"
    folder.mkdir()
    other = OpenCase(workspace=folder)
    assert other.import_bundle(content)["status"] == "committed"
    assert other.held.document.buses == case.held.document.buses
    assert other.told() == case.told()
