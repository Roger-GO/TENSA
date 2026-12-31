"""The dynamic data of a case document as PSS/E records, and the records read back into it."""

from __future__ import annotations

import itertools

import pytest

from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    DeviceRecord,
    GeneratorRecord,
    LineRecord,
)
from tensa.engines.language import kinds, references
from tensa.engines.language.psse import read_records, split_records, write_records


def _document(*devices: DeviceRecord) -> CaseDocument:
    return CaseDocument(
        name="three buses",
        base_mva=100.0,
        buses=[
            BusRecord(key=f"bus:{n}", number=n, vn_kv=20.0, type="ref" if n == 1 else "pv")
            for n in (1, 2, 3)
        ],
        lines=[
            LineRecord.model_validate(
                {"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "x_pu": 0.1}
            )
        ],
        generators=[
            GeneratorRecord(key="gen:1-1", bus=1, id="1", mbase_mva=200.0, r_source_pu=0.003),
            GeneratorRecord(key="gen:2-A", bus=2, id="A", mbase_mva=150.0),
        ],
        devices=list(devices),
    )


def _machine(unit: str = "gen:1-1", **more: object) -> DeviceRecord:
    return DeviceRecord.model_validate(
        {
            "key": f"{unit}/machine",
            "kind": "GENROU",
            "refs": {"bus": f"bus:{unit[4]}", "gen": unit},
            "params": {
                "M": 13.0, "D": 0.5, "xd": 1.8, "xq": 1.7, "xd1": 0.3, "xq1": 0.55, "xd2": 0.25,
                "xl": 0.2, "Td10": 8.0, "Td20": 0.03, "Tq10": 0.4, "Tq20": 0.05, "S10": 0.05, "S12": 0.3,
            },
            **more,
        }
    )  # fmt: skip


def _keys() -> object:
    count = itertools.count(1)
    return lambda kind, unit: f"{unit}/{kind.lower()}:{next(count)}"


def test_every_value_of_a_record_is_a_parameter_of_its_kind() -> None:
    for name, kind in kinds().items():
        for item in kind.get("psse") or ():
            param = item if isinstance(item, str) else next(iter(item.values()))
            assert param in kind["params"], (name, param)


def test_what_every_reference_names_exists() -> None:
    named = {kind["group"] for kind in kinds().values()} | set(kinds())
    labels = {"Region", "Owner", "COI2", "ACTopology"}
    for name in kinds():
        for param, item in references(name).items():
            assert item.get("to") in named | labels or "kind_in" in item, (name, param)


def test_the_inertia_constant_is_half_of_the_starting_time() -> None:
    (record,) = split_records(write_records(_document(_machine())).text)
    assert record[:3] == ["1", "GENROU", "1"]
    assert float(record[3 + 4]) == 6.5


def test_a_chain_of_controls_goes_to_the_unit_and_comes_back() -> None:
    machine = _machine("gen:2-A")
    exciter = DeviceRecord(
        key="gen:2-A/exciter", kind="SEXS", refs={"syn": machine.key},
        params={"TATB": 0.4, "TB": 5.0, "K": 20.0, "TE": 1.0, "EMIN": -99.0, "EMAX": 99.0},
    )  # fmt: skip
    stabiliser = DeviceRecord(
        key="gen:2-A/pss", kind="IEEEST", refs={"avr": exciter.key, "busr": "bus:3"},
        params={"MODE": 1, "T1": 0.1, "T2": 0.2, "KS": 5.0, "LSMAX": 0.1, "LSMIN": -0.1},
    )  # fmt: skip
    document = _document(stabiliser, exciter, machine)
    written = write_records(document)
    assert {tuple(item[:3]) for item in split_records(written.text)} == {
        ("2", "IEEEST", "A"),
        ("2", "SEXS", "A"),
        ("2", "GENROU", "A"),
    }
    read = read_records(written.text, document, _keys())  # type: ignore[arg-type]
    assert read.problems == []
    kept = {item.kind: item for item in read.devices}
    assert kept["GENROU"].params["M"] == 13.0
    assert kept["GENROU"].params["Sn"] == 150.0
    assert kept["SEXS"].refs == {"syn": kept["GENROU"].key}
    assert kept["IEEEST"].refs == {"avr": kept["SEXS"].key, "busr": "bus:3"}


def test_a_kind_andes_does_not_have_keeps_every_constant() -> None:
    names = [item for item in kinds()["PSS2A"]["psse"] if isinstance(item, str)]
    text = (
        "1 'GENROU' 1  8 .03 .4 .05 6.5 0 1.8 1.7 .3 .55 .25 .2 .05 .3 /\n"
        "1 'ESST3A' 1  .01 .2 -.2 8 1 5 1 200 0 10 -10 1 1 6.7 0 7.9 10 0 0 3.5 1 /\n"
        f"1 'PSS2A' 1  {' '.join(str(n + 1) for n in range(len(names)))} / a remark\n"
    )
    document = _document()
    read = read_records(text, document, _keys())  # type: ignore[arg-type]
    assert not [problem for problem in read.problems if "PSS2A" in problem]
    stabiliser = next(item for item in read.devices if item.kind == "PSS2A")
    assert [stabiliser.params[name] for name in names] == list(range(1, len(names) + 1))
    again = write_records(document.model_copy(update={"devices": read.devices}))
    assert split_records(again.text)[-1] == split_records(text)[-1]


def test_a_kind_no_record_exists_for_is_named_with_what_acts_on_it() -> None:
    converter = DeviceRecord(
        key="gen:1-1/converter", kind="REGCP1", refs={"bus": "bus:1", "gen": "gen:1-1"}
    )
    control = DeviceRecord(key="gen:1-1/control", kind="REECB1", refs={"reg": converter.key})
    written = write_records(_document(converter, control))
    assert written.text == ""
    assert written.left_out == {
        converter.key: "PSS/E has no record for REGCP1",
        control.key: "it acts on gen:1-1/converter, which is left out",
    }


def test_a_kind_the_reader_does_not_take_is_left_out_by_name() -> None:
    written = write_records(_document(_machine()), taken=lambda kind: kind != "GENROU")
    assert written.left_out == {"gen:1-1/machine": "GENROU is not read"}


def test_saturation_switched_off_is_written_as_zeros() -> None:
    machine = _machine()
    machine.params |= {"S10": 0.0, "S12": 1.0}
    (record,) = split_records(write_records(_document(machine)).text)
    assert record[-2:] == ["0", "0"]


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("9 'GENCLS' 1 3 0 /", "the case has no bus 9"),
        ("1 'NOTHING' 1 3 0 /", "TENSA does not know this record"),
        ("3 'GENCLS' 1 3 0 /", "there is no generator for it at 3"),
        ("1 'SEXS' 1 .1 10 100 .1 0 5 /", "there is no machine for it at 1"),
        ("1 'GENCLS' 1 3 /", "the record has 1 values and GENCLS has 2"),
    ],
)
def test_a_record_that_cannot_be_placed_is_said(text: str, said: str) -> None:
    read = read_records(text, _document(), _keys())  # type: ignore[arg-type]
    assert [problem for problem in read.problems if said in problem]


def test_a_record_of_several_lines_with_quotes_and_commas() -> None:
    text = "// a remark\n1,'GENCLS', '1 ',\n  3.0D0,\n 0 / the rest is a remark 5 6\n"
    assert split_records(text) == [["1", "GENCLS", "1", "3.0D0", "0"]]
    (machine,) = read_records(text, _document(), _keys()).devices  # type: ignore[arg-type]
    assert machine.params["M"] == 6.0


def test_constants_on_a_rating_the_record_cannot_give_are_converted_and_said() -> None:
    """The unit has 100 MVA in the ``.raw``; its machine is given on 200 and its turbine on 50."""
    from tensa.engines.language.psse import split_records

    machine = _machine()
    machine.params.update({"Sn": 200.0, "M": 6.0, "xd": 1.8})
    governor = DeviceRecord(
        key="gen:1-1/governor", kind="TGOV1", refs={"syn": machine.key},
        params={"Tn": 50.0, "R": 0.05, "VMAX": 1.0},
    )  # fmt: skip
    document = _document(machine, governor)
    document.generators[0].mbase_mva = 100.0
    written = write_records(document)
    genrou, tgov1 = split_records(written.text)
    assert float(genrou[3 + 4]) == pytest.approx(6.0)  # H of 3 s on 200 MVA
    assert float(genrou[3 + 6]) == pytest.approx(0.9)
    assert float(tgov1[3 + 0]) == pytest.approx(0.1)
    assert float(tgov1[3 + 2]) == pytest.approx(0.5)
    assert any(note.startswith("gen:1-1/machine: ") and "MVA base" in note for note in written.notes)
    assert any(note.startswith("gen:1-1/governor: ") and "MVA base" in note for note in written.notes)

    machine.params["Sn"], governor.params["Tn"] = 200.0, 0.0
    assert not [note for note in write_records(_document(machine, governor)).notes if "MVA base" in note]
