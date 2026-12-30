"""An exchange (section 4 of ``design/multiengine/analyses.md``) made of one of ANDES's own
cases, for the tests of the engines that take one, and ANDES's answers to hold them to."""

from __future__ import annotations

import importlib.util
import shutil
import tempfile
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
    return exchange_of(wrapper)


def exchange_of(wrapper: Any, folder: Path | None = None) -> dict[str, Any]:
    """What an engine is handed of the case a wrapper has open."""
    from tensa.engines.andes.case_doc import build_case_document

    del folder
    document = build_case_document(wrapper)
    return {"document": document.model_dump(mode="json", by_alias=True)}


def files_of(exchange: dict[str, Any], folder: Path) -> tuple[Path, Path | None]:
    """The PSS/E files TENSA writes of the case of ``exchange``: the ``.raw`` and the ``.dyr``."""
    from tensa.engines.case_doc import validate_case_document
    from tensa.engines.doc_raw import write_raw_document
    from tensa.engines.language.psse import write_records

    document = validate_case_document(exchange["document"])
    raw, dyr = folder / "exchange.raw", folder / "exchange.dyr"
    write_raw_document(document, raw)
    records = write_records(document)
    if not records.written:
        return raw, None
    dyr.write_text(records.text, encoding="utf-8")
    return raw, dyr


def with_records(exchange: dict[str, Any], records: str) -> dict[str, Any]:
    """The exchange with the dynamic models of a ``.dyr`` text in place of its own."""
    from itertools import count

    from tensa.engines.case_doc import validate_case_document
    from tensa.engines.language.psse import read_records

    document = validate_case_document(exchange["document"])
    number = count(1)
    read = read_records(records, document, lambda kind, _place: f"{kind}:{next(number)}")
    assert not read.problems, read.problems
    changed = document.model_copy(update={"devices": read.devices, "dynamics": []})
    return exchange | {"document": changed.model_dump(mode="json", by_alias=True)}


def records_of(exchange: dict[str, Any]) -> str:
    """The dynamic models of the exchange as a ``.dyr`` text."""
    from tensa.engines.case_doc import validate_case_document
    from tensa.engines.language.psse import write_records

    return write_records(validate_case_document(exchange["document"])).text


def andes_system(exchange: dict[str, Any]) -> Any:
    """The System ANDES reads from the PSS/E files of the case, before setup."""
    import andes

    with tempfile.TemporaryDirectory() as folder:
        raw, dyr = files_of(exchange, Path(folder))
        return andes.load(
            str(raw),
            addfile=None if dyr is None else str(dyr),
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
    """What an engine is handed of a case document written in a test."""
    from tensa.engines.case_doc import validate_case_document

    del folder
    return {"document": validate_case_document(document).model_dump(mode="json", by_alias=True)}


def loaded_state(engine: str, exchange: dict[str, Any]) -> Any:
    """A state of an analysis engine that holds ``exchange``."""
    from tensa.engines.registry import load_runtime

    runtime = load_runtime(engine)
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", exchange, None, None, None)
    return state
