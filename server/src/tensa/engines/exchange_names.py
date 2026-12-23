"""What an engine that reads a written case calls the elements of the open one.

An engine names the elements of a file by what the file says: the two buses of a branch in
the order of its record, its circuit, the id of a device. The open case can have named one
otherwise. The key of a branch that came from a format with no circuits has the lower bus
first whichever way the branch runs, an edit leaves the keys of the other elements alone, and
a MATPOWER file has no circuit and no id at all. The file is written from the case document
in its own order, so reading its identity back says which element got which name.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from tensa.engines.case_doc import CaseDocument, CaseDocumentError
from tensa.engines.file_numbers import numbered_for_files
from tensa.engines.identity import read_identity
from tensa.engines.keys import branch_key, bus_key, generator_key, load_key, shunt_key

#: The key of an element that can go by another name; the bar of a series name, the slash
#: of a controller and the marks of a sentence end it.
_KEY = re.compile(r"\b(?:bus|branch|gen|load|shunt):[^\s|/,;:\"'()\[\]]+")


def _numbered(keys: Iterable[str]) -> list[str]:
    """The keys as a book gives them: the second of one name gets ``~2``."""
    seen: Counter[str] = Counter()
    answer = []
    for key in keys:
        seen[key] += 1
        answer.append(key if seen[key] == 1 else f"{key}~{seen[key]}")
    return answer


def names_in_file(document: CaseDocument, path: str | Path) -> dict[str, str]:
    """By key of the document, the key an engine gives it that reads the written ``path``.

    Only those that differ are in it.
    """
    from tensa.engines.doc_raw import branches_in_raw_order

    identity = read_identity(path)
    written_as = numbered_for_files(document)
    names = {
        bus.key: bus_key(new.number)
        for bus, new in zip(document.buses, written_as.buses, strict=True)
    }
    document = written_as
    records: list[Any] = (
        branches_in_raw_order(document)
        if Path(path).suffix.lower() == ".raw"
        else [*document.lines, *document.transformers]
    )
    ends = [(record.from_bus, record.to_bus) for record in records]
    if ends != [(branch.from_bus, branch.to_bus) for branch in identity.branches]:
        raise CaseDocumentError(f"{Path(path).name} does not have the branches of the case")
    written = _numbered(
        branch_key(branch.from_bus, branch.to_bus, branch.ckt) for branch in identity.branches
    )
    names.update((record.key, key) for record, key in zip(records, written, strict=True))
    kinds: tuple[tuple[Sequence[Any], Sequence[Any], Callable[[int, str], str]], ...] = (
        (document.generators, identity.generators, generator_key),
        (document.loads, identity.loads, load_key),
        (document.shunts, identity.fixed_shunts, shunt_key),
    )
    for held, devices, key_of in kinds:
        found: dict[int, list[str]] = defaultdict(list)
        for device, key in zip(
            devices, _numbered(key_of(item.bus, item.id) for item in devices), strict=True
        ):
            found[device.bus].append(key)
        on_bus: dict[int, list[str]] = defaultdict(list)
        for record in held:
            on_bus[record.bus].append(record.key)
        for bus, keys in on_bus.items():
            # A MATPOWER file has the loads of a bus in one, which is no one of them, and the
            # charging of a transformer is written as a shunt after the case's own.
            if len(found[bus]) >= len(keys):
                names.update(zip(keys, found[bus], strict=False))
    return {key: name for key, name in names.items() if key != name}


def names_by_handle(
    home: Iterable[Mapping[str, Any]], side: Iterable[Mapping[str, Any]]
) -> dict[str, str]:
    """The same for a file that keeps the engine's own handles, from two lists of keys."""
    named = {(str(row["model"]), str(row["idx"])): str(row["key"]) for row in side}
    pairs = (
        (str(row["key"]), named.get((str(row["model"]), str(row["idx"])))) for row in home
    )
    return {key: name for key, name in pairs if name is not None and key != name}


def renamed(value: Any, names: Mapping[str, str]) -> Any:
    """``value`` with every key in it, in names and in sentences, called as ``names`` says."""
    if not names:
        return value
    # A key of what an engine added, or with a space in its name, is found as it is written.
    whole = sorted((key for key in names if not _KEY.fullmatch(key)), key=len, reverse=True)
    pattern = _KEY
    if whole:
        written = "|".join(re.escape(key) for key in whole)
        pattern = re.compile(rf"(?<![\w:])(?:{written})(?![\w~]|[-.]\w)|{_KEY.pattern}")

    def called(item: Any) -> Any:
        if isinstance(item, str):
            return pattern.sub(lambda found: _one(found.group(0), names), item)
        if isinstance(item, Mapping):
            return {called(name): called(inner) for name, inner in item.items()}
        if isinstance(item, (list, tuple)):
            return [called(inner) for inner in item]
        return item

    return called(value)


def _one(key: str, names: Mapping[str, str]) -> str:
    # A sentence can end right behind a key, and an id can hold a full stop.
    if key in names:
        return names[key]
    bare = key.rstrip(".")
    return names[bare] + key[len(bare):] if bare in names else key


def reversed_names(names: Mapping[str, str]) -> dict[str, str]:
    """From the engine's names back to the document's."""
    return {name: key for key, name in names.items()}


__all__ = ["names_by_handle", "names_in_file", "renamed", "reversed_names"]
