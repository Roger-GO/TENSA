"""The case in the form every engine reads, which stays what it is when it is made again.

An engine is handed the plain document, and one of them makes it once more of what it was
given. A switched shunt that was folded into a shunt of the network the first time was folded
in again there, so Sienna had it twice.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tensa.core.wrapper import Wrapper
from tensa.engines.language.plain import plain_document
from tests._exchange import andes_case

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "name", ["ieee14/ieee14_shuntsw.xlsx", "ieee14/ieee14.raw", "kundur/kundur_full.xlsx", "npcc/npcc.xlsx"]
)
def test_a_plain_document_is_its_own_plain_document(name: str, tmp_path: Path) -> None:
    file = tmp_path / Path(name).name
    file.write_bytes(andes_case(name).read_bytes())
    wrapper = Wrapper(workspace=tmp_path)
    wrapper.load_case(file)
    held = wrapper.held.document
    plain = plain_document(held)
    assert len(plain.shunts) == len(held.shunts) + sum(
        device.kind in ("ShuntSw", "ShuntTD") for device in held.devices
    )
    assert plain_document(plain) == plain
    blocks = {device.key: (0.0, 5.0) for device in held.devices if device.kind == "ShuntSw"}
    settled = plain_document(held, blocks=blocks)
    # What the power flow left in stays, whoever makes the plain document of it again.
    assert plain_document(settled) == settled
