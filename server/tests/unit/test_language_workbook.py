"""The TENSA workbook: what is written is read back the same, and a mistake is named by its cell."""

from __future__ import annotations

import math
import random
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment

from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    CaseSource,
    CostCurveRecord,
    DeviceRecord,
    DynamicRecord,
    GeneratorOp,
    GeneratorRecord,
    LineRecord,
    LoadRecord,
    ShuntRecord,
    TransformerRecord,
    ZipFractions,
)
from tensa.engines.language import kinds, kinds_in, workbook
from tensa.engines.language.workbook import (
    AnalysisReadiness,
    Problem,
    WorkbookError,
    is_tensa_workbook,
    read_workbook,
    write_workbook,
)
from tensa.engines.op_series import CaseSeries, SeriesProfile

# Texts a spreadsheet, XML or this module's own marks could turn into something else.
_TEXTS = (
    "North", "BUS 1   ", "  indented", "", " ", "7", "007", "1.05", "1e5", "-3", "1-2", "3/4",
    "2026-01-02", "=1+1", "=SUM(A1:A9)", "+x", "@home", "-", "'quoted", '"quoted"', '"', '""',
    "a; b", "a = 1; b", "[1, 2]", "[]", "{}", "{", "null", "none", "TRUE", "yes", "no", "nan",
    "inf", "#N/A", "#REF!", "_x0041_", "São João 北", "two\nlines", "tab\there", "cr\rhere",
    "bell\x07", "\ud800", "\U0001f50c", "(kept in Notes: 1)", "(no details)", "All loads", "*",
    "Key", "x" * 40_000, 'y"; ' * 12_000, "\U0001f50c" * 20_000, "see (this)", "true", "\xa0hard",
)
_NUMBERS = (
    0.0, -0.0, 1.0, 100.0, 0.1 + 0.2, 1 / 3, 1e-300, 1.7976931348623157e308, 5e-324, -273.15,
    math.pi, 1e22, 123456789012345678.0, float("inf"), float("-inf"),
)


class _Maker:
    """Random documents that use every kind and every field, with awkward values."""

    def __init__(self, seed: int, *, full: bool = False) -> None:
        self.rng = random.Random(seed)
        self.full = full

    def maybe(self, make: Callable[[], Any]) -> Any:
        return make() if self.full or self.rng.random() < 0.7 else None

    def text(self) -> str:
        return self.rng.choice(_TEXTS)

    def number(self) -> float:
        return self.rng.choice((*_NUMBERS, self.rng.uniform(-500, 500), self.rng.gauss(0, 1e-3)))

    def flag(self) -> bool:
        return self.rng.random() < 0.5

    def fields(self, names: str) -> dict[str, Any]:
        return {name: self.maybe(self.number) for name in names.split()}

    def shares(self) -> list[float]:
        a, b = self.rng.random(), self.rng.random()
        return [a, b, 1.0 - a - b]

    def more(self) -> dict[str, Any]:
        """Parameters with no field of their own: of the catalogue, and of nobody's."""
        names = self.rng.sample(("g1", "xs", "mystery", "my value", "Key", "Bus", "x (p.u.)", "u", '"q"'), 3)
        makers = (self.text, self.number, lambda: [1.5, 2.0], lambda: ["1", "b"], lambda: 3)
        return {name: self.rng.choice(makers)() for name in names} if self.full or self.flag() else {}

    def cost(self) -> CostCurveRecord:
        ends = {"startup_usd": self.maybe(self.number), "shutdown_usd": self.maybe(self.number)}
        if self.flag():
            count = self.rng.randint(1, 4)
            return CostCurveRecord(kind="polynomial", coefficients=[self.number() for _ in range(count)], **ends)
        rising = sorted({self.rng.uniform(0, 900) for _ in range(self.rng.randint(2, 6))})
        return CostCurveRecord(kind="piecewise", points=[[mw, self.number()] for mw in rising], **ends)

    def op(self) -> GeneratorOp:
        if not self.full and self.rng.random() < 0.2:
            return GeneratorOp()
        return GeneratorOp(
            **self.fields("ramp_up_mw_per_min ramp_down_mw_per_min min_up_h min_down_h initial_p_mw"),
            p_min_mw=self.maybe(lambda: self.rng.uniform(-50, 10)),
            p_max_mw=self.maybe(lambda: self.rng.uniform(10, 900)),
            cost=self.maybe(self.cost),
            initial_status=self.maybe(lambda: self.rng.choice(("on", "off"))),
        )

    def document(self, kind_names: list[str], *, buses: int = 7) -> CaseDocument:
        rng = self.rng
        numbers = rng.sample(range(-5, 99_999), buses)
        ends = lambda: rng.sample(numbers, 2)  # noqa: E731
        odd = [f"odd {i} {text[:50]}" for i, text in enumerate(_TEXTS)]
        bus_records = [
            BusRecord(
                key=str(numbers[(i + 1) % buses]) if i == 0 else odd[i] if i == 1 else f"bus:{n}", number=n,
                name=self.maybe(self.text), vn_kv=self.maybe(self.number),
                type=rng.choice(("pq", "pv", "ref", "isolated")), v_pu=self.maybe(self.number),
                angle_deg=self.maybe(self.number), v_max_pu=self.maybe(lambda: rng.uniform(1, 1.2)),
                v_min_pu=self.maybe(lambda: rng.uniform(0.8, 1)), area=self.maybe(lambda: rng.randint(-3, 10**12)),
                zone=self.maybe(lambda: rng.randint(0, 9)), owner=self.maybe(lambda: rng.randint(0, 9)), more=self.more(), area_slack=self.maybe(self.flag), in_service=self.flag(),
            )
            for i, n in enumerate(numbers)
        ]
        lines, transformers = [], []
        for i in range(6):
            a, b = ends()
            lines.append(LineRecord(
                key=f"branch:{a}-{b}-{i}", from_bus=a, to_bus=b, ckt=self.text(), in_service=self.flag(), name=self.maybe(self.text),
                **self.fields("r_pu x_pu b_pu rate_a_mva rate_b_mva rate_c_mva angle_min_deg angle_max_deg"), more=self.more(),
            ))
            transformers.append(TransformerRecord(
                key=f"branch:{b}-{a}-T{i}", from_bus=b, to_bus=a, ckt=self.text(), in_service=self.flag(), name=self.maybe(self.text),
                **self.fields("r_pu x_pu b_pu rate_mva vn_from_kv vn_to_kv tap shift_deg rate_a_mva rate_b_mva rate_c_mva angle_min_deg angle_max_deg"), more=self.more(),
            ))
        generators = [
            GeneratorRecord(
                key=f"gen:{i}" if i else "gen: odd; one", bus=rng.choice(numbers), id=self.text(), op=self.maybe(self.op),
                in_service=self.flag(), name=self.maybe(self.text), regulated_bus=self.maybe(lambda: rng.choice(numbers)), more=self.more(),
                **self.fields("p_mw q_mvar v_set_pu angle_set_deg q_min_mvar q_max_mvar mbase_mva r_source_pu x_source_pu x_subtransient_pu"),
                rated_power_factor=self.maybe(lambda: 1.0 - rng.random()),
            )
            for i in range(5)
        ]
        loads = [
            LoadRecord(
                key=("all loads", "load:7-1 (every 5 s)", " padded ", "load:4")[i], bus=rng.choice(numbers), id=self.text(),
                zip=self.maybe(lambda: ZipFractions(p=self.shares(), q=self.shares())), in_service=self.flag(), name=self.maybe(self.text),
                **self.fields("p_mw q_mvar"), more=self.more(),
            )
            for i in range(4)
        ]
        shunts = [
            ShuntRecord(key=f"shunt:{i}", bus=rng.choice(numbers), id=self.text(), in_service=self.flag(), name=self.maybe(self.text),
                        **self.fields("g_mw b_mvar"), more=self.more())
            for i in range(3)
        ]
        dynamics = []
        for i, vocabulary in enumerate(("psse", "andes", "sienna", "psse")):
            size = rng.randint(0, 4)
            params = {name: self.number() for name in rng.sample([t for t in _TEXTS if len(t) < 99], size)}
            dynamics.append(DynamicRecord(
                key=f"gen:1/role{i}", unit=rng.choice(generators).key, role=self.text(), model=self.text(),
                vocabulary=vocabulary, values=self.maybe(lambda n=size: [self.number() for _ in range(n)]),
                names=self.maybe(lambda n=size: [self.text() for _ in range(n)]),
                params=self.maybe(lambda p=params: p) if vocabulary == "psse" else params,
            ))
        keys = [r.key for part in (bus_records, lines, transformers, generators, loads, shunts, dynamics) for r in part]
        keys += [f"{kind}|{i}" for i, kind in enumerate(kind_names)]
        bus_keys = [bus.key for bus in bus_records]
        bus_keys += [f"{kind}|{i}" for i, kind in enumerate(kind_names) if kind == "Bus"]
        kind_of = {f"{kind}|{i}": {kind} for i, kind in enumerate(kind_names)}
        for part, its_kinds in (
            (bus_records, {"Bus"}), (lines, {"Line"}), (transformers, {"Line"}),
            (generators, {"PV", "Slack"}), (loads, {"PQ"}), (shunts, {"Shunt"}),
        ):
            kind_of |= {record.key: its_kinds for record in part}
        devices = [self.device(kind, f"{kind}|{i}", keys, bus_keys, kind_of) for i, kind in enumerate(kind_names)]
        profiles = [
            SeriesProfile(applies_to=name, resolution_s=rng.choice((3600.0, 0.1, 900.0, 1e20, 1 / 3)),
                          factors=[rng.choice((0.0, 1.0, rng.random(), 1e-9)) for _ in range(rng.randint(1, 30))])
            for name in rng.sample(["*", *(load.key for load in loads)], rng.randint(0, 5))
        ]
        return CaseDocument(
            name=self.text(), base_mva=self.maybe(lambda: rng.choice((100.0, 37.5, 1000.0))),
            freq_hz=self.maybe(lambda: rng.choice((50.0, 60.0, 16.7))),
            source=self.maybe(lambda: CaseSource(
                format=self.text(), files=[self.text() for _ in range(rng.randint(0, 3))],
                sha256=self.maybe(lambda: ["0" * 64, "12" * 32, "ab" * 32][: rng.randint(0, 3)]),
            )),
            buses=bus_records, lines=lines, transformers=transformers, generators=generators, loads=loads,
            shunts=shunts, dynamics=dynamics, devices=devices,
            series=self.maybe(lambda: CaseSeries(start=self.maybe(self.text), load=profiles)),
            events=[self.event(bus_records) for _ in range(rng.randint(0, 8))],
            notes=[self.text() for _ in range(rng.randint(0, 6))],
            ext={self.text(): self.anything(3) for _ in range(rng.randint(0, 4))},
        )

    def device(
        self, kind: str, key: str, keys: list[str], bus_keys: list[str], kind_of: dict[str, set[str]]
    ) -> DeviceRecord:
        rng, refs, params = self.rng, {}, {}
        for name, item in kinds()[kind]["params"].items():
            if not self.full and rng.random() < 0.3:
                continue
            if item["type"] == "reference":
                pool = bus_keys if item.get("to") and kinds_in(item["to"]) == ["Bus"] else keys
                if item.get("to") and kinds_in(item["to"]):
                    pool = [held for held in pool if kind_of.get(held, set()) & set(kinds_in(item["to"]))]
                if not pool:
                    continue
                refs[name] = rng.choice(pool) if rng.random() < 0.8 else rng.sample(pool, min(len(pool), rng.randint(0, 3)))
                continue
            natural: dict[str, Callable[[], Any]] = {
                "number": self.number, "flag": lambda: rng.randint(0, 1), "text": self.text,
                "list": lambda: rng.choice((
                    [self.number() for _ in range(rng.randint(0, 4))], [self.text() for _ in range(rng.randint(1, 4))],
                )),
            }
            strange = (self.text, self.number, lambda: 10**17 + 1, natural["list"])
            params[name] = natural[item["type"]]() if rng.random() < 0.85 else rng.choice(strange)()
        if rng.random() < 0.5:
            refs |= {name: rng.choice(keys) for name in rng.sample(("GEN", "other bus", "gen (x)", "own_ref", '"q"'), 2)}
            params |= {
                name: rng.choice((self.text, self.number, lambda: [1.5, 2.0], lambda: ["1", "b"], lambda: 3))()
                for name in rng.sample(("XD", "xd (p.u.)", "my value", "Key", "name", "u", "gen", "Constant 1", "Vn2"), 4)
            }
        values = None
        if not kinds()[kind]["params"] or rng.random() < 0.1:
            values = self.maybe(lambda: [rng.choice((self.text, self.number))() for _ in range(rng.randint(0, 9))])
        return DeviceRecord(key=key, kind=kind, name=self.maybe(self.text), refs=refs, params=params,
                            values=values, in_service=self.flag())

    def anything(self, depth: int) -> Any:
        rng = self.rng
        if depth and rng.random() < 0.5:
            if self.flag():
                return [self.anything(depth - 1) for _ in range(rng.randint(0, 3))]
            return {self.text(): self.anything(depth - 1) for _ in range(rng.randint(0, 3))}
        return rng.choice((self.text, self.number, self.flag, lambda: None, lambda: rng.randint(-9, 10**18)))()

    def event(self, buses: list[BusRecord]) -> dict[str, Any]:
        rng = self.rng
        event: dict[str, Any] = {}
        for name in ("kind", "target", "t", "t_on", "t_clear", "r_pu", "x_pu", "p_mw", "q_mvar", "signal", "param",
                     "value", "method", "remark", "T", "Kind", "time (s)", "with; semicolon", "Remark", " x ", ""):
            if rng.random() < 0.4:
                event[name] = self.anything(2)
        if self.flag():
            event["bus"] = rng.choice((rng.choice(buses).key, 7, None, 1.5, True))
        return event


def _round(document: CaseDocument, path: Path) -> CaseDocument:
    before = document.model_copy(deep=True)
    write_workbook(document, path)
    assert document == before, "writing changed the document"
    return read_workbook(path)


def _assert_same(got: CaseDocument, want: CaseDocument) -> None:
    for name in CaseDocument.model_fields:
        left, right = getattr(got, name), getattr(want, name)
        if isinstance(right, list):
            assert len(left) == len(right), name
            for a, b in zip(left, right, strict=True):
                assert a == b, name
        assert left == right, name
    assert got == want


@pytest.mark.parametrize("seed", range(24))
def test_a_generated_document_comes_back_the_same(seed: int, tmp_path: Path) -> None:
    maker = _Maker(seed, full=seed % 4 == 0)
    names = [maker.rng.choice(list(kinds())) for _ in range(12)] * 2
    maker.rng.shuffle(names)
    document = maker.document(names)
    path = tmp_path / "case.xlsx"
    _assert_same(_round(document, path), document)
    _assert_same(_round(read_workbook(path), path), document)


@pytest.mark.parametrize("seed", (101, 102))
def test_every_kind_and_every_field_comes_back(seed: int, tmp_path: Path) -> None:
    maker = _Maker(seed, full=True)
    document = maker.document(list(kinds()))
    for part in ("buses", "lines", "transformers", "generators", "loads", "shunts"):
        for name in type(getattr(document, part)[0]).model_fields:
            assert any(getattr(record, name) is not None for record in getattr(document, part)), (part, name)
    path = tmp_path / "all.xlsx"
    _assert_same(_round(document, path), document)
    titles = load_workbook(path, read_only=True).sheetnames
    assert set(kinds()) <= set(titles)


def test_every_field_of_every_record_has_a_label() -> None:
    labelled: dict[str, set[str]] = {}
    for sheet, name, _, _ in workbook._LABELS:
        labelled.setdefault(sheet, set()).add(name.partition(".")[0])
    for sheet, model in workbook._MODELS.items():
        extra = {"key"} if sheet == "Generator costs" else set()
        assert labelled[sheet] == (set(model.model_fields) - {"op", "more"}) | extra, sheet
        headers = [column.header for column in workbook._record_columns()[sheet]]
        assert len({header.casefold() for header in headers}) == len(headers)


def test_no_two_sheets_have_one_name() -> None:
    names = (*workbook._NETWORK, *workbook._OTHER_SHEETS, *kinds())
    assert len({workbook._folded(name) for name in names}) == len(names)
    assert all(len(name) <= 31 for name in names)


def test_every_header_of_every_kind_is_found_again() -> None:
    for kind in kinds():
        assert kinds()[kind]["group"] in workbook._GROUPS
        for column in workbook._device_columns(kind):
            assert [c.place for c in workbook._device_header(kind, column.header)] == [column.place]


def _small() -> CaseDocument:
    """Two parallel lines, a phase shifter, one element out of service, on 37.5 MVA."""
    return CaseDocument(
        name="small", base_mva=37.5, freq_hz=50.0,
        buses=[
            BusRecord(key="bus:1", number=1, name="Alder", vn_kv=138.0, type="ref", v_pu=1.04),
            BusRecord(key="bus:20", number=20, vn_kv=69.0, type="pq", v_max_pu=1.1, v_min_pu=0.9),
        ],
        lines=[
            LineRecord(key="branch:1-20-1", from_bus=1, to_bus=20, ckt="1", r_pu=0.01, x_pu=0.1),
            LineRecord(key="branch:1-20-B2", from_bus=1, to_bus=20, ckt="B2", x_pu=0.1, in_service=False),
        ],
        transformers=[TransformerRecord(key="branch:1-20-T1", from_bus=1, to_bus=20, ckt="T1", x_pu=0.05,
                                        rate_mva=60.0, tap=0.98, shift_deg=-30.0)],
        generators=[
            GeneratorRecord(key="gen:1-1", bus=1, id="1", p_mw=20.0, op=GeneratorOp(
                p_min_mw=5.0, p_max_mw=30.0,
                cost=CostCurveRecord(kind="polynomial", coefficients=[0.11, 5.0, 150.0]))),
            GeneratorRecord(key="gen:1-2", bus=1, id="2", op=GeneratorOp(
                cost=CostCurveRecord(kind="piecewise", points=[[0.0, 0.0], [100.0, 2500.5]], startup_usd=10.0))),
            GeneratorRecord(key="gen:1-3", bus=1, id="3"),
        ],
        loads=[LoadRecord(key="load:20-1", bus=20, id="1", p_mw=18.5, zip=ZipFractions(p=[0.3, 0.3, 0.4], q=[0.0, 0.0, 1.0]))],
        devices=[
            DeviceRecord(key="gen:1-1/machine", kind="GENROU", name="G1", refs={"bus": "bus:1", "gen": "gen:1-1"},
                         params={"M": 6.4, "xd": 1.8}),
            DeviceRecord(key="gen:1-1/exciter", kind="AC11C", values=[0.02, "A", 7.0]),
        ],
        series=CaseSeries(start="2026-01-01T00:00:00", load=[
            SeriesProfile(applies_to="*", resolution_s=3600.0, factors=[1.0, 0.9, 0.8]),
            SeriesProfile(applies_to="load:20-1", resolution_s=900.0, factors=[1.0]),
        ]),
        events=[{"kind": "bus_fault", "bus": "bus:20", "t_on": 1.0, "t_clear": 1.1}],
        notes=["The case has no area."],
    )


def _cells(path: Path, sheet: str) -> list[dict[str, Any]]:
    rows = list(load_workbook(path)[sheet].iter_rows(values_only=True))
    return [dict(zip(rows[0], row, strict=True)) for row in rows[1:]]


def test_the_sheets_read_as_the_design_says(tmp_path: Path) -> None:
    path = tmp_path / "small.xlsx"
    write_workbook(_small(), path)
    book = load_workbook(path)
    assert book.sheetnames == [
        "Read me", "System", "Buses", "Lines", "Transformers", "Generators", "Loads", "Shunts", "Generator costs",
        "GENROU", "AC11C", "Load profiles", "Events", "Analyses", "Notes",
    ]
    assert book["Buses"].freeze_panes == "B2" and book["Buses"].auto_filter.ref == "A1:N3"
    first, second = _cells(path, "Buses")
    assert first["Base voltage (kV)"] == 138 and first["In service"] == "yes"
    assert second["Name"] is None and second["Voltage magnitude (p.u.)"] is None
    lines = _cells(path, "Lines")
    assert lines[0]["From bus"] == 1 and lines[1]["Circuit"] == "B2" and lines[1]["In service"] == "no"
    costs = _cells(path, "Generator costs")
    assert [row["Cost values"] for row in costs] == ["0.11; 5; 150", "0, 0; 100, 2500.5", None]
    machine = _cells(path, "GENROU")[0]
    assert machine["Connected to: bus"] == 1 and machine["Connected to: gen"] == "gen:1-1"
    assert machine["xd (p.u., machine base)"] == 1.8 and machine["xq (p.u., machine base)"] is None
    assert [_cells(path, "AC11C")[0][f"Constant {i}"] for i in (1, 2, 3)] == [0.02, "A", 7]
    profiles = _cells(path, "Load profiles")
    assert [row["All loads (every 3600 s)"] for row in profiles] == [1, 0.9, 0.8]
    assert [row["load:20-1 (every 900 s)"] for row in profiles] == [1, None, None]
    assert _cells(path, "Events")[0]["Bus"] == 20
    comment = book["Buses"]["D1"].comment.text
    assert "The base voltage, in kV." in comment
    assert all(cell.comment for sheet in ("Buses", "GENROU", "Events") for cell in book[sheet][1])


def test_an_analysis_that_waits_for_data_marks_the_empty_cells(tmp_path: Path) -> None:
    path = tmp_path / "need.xlsx"
    document = _small()
    write_workbook(document, path, readiness=[
        AnalysisReadiness("Power flow", True, "", None, None),
        AnalysisReadiness("Short circuit", False, "The machines have no reactance.", "Generators", "x_subtransient_pu"),
        AnalysisReadiness("Time domain", False, "No machine has q-axis data.", "GENROU", "xq"),
        AnalysisReadiness("Unit commitment", False, "No motor.", "Motor5", "Sn (MVA)"),
        AnalysisReadiness("Strange", False, "Unknown place.", "Nowhere", "Nothing"),
    ])
    book = load_workbook(path)
    column = next(c for c in book["Generators"][1] if c.value == "Subtransient reactance (p.u.)")
    assert "Short circuit" in column.comment.text
    colours = {book["Generators"].cell(row=row, column=column.column).fill.start_color.rgb for row in (2, 3, 4)}
    assert colours == {"00FFE699"}
    assert book["Generators"]["D2"].fill.fill_type is None
    assert "Motor5" in book.sheetnames
    rows = _cells(path, "Analyses")
    assert rows[1] == {"Analysis": "Short circuit", "Ready": "no", "What is missing or assumed": "The machines have no reactance.",
                       "Sheet": "Generators", "Column": "x_subtransient_pu"}
    assert read_workbook(path) == document


def test_an_analysis_can_wait_for_profiles_costs_events_and_properties(tmp_path: Path) -> None:
    path = tmp_path / "need.xlsx"
    document = CaseDocument(name="bare", buses=[BusRecord(key="bus:1", number=1, type="ref")],
                            generators=[GeneratorRecord(key="gen:1-1", bus=1, id="1")])
    write_workbook(document, path, readiness=[
        AnalysisReadiness(sheet, False, "Missing.", sheet, column)
        for sheet, column in (("System", "Base power"), ("Generator costs", "Cost curve"), ("Load profiles", None),
                              ("Events", "Start (s)"), ("Dynamic models", "Values"), ("Notes", None))
    ])
    book = load_workbook(path)
    assert book["Generator costs"]["A2"].value == "gen:1-1"
    assert book["System"]["B4"].fill.start_color.rgb == "00FFE699"
    assert book["Load profiles"]["B1"].value == "All loads (every 3600 s)"
    assert read_workbook(path) == document


def _edit(path: Path, change: Callable[[Any], None]) -> None:
    book = load_workbook(path)
    change(book)
    book.save(path)


def _column(sheet: Any, header: str) -> int:
    return next(cell.column for cell in sheet[1] if cell.value == header)


def test_columns_in_any_order_blank_rows_and_missing_sheets_are_read(tmp_path: Path) -> None:
    path = tmp_path / "edited.xlsx"
    document = _small()
    write_workbook(document, path)

    def change(book: Any) -> None:
        buses = book["Buses"]
        rows = list(buses.iter_rows(values_only=True))
        order = random.Random(4).sample(range(len(rows[0])), len(rows[0]))
        buses.delete_rows(1, 10)
        for index, row in ((1, rows[0]), (4, rows[1]), (9, rows[2])):
            for column, at in enumerate(order, 1):
                value = row[at]
                if index == 1 and isinstance(value, str):
                    value = value.upper().replace(" ", "").replace("(P.U.)", "(pu)").replace("KEY", " key ")
                buses.cell(row=index, column=column, value=value)
        for title in ("Shunts", "Read me", "Analyses", "Events"):
            del book[title]
        book["Lines"]["F2"] = "0.01"  # a number typed as text
        machine = book["GENROU"]
        machine.cell(row=1, column=_column(machine, "Connected to: gen"), value="gen")
        machine.cell(row=1, column=_column(machine, "In service"), value="u")
        machine.cell(row=2, column=_column(machine, "u"), value=1)

    _edit(path, change)
    document.events = []
    assert read_workbook(path) == document


def test_a_row_added_by_hand_is_read_with_only_what_was_given(tmp_path: Path) -> None:
    path = tmp_path / "added.xlsx"
    write_workbook(_small(), path)

    def change(book: Any) -> None:
        book["Buses"].append(["bus:3", 3, None, None, "Slack"])
        book["Loads"].append(["load:3-1", 3, 1, None, "12.5"])
        book["TGOV1"] if "TGOV1" in book.sheetnames else book.create_sheet("tgov1").append(["Key", "syn", "r"])
        book["tgov1"].append(["gen:1-1/governor", "gen:1-1/machine", 0.05])
        book["Load profiles"].cell(row=1, column=3, value="load:20-1 (every 15 min)")

    _edit(path, change)
    document = read_workbook(path)
    assert document.buses[2] == BusRecord(key="bus:3", number=3, type="ref")
    assert document.loads[1] == LoadRecord(key="load:3-1", bus=3, id="1", p_mw=12.5)
    assert document.devices[-1] == DeviceRecord(
        key="gen:1-1/governor", kind="TGOV1", refs={"syn": "gen:1-1/machine"}, params={"R": 0.05})
    assert document.series is not None and document.series.load[1].resolution_s == 900.0


def test_two_parameters_that_differ_by_case_are_told_apart(tmp_path: Path) -> None:
    path = tmp_path / "case.xlsx"
    document = CaseDocument(name="c", devices=[
        DeviceRecord(key="a", kind="HYGOV", params={"R": 0.05, "r": 0.3}),
        DeviceRecord(key="b", kind="AC8B", params={"kD": 1.0, "KD": 2.0}),
    ])
    assert _round(document, path) == document

    def change(book: Any) -> None:
        sheet = book["AC8B"]
        sheet.cell(row=1, column=_column(sheet, "kD (p.u. s)"), value="Kd")

    _edit(path, change)
    with pytest.raises(WorkbookError) as caught:
        read_workbook(path)
    [problem] = caught.value.problems
    assert problem.sheet == "AC8B" and problem.column == "Kd" and "kD (p.u. s) or KD (p.u.)" in problem.right


def test_what_tensa_does_not_know_is_kept_said_once_and_written_back(tmp_path: Path) -> None:
    from datetime import datetime, time, timedelta

    path = tmp_path / "own.xlsx"
    document = _small()
    write_workbook(document, path)

    def change(book: Any) -> None:
        buses = book["Buses"]
        column = buses.max_column + 1
        buses.cell(row=1, column=column, value="Utility")
        buses.cell(row=3, column=column, value="Company B")
        buses.cell(row=2, column=column + 1, value=5)
        buses.cell(row=1, column=column + 2, value="Twice kV")
        buses.cell(row=2, column=column + 2, value="=D2*2")
        book["System"].append(["Author", "R. Smith"])
        sheet = book.create_sheet("My sums")
        for address, value in {"A1": "Total", "B1": "=SUM(B2:B9)", "C4": 1.5, "D5": True, "E6": datetime(2026, 3, 1, 12),
                               "F7": time(6, 30), "G8": timedelta(hours=30), "H9": "#N/A"}.items():
            sheet[address] = value
        book["Loads"]["D2"].comment = Comment("Measured in May", "someone")

    _edit(path, change)
    read = read_workbook(path)
    assert read.ext["workbook"] == {
        "sheets": {"My sums": {
            "A1": "Total", "B1": {"formula": "=SUM(B2:B9)"}, "C4": 1.5, "D5": True, "E6": {"date": "2026-03-01T12:00:00"},
            "F7": {"time": "06:30:00"}, "G8": {"duration_s": 108000.0}, "H9": {"error": "#N/A"},
        }},
        "columns": {"Buses": {"Utility": {"bus:20": "Company B"}, "Column P": {"bus:1": 5},
                              "Twice kV": {"bus:1": {"formula": "=D2*2"}}}},
        "properties": {"Author": "R. Smith"},
    }
    said = read.notes[1:]
    assert len(said) == 6
    for words in ("My sums", "Utility", "Column P", "Twice kV", "Author", "Measured in May"):
        assert sum(words in note for note in said) == 1
    again = _round(read, path)
    assert again == read
    book = load_workbook(path)
    assert book["My sums"]["C4"].value == 1.5 and "Utility" in [cell.value for cell in book["Buses"][1]]
    assert book["My sums"]["B1"].value == "=SUM(B2:B9)"


@pytest.mark.parametrize("held", [
    5, {}, None, {"sheets": {}}, {"sheets": {"Buses": {"A1": 1}, "x" * 40: {"A1": 1}, "Ok": {"A1": 1}, "ok": {"A1": 2}}},
    {"sheets": {"Keys": {"A1": "Key"}, "Empty": {}, "Bad": {"A1": [1]}, "Far": {"XFE1": 1}, "Null": {"A1": None}}},
    {"columns": {"Buses": {"Name": {"bus:1": 1}, "Mine": {"bus:1": 1}, "Gone": {"bus:9": 1}}, "Nowhere": {"x": {}}}},
    {"columns": {"Buses": {"Empty": {}}, "Shunts": {}, "GENROU": {"xd (p.u.)": {}, "Remark": {"gen:1-1/machine": "=1"}}}},
    {"columns": {"Generator costs": {"Contract": {"gen:1-3": "long"}}, "TGOV1": {"Later": {}}}},
    {"properties": {"Name": 1, "Author": {"date": "2026-01-01"}, "Rev": 3, "": 1}, "other": [1]},
    {"sheets": {"S": {"A1": {"formula": "=A2:A3*2", "range": "A1:A2"}, "B1": {"date": "2026-01-01T00:00:00"},
                      "C1": {"time": "00:00:00"}, "D1": {"duration_s": 5}, "E1": float("inf"), "F1": ""}}},
])
def test_any_content_of_ext_workbook_comes_back(held: Any, tmp_path: Path) -> None:
    document = _small()
    document.ext = {"workbook": held, "andes": {"a": [1, None]}}
    assert _round(document, tmp_path / "ext.xlsx") == document


def _problems(path: Path) -> list[Problem]:
    with pytest.raises(WorkbookError) as caught:
        read_workbook(path)
    return caught.value.problems


def test_every_kind_of_mistake_is_reported_at_once_with_its_place(tmp_path: Path) -> None:
    path = tmp_path / "wrong.xlsx"
    write_workbook(_small(), path)

    def change(book: Any) -> None:
        book["Lines"]["C3"] = 99  # unknown bus
        book["Lines"]["G1"] = "Reactance (ohm)"  # wrong unit
        book["Loads"]["E2"] = "eighteen"  # text for a number
        book["Loads"]["G2"] = "0.5; 0.6; 0.4"
        book["Transformers"]["A2"] = "branch:1-20-1"  # duplicate key
        book["AC11C"].title = "GENRUO"  # unknown kind
        book["GENROU"]["C2"] = 98
        book["GENROU"]["D2"] = "gen:9-9"
        book["Generators"].delete_cols(3)  # missing required column
        book["Buses"]["E2"] = "swing"
        book["Buses"]["N3"] = "perhaps"
        book["Buses"]["I3"] = 1.3
        book["Generator costs"]["I3"] = "0, 0; 100"
        book["Generator costs"]["A4"] = "gen:7-7"
        book["Load profiles"]["B3"] = -1
        book["Events"]["D2"] = "soon"
        book["System"]["B4"] = "ten"

    _edit(path, change)
    found = {(p.sheet, p.row, p.column) for p in _problems(path)}
    assert found == {
        ("Lines", 3, "To bus"), ("Lines", 1, "Reactance (ohm)"), ("Loads", 2, "Active power (MW)"),
        ("Loads", 2, "Active power shares (Z; I; P)"), ("Transformers", 2, "Key"), ("GENRUO", None, None),
        ("GENROU", 2, "Connected to: bus"), ("GENROU", 2, "Connected to: gen"), ("Generators", 1, "ID"),
        ("Buses", 2, "Type"), ("Buses", 3, "In service"), ("Buses", 3, "Lower voltage limit (p.u.)"),
        ("Generator costs", 3, "Cost values"), ("Generator costs", 4, "Key"),
        ("Load profiles", 3, "All loads (every 3600 s)"), ("Events", 2, "Time (s)"), ("System", 4, "Value"),
    }
    said = {(p.sheet, p.row, p.column): f"{p.wrong} | {p.right}" for p in _problems(path)}
    assert "ohm" in said["Lines", 1, "Reactance (ohm)"] and "p.u." in said["Lines", 1, "Reactance (ohm)"]
    assert "no bus 99" in said["Lines", 3, "To bus"]
    assert "eighteen" in said["Loads", 2, "Active power (MW)"]
    assert "row 2 of the sheet Lines" in said["Transformers", 2, "Key"]
    assert "GENROU" in said["GENRUO", None, None]


@pytest.mark.parametrize(("sheet", "cell", "value", "words"), [
    ("Buses", "B3", 1, "already that of row 2"),
    ("Buses", "B3", 20.5, "whole number"),
    ("Buses", "A3", None, "empty"),
    ("Buses", "C1", "Key", "same column as Key"),
    ("Buses", "C1", "Name (kV)", "no unit"),
    ("Lines", "F2", "0,01", "not a number"),
    ("Lines", "F2", True, "not a number"),
    ("Lines", "D2", "2026-05-01", None),
    ("Lines", "F2", "=1/0", "no result"),
    ("Lines", "F2", "#REF!", "#REF!"),
    ("Loads", "H2", None, "only one of the two"),
    ("Generator costs", "H2", None, "not what curve"),
    ("Generator costs", "I2", "0,11; 5", "coefficients"),
    ("Generator costs", "B2", 31, "above the upper limit"),
    ("AC11C", "D2", None, "later constant"),
    ("GENROU", "D2", "gen:1-9", "no element"),
    ("Load profiles", "B1", "All loads", "how long a step is"),
    ("Load profiles", "B1", "load:9-9 (every 1 h)", "no load"),
    ("Load profiles", "B3", None, "step is missing"),
    ("Events", "B2", 5, "no bus 5"),
    ("System", "B2", 99, "newer TENSA"),
    ("System", "A4", "Base power (kVA)", "not MVA"),
    ("System", "B3", None, "Name is not given"),
    ("Buses", "C2", "(kept in Notes: 4)", "no value 4"),
])
def test_one_mistake_is_one_problem(sheet: str, cell: str, value: Any, words: str | None, tmp_path: Path) -> None:
    path = tmp_path / "one.xlsx"
    write_workbook(_small(), path)

    def change(book: Any) -> None:
        if sheet == "Events":
            column = _column(book[sheet], "Bus")
            book[sheet].cell(row=2, column=column, value=value)
        else:
            book[sheet][cell] = value

    _edit(path, change)
    if words is None:
        assert read_workbook(path).lines[0].ckt == value
        return
    problems = [p for p in _problems(path) if "no bus 20" not in p.wrong and "no bus bus:20" not in p.wrong]
    assert len(problems) == 1, [str(p) for p in problems]
    assert words in str(problems[0])


def test_a_date_made_of_a_text_is_refused(tmp_path: Path) -> None:
    from datetime import datetime

    path = tmp_path / "date.xlsx"
    write_workbook(_small(), path)
    _edit(path, lambda book: book["Lines"].cell(row=2, column=4, value=datetime(2026, 1, 2)))
    [problem] = _problems(path)
    assert problem.column == "Circuit" and "date" in problem.wrong


def test_a_document_that_could_not_be_opened_again_is_not_written(tmp_path: Path) -> None:
    path = tmp_path / "kept.xlsx"
    write_workbook(_small(), path)
    before = path.read_bytes()
    broken = _small()
    broken.lines[0].to_bus = 5
    broken.devices.append(DeviceRecord(key="gen:1-1", kind="Loads"))
    broken.events.append({"kind": "x", "made of": {1, 2}})
    with pytest.raises(WorkbookError) as caught:
        write_workbook(broken, path)
    assert {(p.sheet, p.row) for p in caught.value.problems} == {("Lines", 2), ("kind Loads", 2), ("Events", 3)}
    assert path.read_bytes() == before
    assert [item.name for item in tmp_path.iterdir()] == ["kept.xlsx"]


def test_a_table_longer_than_a_sheet_goes_on_in_another(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(workbook, "_ROW_LIMIT", 6)
    monkeypatch.setattr(workbook, "_COLUMN_LIMIT", 20)
    loads = [LoadRecord(key=f"load:{n}-1", bus=n, id="1") for n in range(1, 31)]
    document = CaseDocument(
        name="long", buses=[BusRecord(key=f"bus:{n}", number=n, type="pq") for n in range(1, 31)], loads=loads,
        series=CaseSeries(load=[SeriesProfile(applies_to=load.key, resolution_s=60.0, factors=[i / 7 for i in range(n % 13 + 1)])
                                for n, load in enumerate(loads)]),
        notes=[f"note {n}" for n in range(12)],
    )
    path = tmp_path / "long.xlsx"
    assert _round(document, path) == document
    titles = load_workbook(path).sheetnames
    assert "Buses, part 6" in titles and "Load profiles, part 6" in titles


def test_no_number_cell_holds_what_a_spreadsheet_would_change(tmp_path: Path) -> None:
    """A spreadsheet holds a number as a double and takes the smallest ones for zero, so such a
    number stands in ``Notes`` and survives a save by the spreadsheet program."""
    path = tmp_path / "numbers.xlsx"
    document = CaseDocument(
        name="n", buses=[BusRecord(key="bus:a", number=10**17 + 1, type="pq", v_pu=5e-324, vn_kv=0.1 + 0.2)],
        events=[{"value": 2**60 + 1, "note": 7}],
    )
    assert _round(document, path) == document
    [bus] = _cells(path, "Buses")
    assert bus["Number"] == "(kept in Notes: 1)" and bus["Voltage magnitude (p.u.)"] == "(kept in Notes: 2)"
    assert bus["Base voltage (kV)"] == 0.1 + 0.2


def test_only_a_tensa_workbook_is_one(tmp_path: Path) -> None:
    ours = tmp_path / "ours.xlsx"
    write_workbook(CaseDocument(name="x"), ours)
    andes = tmp_path / "andes.xlsx"
    book = Workbook()
    book.active.title = "Bus"
    book["Bus"].append(["uid", "idx", "u", "name", "Vn"])
    book["Bus"].append([0, 1, 1, "Bus 1", 138])
    book.save(andes)
    other = tmp_path / "other.xlsx"
    book.create_sheet("System").append(["Name", "x"])
    book.save(other)
    text = tmp_path / "text.xlsx"
    text.write_text("Form", encoding="utf-8")
    assert is_tensa_workbook(ours)
    for path in (andes, other, text, tmp_path, tmp_path / "absent.xlsx"):
        assert not is_tensa_workbook(path)
    for path in (andes, text):
        with pytest.raises(WorkbookError):
            read_workbook(path)


def test_an_empty_system_has_the_sheets_to_fill_in(tmp_path: Path) -> None:
    path = tmp_path / "empty.xlsx"
    document = CaseDocument(name="new")
    assert _round(document, path) == document
    assert load_workbook(path).sheetnames == [
        "Read me", "System", "Buses", "Lines", "Transformers", "Generators", "Loads", "Shunts", "Analyses"]


def test_a_dynamic_model_may_be_listed_and_be_a_device(tmp_path: Path) -> None:
    document = _small()
    document.dynamics = [DynamicRecord(key="gen:1-1/machine", unit="gen:1-1", role="machine", model="GENROU")]
    assert _round(document, tmp_path / "both.xlsx") == document


def test_a_result_of_a_formula_is_read_and_said(tmp_path: Path) -> None:
    """A spreadsheet program stores a formula's result beside it; openpyxl cannot, so the file is
    made by hand."""
    import zipfile

    path, made = tmp_path / "plain.xlsx", tmp_path / "formula.xlsx"
    write_workbook(_small(), path)
    with zipfile.ZipFile(path) as source, zipfile.ZipFile(made, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name == "xl/worksheets/sheet7.xml":
                assert b"<v>18.5</v>" in data
                data = data.replace(b"<v>18.5</v>", b"<f>2*9.25</f><v>18.5</v>")
            target.writestr(name, data)
    read = read_workbook(made)
    assert read.loads[0].p_mw == 18.5
    assert read.notes[1:] == ["Sheet Loads, column Active power (MW): 1 formula read as the value the file held for it."]
