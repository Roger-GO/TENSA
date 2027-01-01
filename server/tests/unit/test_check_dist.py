"""``scripts/check_dist.py`` refuses a release that is missing something.

The script runs in the publish workflow against the sdist and wheel that
``python -m build`` made. These tests feed it small archives laid out like the
real ones, then break one thing at a time. They skip when the tests run away
from a checkout.
"""

from __future__ import annotations

import io
import json
import tarfile
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

from tests._repo import SCRIPTS_DIR, WEB_DIR, load_module

pytestmark = pytest.mark.unit


def _script() -> ModuleType:
    return load_module("check_dist", SCRIPTS_DIR / "check_dist.py")


def _metadata(version: str, name: str = "tensa", extra: str = "") -> str:
    return (
        f"Metadata-Version: 2.4\nName: {name}\nVersion: {version}\n"
        f"License-Expression: GPL-3.0-or-later\nLicense-File: LICENSE\n{extra}"
        "\nA long description.\n"
    )


_CATALOG = json.dumps({"version": 1, "examples": []})
_WHEEL_FILES = {
    "tensa/__init__.py": "",
    "tensa/static/index.html": "<html></html>",
    "tensa/static/assets/index-abc.js": "//",
    "tensa/static/THIRD-PARTY-LICENSES.txt": "licenses",
    "tensa/examples/catalog.json": _CATALOG,
    "tensa/examples/NOTICE.md": "notice",
    "tensa/engines/sienna/envs/dyn/Project.toml": "[deps]",
    "tensa/engines/sienna/envs/dyn/Manifest.toml": 'julia_version = "1.13.4"',
    "tensa/engines/sienna/julia/TensaSienna.jl": "module TensaSienna end",
    "tensa/engines/sienna/julia/TensaSiennaDyn.jl": "module TensaSiennaDyn end",
    "tensa/engines/sienna/julia/TensaSiennaNet.jl": "module TensaSiennaNet end",
    "tensa/engines/sienna/julia/TensaSiennaOps.jl": "module TensaSiennaOps end",
    "tensa/engines/sienna/julia/TensaSiennaCase.jl": "module TensaSiennaCase end",
    "tensa/engines/pandapower/julia/TensaPowerModels.jl": "module TensaPowerModels end",
    "tensa/engines/sienna/julia/compiled/replay.jl": "",
    "tensa/engines/sienna/julia/compiled/TensaCompiledCase/Project.toml": "",
    "tensa/engines/sienna/julia/compiled/TensaCompiledCase/src/TensaCompiledCase.jl": "",
    "tensa/engines/sienna/julia/compiled/TensaCompiledDyn/Project.toml": "",
    "tensa/engines/sienna/julia/compiled/TensaCompiledDyn/src/TensaCompiledDyn.jl": "",
    "tensa/engines/sienna/julia/compiled/TensaCompiledOps/Project.toml": "",
    "tensa/engines/sienna/julia/compiled/TensaCompiledOps/src/TensaCompiledOps.jl": "",
    "tensa/engines/sienna/julia/compiled/TensaCompiledPowerModels/Project.toml": "",
    "tensa/engines/sienna/julia/compiled/TensaCompiledPowerModels/src/TensaCompiledPowerModels.jl": "",
    "tensa-{v}.dist-info/licenses/LICENSE": "license",
}
_SDIST_FILES = {
    "src/tensa/__init__.py": "",
    "src/tensa/static/index.html": "<html></html>",
    "src/tensa/static/assets/index-abc.js": "//",
    "src/tensa/static/THIRD-PARTY-LICENSES.txt": "licenses",
    "src/tensa/examples/catalog.json": _CATALOG,
    "src/tensa/examples/NOTICE.md": "notice",
    "src/tensa/engines/sienna/envs/dyn/Project.toml": "[deps]",
    "src/tensa/engines/sienna/envs/dyn/Manifest.toml": 'julia_version = "1.13.4"',
    "src/tensa/engines/sienna/julia/TensaSienna.jl": "module TensaSienna end",
    "src/tensa/engines/sienna/julia/TensaSiennaDyn.jl": "module TensaSiennaDyn end",
    "src/tensa/engines/sienna/julia/TensaSiennaNet.jl": "module TensaSiennaNet end",
    "src/tensa/engines/sienna/julia/TensaSiennaOps.jl": "module TensaSiennaOps end",
    "src/tensa/engines/sienna/julia/TensaSiennaCase.jl": "module TensaSiennaCase end",
    "src/tensa/engines/pandapower/julia/TensaPowerModels.jl": "module TensaPowerModels end",
    "src/tensa/engines/sienna/julia/compiled/replay.jl": "",
    "src/tensa/engines/sienna/julia/compiled/TensaCompiledCase/Project.toml": "",
    "src/tensa/engines/sienna/julia/compiled/TensaCompiledCase/src/TensaCompiledCase.jl": "",
    "src/tensa/engines/sienna/julia/compiled/TensaCompiledDyn/Project.toml": "",
    "src/tensa/engines/sienna/julia/compiled/TensaCompiledDyn/src/TensaCompiledDyn.jl": "",
    "src/tensa/engines/sienna/julia/compiled/TensaCompiledOps/Project.toml": "",
    "src/tensa/engines/sienna/julia/compiled/TensaCompiledOps/src/TensaCompiledOps.jl": "",
    "src/tensa/engines/sienna/julia/compiled/TensaCompiledPowerModels/Project.toml": "",
    "src/tensa/engines/sienna/julia/compiled/TensaCompiledPowerModels/src/TensaCompiledPowerModels.jl": "",
    "LICENSE": "license",
    "hatch_build.py": "",
    "pyproject.toml": "",
}


def _wheel(
    out: Path,
    version: str = "0.5.0",
    *,
    drop: tuple[str, ...] = (),
    extra: dict[str, str] | None = None,
    name: str = "tensa",
) -> Path:
    files = {k.format(v=version): v_ for k, v_ in _WHEEL_FILES.items()}
    files[f"tensa-{version}.dist-info/METADATA"] = _metadata(version, name)
    files.update(extra or {})
    path = out / f"tensa-{version}-py3-none-any.whl"
    with zipfile.ZipFile(path, "w") as wheel:
        for member, text in files.items():
            if member not in drop:
                wheel.writestr(member, text)
    return path


def _sdist(
    out: Path,
    version: str = "0.5.0",
    *,
    drop: tuple[str, ...] = (),
    extra: dict[str, str] | None = None,
) -> Path:
    files = dict(_SDIST_FILES)
    files["PKG-INFO"] = _metadata(version)
    files.update(extra or {})
    path = out / f"tensa-{version}.tar.gz"
    with tarfile.open(path, "w:gz") as sdist:
        for member, text in files.items():
            if member in drop:
                continue
            data = text.encode("utf-8")
            info = tarfile.TarInfo(f"tensa-{version}/{member}")
            info.size = len(data)
            sdist.addfile(info, io.BytesIO(data))
    return path


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    out = tmp_path / "dist"
    out.mkdir()
    _wheel(out)
    _sdist(out)
    return out


def test_a_complete_release_passes(dist: Path) -> None:
    assert _script().check(dist) == []
    assert _script().check(dist, "v0.5.0") == []
    assert _script().check(dist, "0.5.0") == []


def test_main_reports_success_and_failure(dist: Path, capsys: pytest.CaptureFixture[str]) -> None:
    script = _script()
    assert script.main([str(dist), "--tag", "v0.5.0"]) == 0
    assert "ok:" in capsys.readouterr().out
    assert script.main([str(dist), "--tag", "v0.6.0"]) == 1
    assert "v0.6.0" in capsys.readouterr().err


def test_a_tag_for_another_version_is_refused(dist: Path) -> None:
    problems = _script().check(dist, "v0.6.0")
    assert len(problems) == 1
    assert "v0.6.0" in problems[0]
    assert "0.5.0" in problems[0]


def test_a_tag_is_compared_as_a_version_not_as_text(tmp_path: Path) -> None:
    """``v0.5.0-rc.1`` and ``0.5.0rc1`` are the same release."""
    out = tmp_path / "dist"
    out.mkdir()
    _wheel(out, "0.5.0rc1")
    _sdist(out, "0.5.0rc1")
    assert _script().check(out, "v0.5.0-rc.1") == []
    assert _script().check(out, "v0.5.0") != []


def test_a_tag_that_is_not_a_version_is_refused(dist: Path) -> None:
    (problem,) = _script().check(dist, "release-final")
    assert "release-final" in problem


def test_a_wheel_and_sdist_of_different_versions_are_refused(tmp_path: Path) -> None:
    out = tmp_path / "dist"
    out.mkdir()
    _wheel(out, "0.5.0")
    _sdist(out, "0.4.0")
    assert any("0.5.0" in p and "0.4.0" in p for p in _script().check(out))


def test_missing_or_extra_archives_are_refused(tmp_path: Path, dist: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    assert len(_script().check(empty)) == 2

    _wheel(dist, "0.5.1")  # a second wheel
    assert any("expected one wheel" in p for p in _script().check(dist))


@pytest.mark.parametrize("missing", ["tensa/static/index.html", "tensa/static/assets/index-abc.js"])
def test_a_wheel_without_the_ui_is_refused(tmp_path: Path, missing: str) -> None:
    out = tmp_path / "dist"
    out.mkdir()
    _wheel(out, drop=(missing,))
    _sdist(out)
    (problem,) = _script().check(out)
    assert ".whl" in problem
    assert "tensa/static" in problem


@pytest.mark.parametrize(
    "missing", ["src/tensa/static/index.html", "LICENSE", "hatch_build.py", "pyproject.toml"]
)
def test_an_sdist_that_cannot_be_rebuilt_is_refused(tmp_path: Path, missing: str) -> None:
    out = tmp_path / "dist"
    out.mkdir()
    _wheel(out)
    _sdist(out, drop=(missing,))
    (problem,) = _script().check(out)
    assert missing in problem


def test_an_archive_without_the_licences_of_what_the_ui_bundles_is_refused(
    tmp_path: Path,
) -> None:
    """The UI ships minified React, Radix, React Flow, Apache Arrow, elkjs and more, whose
    licences ask for their notices to go with every copy: the build writes them beside it."""
    out = tmp_path / "dist"
    out.mkdir()
    _wheel(out, drop=("tensa/static/THIRD-PARTY-LICENSES.txt",))
    _sdist(out, drop=("src/tensa/static/THIRD-PARTY-LICENSES.txt",))
    problems = _script().check(out)
    assert len(problems) == 2
    assert any("tensa/static/THIRD-PARTY-LICENSES.txt" in p and ".whl" in p for p in problems)
    assert any(
        "src/tensa/static/THIRD-PARTY-LICENSES.txt" in p and ".tar.gz" in p for p in problems
    )


def test_the_licences_file_is_the_one_the_build_of_the_ui_writes() -> None:
    plugin = WEB_DIR / "vite-plugins" / "thirdPartyLicenses.ts"
    if not plugin.is_file():
        pytest.skip("web/ is not next to the tests")
    name = _script().UI_LICENSES
    assert f"export const LICENSES_FILE = '{name}';" in plugin.read_text(encoding="utf-8")


def test_source_maps_in_either_archive_are_refused(tmp_path: Path) -> None:
    out = tmp_path / "dist"
    out.mkdir()
    _wheel(out, extra={"tensa/static/assets/index-abc.js.map": "{}"})
    _sdist(out, extra={"src/tensa/static/assets/index-abc.js.map": "{}"})
    problems = _script().check(out)
    assert len(problems) == 2
    assert all("source maps" in p and "index-abc.js.map" in p for p in problems)


def test_a_wheel_without_the_license_is_refused(tmp_path: Path) -> None:
    out = tmp_path / "dist"
    out.mkdir()
    _wheel(out, drop=("tensa-0.5.0.dist-info/licenses/LICENSE",))
    _sdist(out)
    (problem,) = _script().check(out)
    assert "license" in problem


@pytest.mark.parametrize(
    ("fields", "complaint"),
    [
        ("License: GNU GENERAL PUBLIC LICENSE\n", "free-text License field"),
        ("Classifier: License :: OSI Approved :: GNU General Public License v3\n", "classifier"),
    ],
)
def test_a_license_written_the_old_way_is_refused_in_both_archives(
    tmp_path: Path, fields: str, complaint: str
) -> None:
    out = tmp_path / "dist"
    out.mkdir()
    metadata = _metadata("0.5.0", extra=fields)
    _wheel(out, extra={"tensa-0.5.0.dist-info/METADATA": metadata})
    _sdist(out, extra={"PKG-INFO": metadata})
    problems = _script().check(out)
    assert len(problems) == 2
    assert all(complaint in p for p in problems)
    assert {".whl" in p for p in problems} == {True, False}


@pytest.mark.parametrize(
    "line", ["", "License-Expression: GPL-3.0-only\n"], ids=["absent", "another license"]
)
def test_the_license_expression_must_be_gpl_3_or_later(tmp_path: Path, line: str) -> None:
    out = tmp_path / "dist"
    out.mkdir()
    metadata = "Metadata-Version: 2.4\nName: tensa\nVersion: 0.5.0\n" + line + "\nBody\n"
    _wheel(out, extra={"tensa-0.5.0.dist-info/METADATA": metadata})
    _sdist(out)
    (problem,) = _script().check(out)
    assert "GPL-3.0-or-later" in problem
    assert ".whl" in problem


def test_another_distribution_is_refused(tmp_path: Path) -> None:
    out = tmp_path / "dist"
    out.mkdir()
    _wheel(out, name="not-tensa")
    _sdist(out)
    (problem,) = _script().check(out)
    assert "not the tensa distribution" in problem


def _catalog_bundling(
    *paths: str, extra: tuple[str, ...] = (), notice: str | None = None
) -> str:
    """A catalog with one bundled entry (its file and any extra files) and one of the user's ANDES."""
    entries = [
        {
            "provenance": {"kind": "bundled", "path": path},
            "extra_files": [{"path": e} for e in extra],
            "licence": {"name": "As stated", **({"notice": notice} if notice else {})},
        }
        for path in paths
    ]
    entries.append({"provenance": {"kind": "andes", "path": "ieee14/ieee14_full.xlsx"}})
    return json.dumps({"version": 1, "examples": entries})


@pytest.mark.parametrize(
    "missing", ["tensa/examples/catalog.json", "tensa/examples/NOTICE.md"]
)
def test_a_wheel_without_the_example_catalog_or_its_notice_is_refused(
    tmp_path: Path, missing: str
) -> None:
    out = tmp_path / "dist"
    out.mkdir()
    _wheel(out, drop=(missing,))
    _sdist(out)
    (problem,) = _script().check(out)
    assert missing in problem
    assert ".whl" in problem


@pytest.mark.parametrize(
    "missing", ["src/tensa/examples/catalog.json", "src/tensa/examples/NOTICE.md"]
)
def test_an_sdist_without_the_example_catalog_or_its_notice_is_refused(
    tmp_path: Path, missing: str
) -> None:
    out = tmp_path / "dist"
    out.mkdir()
    _wheel(out)
    _sdist(out, drop=(missing,))
    (problem,) = _script().check(out)
    assert missing in problem
    assert ".tar.gz" in problem


def test_every_file_the_catalog_bundles_must_be_in_both_archives(tmp_path: Path) -> None:
    catalog = _catalog_bundling("a/a.m", extra=("a/a.dyr",))
    out = tmp_path / "dist"
    out.mkdir()
    _wheel(out, extra={"tensa/examples/catalog.json": catalog})
    _sdist(out, extra={"src/tensa/examples/catalog.json": catalog})
    problems = _script().check(out)
    assert len(problems) == 4
    assert any("tensa/examples/cases/a/a.m" in p and ".whl" in p for p in problems)
    assert any("src/tensa/examples/cases/a/a.dyr" in p and ".tar.gz" in p for p in problems)
    # The file of an entry that is not bundled (the user's ANDES holds it) is not asked for.
    assert not any("ieee14" in p for p in problems)


def test_an_archive_with_every_bundled_file_passes(tmp_path: Path) -> None:
    catalog = _catalog_bundling("a/a.m", extra=("a/a.dyr",))
    out = tmp_path / "dist"
    out.mkdir()
    _wheel(
        out,
        extra={
            "tensa/examples/catalog.json": catalog,
            "tensa/examples/cases/a/a.m": "m",
            "tensa/examples/cases/a/a.dyr": "dyr",
        },
    )
    _sdist(
        out,
        extra={
            "src/tensa/examples/catalog.json": catalog,
            "src/tensa/examples/cases/a/a.m": "m",
            "src/tensa/examples/cases/a/a.dyr": "dyr",
        },
    )
    assert _script().check(out) == []


def test_a_catalog_that_cannot_be_read_is_refused(tmp_path: Path) -> None:
    out = tmp_path / "dist"
    out.mkdir()
    _wheel(out, extra={"tensa/examples/catalog.json": "{not json"})
    _sdist(out, extra={"src/tensa/examples/catalog.json": '{"examples": [{}]}'})
    problems = _script().check(out)
    assert len(problems) == 2
    assert all("unreadable" in p for p in problems)


def test_the_file_that_holds_a_licence_notice_must_be_beside_the_data_in_both_archives(
    tmp_path: Path,
) -> None:
    """The NREL agreement lets RTS-GMLC.RAW be passed on only with its notice, which is the
    file beside it: an archive that holds the data and not the notice is refused."""
    catalog = _catalog_bundling("rts/RTS-GMLC.RAW", notice="The whole notice.")
    out = tmp_path / "dist"
    out.mkdir()
    _wheel(
        out,
        extra={
            "tensa/examples/catalog.json": catalog,
            "tensa/examples/cases/rts/RTS-GMLC.RAW": "raw",
        },
    )
    _sdist(
        out,
        extra={
            "src/tensa/examples/catalog.json": catalog,
            "src/tensa/examples/cases/rts/RTS-GMLC.RAW": "raw",
        },
    )
    problems = _script().check(out)
    assert len(problems) == 2
    assert any("tensa/examples/cases/rts/RTS-GMLC-NOTICE.md" in p and ".whl" in p for p in problems)
    assert any(
        "src/tensa/examples/cases/rts/RTS-GMLC-NOTICE.md" in p and ".tar.gz" in p for p in problems
    )
    # With the notice there, nothing is wrong; and an entry with no notice needs no file.
    _wheel(
        out,
        extra={
            "tensa/examples/catalog.json": catalog,
            "tensa/examples/cases/rts/RTS-GMLC.RAW": "raw",
            "tensa/examples/cases/rts/RTS-GMLC-NOTICE.md": "notice",
        },
    )
    _sdist(
        out,
        extra={
            "src/tensa/examples/catalog.json": catalog,
            "src/tensa/examples/cases/rts/RTS-GMLC.RAW": "raw",
            "src/tensa/examples/cases/rts/RTS-GMLC-NOTICE.md": "notice",
        },
    )
    assert _script().check(out) == []

_SIENNA = (
    "engines/sienna/envs/dyn/Project.toml",
    "engines/sienna/envs/dyn/Manifest.toml",
    "engines/sienna/julia/TensaSienna.jl",
    "engines/sienna/julia/TensaSiennaDyn.jl",
    "engines/sienna/julia/TensaSiennaNet.jl",
    "engines/sienna/julia/TensaSiennaOps.jl",
    "engines/sienna/julia/TensaSiennaCase.jl",
    "engines/pandapower/julia/TensaPowerModels.jl",
    "engines/sienna/julia/compiled/replay.jl",
    "engines/sienna/julia/compiled/TensaCompiledCase/Project.toml",
    "engines/sienna/julia/compiled/TensaCompiledCase/src/TensaCompiledCase.jl",
    "engines/sienna/julia/compiled/TensaCompiledDyn/Project.toml",
    "engines/sienna/julia/compiled/TensaCompiledDyn/src/TensaCompiledDyn.jl",
    "engines/sienna/julia/compiled/TensaCompiledOps/Project.toml",
    "engines/sienna/julia/compiled/TensaCompiledOps/src/TensaCompiledOps.jl",
    "engines/sienna/julia/compiled/TensaCompiledPowerModels/Project.toml",
    "engines/sienna/julia/compiled/TensaCompiledPowerModels/src/TensaCompiledPowerModels.jl",
)


@pytest.mark.parametrize("missing", _SIENNA)
def test_a_wheel_without_the_sienna_julia_files_is_refused(tmp_path: Path, missing: str) -> None:
    out = tmp_path / "dist"
    out.mkdir()
    _wheel(out, drop=(f"tensa/{missing}",))
    _sdist(out)
    (problem,) = _script().check(out)
    assert ".whl" in problem
    assert f"tensa/{missing}" in problem


@pytest.mark.parametrize("missing", _SIENNA)
def test_an_sdist_without_the_sienna_julia_files_is_refused(tmp_path: Path, missing: str) -> None:
    out = tmp_path / "dist"
    out.mkdir()
    _wheel(out)
    _sdist(out, drop=(f"src/tensa/{missing}",))
    (problem,) = _script().check(out)
    assert ".tar.gz" in problem
    assert f"src/tensa/{missing}" in problem
