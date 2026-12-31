"""The compiled image of the Sienna engine's Julia modules, with a real Julia.

``tensa warm-cache --engine sienna`` compiles the modules so that a worker need not. What is
held here is that a worker takes them from the image where there is one, and that the answers are
those of the modules included from their files, to the last digit that means anything. Each way
runs in a process of its own, since a process has one Julia and it loads the modules once. The
second one compiles as it goes, which takes several minutes.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from tensa.engines.registry import engine_unavailable_reason
from tensa.engines.sienna import compiled, environment

pytestmark = [pytest.mark.integration, pytest.mark.sienna]

# The WSCC nine-bus case is none of the systems the image is made with. It has no cost data, so
# its units are given some.
_RUN = """
import dataclasses, json, sys, tempfile
from importlib.resources import files
from pathlib import Path

from tensa.engines.case_doc import validate_case_document
from tensa.engines.open_file import read_case_file
from tensa.engines.sienna.state import SiennaState

case = Path(str(files("tensa") / "examples" / "cases" / "wscc9.xlsx"))
told = read_case_file(case).held.document.model_dump(mode="json", by_alias=True)
for price, unit in enumerate(told["generators"], start=10):
    cost = {"kind": "polynomial", "coefficients": [0.01 * price, price, 0.0]}
    unit["op"] = {"p_min_mw": 0.0, "p_max_mw": 300.0, "cost": cost}
state = SiennaState(workspace=tempfile.mkdtemp(), session_id="compiled", owner_pid=None)
state.load_document(validate_case_document(told))
fault = {"kind": "bus_fault", "bus": told["buses"][6]["key"], "t_on": 0.2, "t_clear": 0.25}
answers = {
    "pflow": dataclasses.asdict(state.run_pflow()),
    "eig": dataclasses.asdict(state.run_eig()),
    "dispatch": dataclasses.asdict(state.run_dispatch("dc", duals=True)),
}
state.run_pflow()
state.go_through([{**fault, "r_pu": 0.0, "x_pu": 0.05}])
answers["tds"] = state.run_tds(tf=0.5, h=1 / 120)

import juliacall

homes = {
    name: str(juliacall.Main.seval(f"string(parentmodule({name}))"))
    for name in ("TensaSienna", "TensaSiennaCase", "TensaSiennaDyn", "TensaSiennaOps")
}
Path(sys.argv[1]).write_text(json.dumps({"homes": homes, "answers": answers}, default=str))
"""


def _answers(folder: Path, project: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setenv("TENSA_SIENNA_PROJECT", str(project))
    script, out = folder / "run.py", folder / f"{project.name}.answers.json"
    script.write_text(_RUN, encoding="utf-8")
    done = subprocess.run(
        [sys.executable, str(script), str(out)], capture_output=True, text=True, timeout=1500
    )
    assert done.returncode == 0, done.stderr[-3000:]
    told: dict[str, Any] = json.loads(out.read_text(encoding="utf-8"))
    return told


def _differences(one: Any, other: Any, at: str = "") -> list[str]:
    """Where two answers differ: a number by more than rounding, anything else at all."""
    if isinstance(one, dict) and isinstance(other, dict) and one.keys() == other.keys():
        return [said for key in one for said in _differences(one[key], other[key], f"{at}/{key}")]
    if isinstance(one, list) and isinstance(other, list) and len(one) == len(other):
        rows = enumerate(zip(one, other, strict=True))
        return [said for i, (a, b) in rows for said in _differences(a, b, f"{at}/{i}")]
    if isinstance(one, float) and isinstance(other, float):
        return [] if one == pytest.approx(other, rel=1e-7, abs=1e-7) else [f"{at}: {one} {other}"]
    return [] if one == other else [f"{at}: {one!r} {other!r}"]


def test_a_worker_uses_the_image_and_it_answers_what_the_files_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = environment.sienna_project()
    why = engine_unavailable_reason("sienna") or compiled.slow_reason(project)
    if why is not None:
        pytest.skip(why)
    quick = _answers(tmp_path, project, monkeypatch)
    assert quick["homes"] == {
        "TensaSienna": "TensaCompiledCase",
        "TensaSiennaCase": "TensaCompiledCase",
        "TensaSiennaDyn": "TensaCompiledDyn",
        "TensaSiennaOps": "TensaCompiledOps",
    }
    # The same project as one that was set up before the modules were compiled.
    plain = tmp_path / "plain"
    shutil.copytree(project, plain, ignore=shutil.ignore_patterns(compiled.STAMP))
    slow = _answers(tmp_path, plain, monkeypatch)
    assert set(slow["homes"].values()) == {"Main"}
    assert quick["answers"]["pflow"]["converged"]
    assert _differences(quick["answers"], slow["answers"]) == []
