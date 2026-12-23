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
    from tensa.core.wrapper import Wrapper

    files = _copy(folder / "in", names)
    wrapper = Wrapper(workspace=folder)
    wrapper.load_case(files[0], files[1:] or None)
    return exchange_of(wrapper, folder)


def exchange_of(wrapper: Any, folder: Path) -> dict[str, Any]:
    """The exchange of the case a wrapper has open, with its files in ``folder``."""
    from tensa.core.dyr_writer import write_dyr
    from tensa.engines.andes.case_doc import build_case_document
    from tensa.engines.andes.exchange import names_for_dyr
    from tensa.engines.doc_matpower import write_matpower_document
    from tensa.engines.doc_raw import write_raw_document

    document = build_case_document(wrapper)
    raw, dyr = folder / "exchange.raw", folder / "exchange.dyr"
    write_raw_document(document, raw, no_limit_as_zero=True)
    write_matpower_document(document, folder / "exchange.m", no_limit_as_zero=True)
    system = wrapper._require_loaded()
    records = write_dyr(system, dyr, **names_for_dyr(wrapper, document)).records
    return {
        "document": document.model_dump(mode="json", by_alias=True),
        "raw": str(raw),
        "dyr": str(dyr) if records else None,
        "matpower": str(folder / "exchange.m"),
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


def andes_power_flow(folder: Path, *names: str) -> dict[str, dict[str, Any]]:
    """ANDES's power flow of the same case by key: ``bus`` (v, angle), ``branch`` (p, q,
    p_to, q_to) and ``gen`` (p, q)."""
    from tensa.core.wrapper import Wrapper

    files = _copy(folder / "andes", names)
    wrapper = Wrapper(workspace=folder)
    wrapper.load_case(files[0], files[1:] or None)
    return power_flow_of(wrapper)


def power_flow_of(wrapper: Any) -> dict[str, dict[str, Any]]:
    """The same of the case a wrapper has open."""
    result = wrapper.run_pflow(tolerance=1e-8)
    assert result.converged
    key = {bucket: {str(i): k for i, k in found.items()} for bucket, found in result.keys.items()}
    return {
        "bus": {
            key["bus"][str(i)]: (v, result.bus_angles[i]) for i, v in result.bus_voltages.items()
        },
        "branch": {
            key["line"][str(i)]: (f.p, f.q, f.p_to, f.q_to) for i, f in result.line_flows.items()
        },
        "gen": {
            key["generator"][str(i)]: (g.p, g.q) for i, g in result.generator_outputs.items()
        },
    }


def document_exchange(folder: Path, document: dict[str, Any]) -> dict[str, Any]:
    """The exchange of a case document written in a test, with its files in ``folder``."""
    from tensa.engines.case_doc import validate_case_document
    from tensa.engines.doc_matpower import write_matpower_document
    from tensa.engines.doc_raw import write_raw_document

    folder.mkdir(parents=True, exist_ok=True)
    checked = validate_case_document(document)
    raw, matpower = folder / "exchange.raw", folder / "exchange.m"
    write_raw_document(checked, raw)
    write_matpower_document(checked, matpower)
    return {
        "document": checked.model_dump(mode="json", by_alias=True),
        "raw": str(raw),
        "dyr": None,
        "matpower": str(matpower),
        "native": None,
        "fingerprint": "test",
        "notes": [],
    }


def loaded_state(engine: str, exchange: dict[str, Any]) -> Any:
    """A state of an analysis engine that holds ``exchange``."""
    from tensa.engines.registry import load_runtime

    runtime = load_runtime(engine)
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", exchange, None, None, None)
    return state
