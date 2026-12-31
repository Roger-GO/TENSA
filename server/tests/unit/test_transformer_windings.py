"""A two-winding transformer of a PSS/E file, both of whose windings may be off their nominal.

PSS/E has an ideal transformer at each winding with the impedance between them. The bus
admittance matrix of that circuit, worked out here from the file's own numbers, is what the
opened case has to have, whichever way the file gives the windings.
"""

from __future__ import annotations

import cmath
import math
from pathlib import Path

import numpy as np
import pytest

from tensa.engines.case_doc import CaseDocument
from tensa.engines.doc_raw import on_system_base, write_raw_document
from tensa.engines.open_file import read_case_file

Z = 0.004 + 0.08j
SHIFT = 12.0
KV = (115.0, 20.0)

RAW = """0, 100.0, 33, 0, 0, 60.0 / a transformer with both windings off their nominal


1,'A           ', 115.0,3,1,1,1,1.02,0.0,1.1,0.9,1.1,0.9
2,'B           ',  20.0,1,1,1,1,1.0,0.0,1.1,0.9,1.1,0.9
0 / END OF BUS DATA
2,'1 ',1,1,1,40.0,12.0,0,0,0,0,1,1
0 / END OF LOAD DATA
0 / END OF FIXED SHUNT DATA
1,'1 ',0,0,99,-99,1.02,0,100,0,1,0,0,1,1,100,200,0,1,1
0 / END OF GENERATOR DATA
0 / END OF BRANCH DATA
1,2,0,'1 ',{cw},{cz},1,0,0,2,'T',1,1,1.0
{r},{x},{size}
{w1},{n1},{shift},0,0,0,0,0,1.1,0.9,1.1,0.9,33,0,0,0
{w2},{n2}
0 / END OF TRANSFORMER DATA
Q
"""


def _of_file(t1: float, t2: float) -> np.ndarray:
    """The admittances seen from the two buses, of t1 : 1, the impedance, and 1 : t2."""
    first, y = t1 * cmath.exp(1j * math.radians(SHIFT)), 1 / Z
    return np.array(
        [
            [y / abs(first) ** 2, -y / (first.conjugate() * t2)],
            [-y / (first * t2), y / t2**2],
        ]
    )


def _of_case(document: CaseDocument) -> np.ndarray:
    (transformer,) = document.transformers
    buses = {bus.number: bus for bus in document.buses}
    scale, ratio = on_system_base(transformer, buses, document.base_mva or 100.0)
    y = 1 / (complex(transformer.r_pu or 0.0, transformer.x_pu or 0.0) * scale)
    tap = ratio * cmath.exp(1j * math.radians(transformer.shift_deg or 0.0))
    return np.array([[y / abs(tap) ** 2, -y / tap.conjugate()], [-y / tap, y]])


@pytest.mark.unit
@pytest.mark.parametrize(
    ("cw", "windings", "ratios"),
    [
        (1, (1.05, 0.0, 0.96, 0.0), (1.05, 0.96)),
        (2, (120.75, 0.0, 19.2, 0.0), (1.05, 0.96)),
        (3, (1.05, 0.0, 0.96, 21.0), (1.05, 0.96 * 21.0 / 20.0)),
        (1, (1.05, 0.0, 1.0, 0.0), (1.05, 1.0)),
    ],
)
@pytest.mark.parametrize(("cz", "size"), [(1, 100.0), (2, 40.0)])
def test_both_windings_of_a_file_are_in_the_case_and_in_what_is_written(
    tmp_path: Path,
    cw: int,
    windings: tuple[float, float, float, float],
    ratios: tuple[float, float],
    cz: int,
    size: float,
) -> None:
    w1, n1, w2, n2 = windings
    on_own = Z * size / 100.0
    path = tmp_path / "two.raw"
    path.write_text(
        RAW.format(
            cw=cw, cz=cz, r=on_own.real, x=on_own.imag, size=size, shift=SHIFT,
            w1=w1, n1=n1, w2=w2, n2=n2,
        ),
        encoding="utf8",
    )
    expected = _of_file(*ratios)

    opened = read_case_file(path).held.document
    np.testing.assert_allclose(_of_case(opened), expected, rtol=1e-9)

    again = tmp_path / "again.raw"
    write_raw_document(opened, again)
    np.testing.assert_allclose(_of_case(read_case_file(again).held.document), expected, rtol=1e-9)
    # Winding 2 stands at the voltage of its bus, where every program reads the same circuit.
    block = again.read_text(encoding="utf8").split("BEGIN TRANSFORMER DATA")[-1].splitlines()
    assert float(block[4].split(",")[0]) == pytest.approx(KV[1])


@pytest.mark.unit
def test_a_transformer_rated_off_the_voltages_of_its_buses_is_written_as_it_is(
    tmp_path: Path,
) -> None:
    path = tmp_path / "two.raw"
    path.write_text(
        RAW.format(cw=1, cz=1, r=Z.real, x=Z.imag, size=100.0, shift=SHIFT, w1=1.05, n1=0, w2=1, n2=0),
        encoding="utf8",
    )
    document = read_case_file(path).held.document
    rated = document.transformers[0].model_copy(update={"vn_from_kv": 110.0, "vn_to_kv": 21.0})
    document = document.model_copy(update={"transformers": [rated]})
    again = tmp_path / "again.raw"
    write_raw_document(document, again)
    np.testing.assert_allclose(
        _of_case(read_case_file(again).held.document), _of_case(document), rtol=1e-9
    )


@pytest.mark.unit
def test_a_matpower_branch_with_a_shift_and_no_ratio_is_a_phase_shifter(tmp_path: Path) -> None:
    path = tmp_path / "shift.m"
    path.write_text(
        """function mpc = shift
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
 1 3 0 0 0 0 1 1 0 115 1 1.1 0.9;
 2 1 40 10 0 0 1 1 0 115 1 1.1 0.9;
];
mpc.gen = [
 1 40 0 99 -99 1 100 1 200 0;
];
mpc.branch = [
 1 2 0.004 0.08 0.02 0 0 0 0 12 1 -360 360;
 1 2 0.004 0.08 0.02 0 0 0 0 0 1 -360 360;
];
""",
        encoding="utf8",
    )
    document = read_case_file(path).held.document
    assert [line.ckt for line in document.lines] == ["2"]
    (shifter,) = document.transformers
    assert (shifter.tap, shifter.shift_deg, shifter.b_pu) == (1.0, 12.0, 0.02)
    np.testing.assert_allclose(_of_case(document), _of_file(1.0, 1.0), rtol=1e-9)
