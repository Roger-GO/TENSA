"""The compiled image of the engine's Julia modules: which there is, and whether it is of these.

Julia compiles a function when it is first called, and the Sienna packages are large: a worker
that includes the modules from their files spends minutes compiling before the first answer.
``julia/compiled/`` therefore holds four small Julia packages whose source includes the same files.
``tensa warm-cache --engine sienna`` precompiles them (``setup.py``) while Julia goes through the
work of ``workload.py``, so the native code of what it ran is on disk, in Julia's own depot
beside that of every other package, and a worker loads it (``bridge.py``).

The packages are found through ``JULIA_LOAD_PATH`` (:func:`load_path`): a folder of packages is an
environment of Julia's, so the shipped ``Project.toml`` and ``Manifest.toml`` know nothing of
them. Each states the packages it uses in a ``Project.toml`` of its own, and Julia finds those in
the Manifest of the project.

Nothing depends on the image. The stamp the setup writes into the project folder
(:data:`STAMP`) has the digest of the files it was made of. Where there is no stamp, or one of
other files, the modules are included as they are, which is slower and gives the same answers,
and :func:`slow_reason` says how to have it quick. A worker asks Julia once more whether the
image fits what it runs, and never compiles one.

Nothing here imports ``juliacall`` or starts Julia.
"""

from __future__ import annotations

import hashlib
import json
import os
import tomllib
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from functools import cache
from pathlib import Path
from typing import Final

from tensa.engines.sienna import environment

#: Written into the project folder when the image was made.
STAMP: Final = ".tensa-sienna-compiled"


@dataclass(frozen=True)
class Package:
    """One package of ``julia/compiled/``."""

    name: str
    #: The modules it has, which are the modules a worker would include.
    modules: tuple[str, ...]
    #: The package it takes modules from.
    needs: tuple[str, ...] = ()

    @property
    def uuid(self) -> str:
        return _uuid(self.name)


#: Every package, each after the one it needs. They are apart because loading the packages of
#: the dynamics or of the operations takes seconds a session without them does not spend.
PACKAGES: Final = (
    Package("TensaCompiledCase", ("TensaSienna", "TensaSiennaCase", "TensaSiennaNet")),
    Package("TensaCompiledDyn", ("TensaSiennaDyn",), ("TensaCompiledCase",)),
    Package("TensaCompiledOps", ("TensaSiennaOps",), ("TensaCompiledCase",)),
    Package("TensaCompiledPowerModels", ("TensaPowerModels",)),
)
_OF_MODULE: Final[Mapping[str, Package]] = {
    module: package for package in PACKAGES for module in package.modules
}


def folder() -> Path:
    """The folder of the packages, shipped with this one."""
    return environment.module_path().parent / "compiled"


@cache
def _uuid(name: str) -> str:
    project = tomllib.loads((folder() / name / "Project.toml").read_text(encoding="utf-8"))
    return str(project["uuid"])


def load_path() -> str:
    """``JULIA_LOAD_PATH`` of every Julia TENSA starts: the project, the packages of
    ``julia/compiled/`` and the standard library, and nothing of the user's own environment."""
    return os.pathsep.join(("@", str(folder()), "@stdlib"))


def _digest(paths: list[Path]) -> str:
    found = hashlib.sha256()
    for path in paths:
        # A checkout can have either line ending, and Julia compiles the same from both.
        text = path.read_bytes().replace(b"\r\n", b"\n")
        found.update(f"{path.name} {len(text)}\n".encode())
        found.update(text)
    return found.hexdigest()


@cache
def sources_digest() -> str:
    """What the image is made of: the modules, the packages around them and the Manifest, and
    the folder they are in, since Julia takes no image of the same files in another place."""
    from tensa.engines.sienna import setup

    found = _digest(
        [
            setup.packaged_project() / "Manifest.toml",
            *sorted(environment.module_path().parent.glob("*.jl")),
            environment.powermodels_module_path(),
            *sorted(folder().rglob("*.toml")),
            *sorted(folder().rglob("*.jl")),
        ]
    )
    return hashlib.sha256(f"{found} {folder().resolve()}".encode()).hexdigest()


@dataclass(frozen=True)
class Stamp:
    """What a setup says of the image it made."""

    sources: str
    #: The digest of the work that was done meanwhile, which decides what is compiled and not
    #: whether it fits.
    workload: str
    packages: tuple[str, ...]
    #: The files Julia wrote for each package, so that a later setup can remove them.
    files: Mapping[str, tuple[str, ...]] = field(default_factory=dict)


def write_stamp(project: Path, stamp: Stamp) -> None:
    (project / STAMP).write_text(json.dumps(asdict(stamp), indent=1) + "\n", encoding="utf-8")


def read_stamp(project: Path) -> Stamp | None:
    """The stamp in the project folder, or None for none or one that cannot be read."""
    try:
        told = json.loads((project / STAMP).read_text(encoding="utf-8"))
        return Stamp(
            str(told["sources"]),
            str(told["workload"]),
            tuple(map(str, told["packages"])),
            {str(name): tuple(map(str, files)) for name, files in told["files"].items()},
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def package_of(module: str, project: Path) -> tuple[Package | None, str]:
    """The compiled package that has ``module``, or None and why it is not to be used."""
    package = _OF_MODULE.get(module)
    if package is None:
        return None, f"no compiled package has {module}"
    stamp = read_stamp(project)
    if stamp is None:
        return None, "the engine's Julia modules were not compiled here"
    if stamp.sources != sources_digest():
        return None, "the engine's Julia modules were compiled by another version or copy of TENSA"
    if any(name not in stamp.packages for name in (package.name, *package.needs)):
        return None, f"a part of Sienna's code ({package.name}) was not compiled when Sienna was set up"
    return package, ""


def slow_reason(project: Path) -> str | None:
    """Why the first run of each kind takes minutes, and what makes it quick; None when it is."""
    for package in PACKAGES:
        found, why = package_of(package.modules[0], project)
        if found is None:
            return (
                f"{why}, so the first run of each kind in a session takes minutes. "
                "To make it quick, run: tensa warm-cache --engine sienna"
            )
    return None
