"""The dynamic models of a PSS/E ``.dyr`` file that PowerSystems reads, by their PSS/E names.

PowerSystems skips a record of any other model. Julia says which when a case is loaded, and
that takes the minute or more Julia needs to start, so what a case holds that Sienna does not
have is looked up here first. The list is that of the PowerSystems release of the shipped
Manifest (its ``psse_dynamic_mapping.yaml``), and a test that starts Julia holds it to that
file. A record can still be refused by Julia for another reason, such as naming no generator.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Final

DYR_MODELS: Final = frozenset(
    {
        # Machines
        "GENROU", "GENSAL", "GENROE", "GENSAE", "GENCLS",
        # Exciters
        "IEEET1", "ESDC1A", "ESDC2A", "ESAC1A", "ESAC6A", "ESAC8B", "EXAC1", "EXAC1A", "EXAC2",
        "EXPIC1", "ESST1A", "ESST4B", "EXST1", "SCRX", "SEXS", "ST6B", "ST8C",
        # Governors
        "GAST", "GGOV1", "HYGOV", "IEEEG1", "TGOV1", "TGOV1DU", "DEGOV1", "PIDGOV", "WPIDHY",
        # Stabilisers
        "IEEEST", "STAB1",
        # Inverters
        "REGCA1", "REECB1", "REPCA1", "DERA1",
    }
)  # fmt: skip

#: ANDES's names for models a ``.dyr`` file calls something else (``core/dyr_writer.py``).
_WRITTEN_AS: Final = {"TGOV1N": "TGOV1"}


def lacking_records(dyr: Path) -> list[dict[str, str]]:
    """The device records of ``dyr`` Sienna has no model for: ``model``, ``bus`` and ``id``.

    A record is split as PowerSystems splits it. A file that cannot be read has none: the
    load then says what is wrong with it.
    """
    try:
        text = dyr.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    found = []
    # What follows the last slash is no record.
    for piece in text.split("/")[:-1]:
        tokens = piece.replace("'", "").replace(",", " ").split()
        if len(tokens) < 3 or tokens[1] in DYR_MODELS:
            continue
        try:
            bus = int(tokens[0])
        except ValueError:
            continue  # an event of ANDES's, or a comment
        found.append({"model": tokens[1], "bus": str(bus), "id": tokens[2]})
    return found


def lacking_models(models: Iterable[str]) -> list[str]:
    """The names among ``models`` Sienna has no model for, each once and sorted."""
    return sorted({name for name in models if _WRITTEN_AS.get(name, name) not in DYR_MODELS})


def refusal(records: Iterable[dict[str, str]]) -> str:
    """The sentence a load is refused with, for a client of the API."""
    named = "; ".join(f"{row['model']} at bus {row['bus']}, id {row['id']}" for row in records)
    return (
        f"the Sienna engine does not support these dynamic records: {named}. Load it with "
        f'on_unsupported "drop" to leave these out, or use the ANDES engine.'
    )
