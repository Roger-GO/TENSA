"""An exchange (section 4 of ``design/multiengine/analyses.md``) made of one of ANDES's own
cases, for the tests of the engines that take one, and ANDES's answers to hold them to."""

from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path
from typing import Any


def andes_case(name: str) -> Path:
    """A file of ANDES's own cases (``ieee14/ieee14.raw``)."""
    spec = importlib.util.find_spec("andes")
    assert spec is not None and spec.origin is not None
    path = Path(spec.origin).parent / "cases" / name
    assert path.is_file(), path
    return path


def _copy(folder: Path, names: tuple[str, ...]) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    return [Path(shutil.copy(andes_case(n), folder / Path(n).name)) for n in names]


def make_exchange(folder: Path, *names: str) -> dict[str, Any]:
    """The exchange of the ANDES case ``names`` (the case file, then its ``.dyr``)."""
    from tensa.core.dyr_writer import write_dyr
    from tensa.core.psse_writer import write_raw
    from tensa.core.wrapper import Wrapper
    from tensa.engines.andes.case_doc import build_case_document

    files = _copy(folder / "in", names)
    wrapper = Wrapper(workspace=folder)
    wrapper.load_case(files[0], files[1:] or None)
    document = build_case_document(wrapper)
    raw, dyr = folder / "exchange.raw", folder / "exchange.dyr"
    system = wrapper._require_loaded()
    write_raw(system, str(raw))
    records = write_dyr(system, dyr).records
    return {
        "document": document.model_dump(mode="json", by_alias=True),
        "raw": str(raw),
        "dyr": str(dyr) if records else None,
        "matpower": None,
        "native": None,
        "fingerprint": "test",
        "notes": [],
    }


def andes_system(exchange: dict[str, Any]) -> Any:
    """The System ANDES reads from the exchange's files, before setup."""
    import andes

    return andes.load(
        exchange["raw"],
        addfile=exchange["dyr"],
        setup=False,
        no_output=True,
        default_config=True,
    )
