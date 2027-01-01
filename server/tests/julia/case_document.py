"""Read case files for the Julia tests, as a session does.

Each line of standard input is a JSON list of paths, a case file and the dynamic data files that
go with it. The answer is a line of JSON: the ``document`` and the ``rules`` that
``TensaSiennaCase.build_case`` takes, or the ``error``. ``cases.jl`` starts this and asks it.
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

from tensa.engines.language.plain import plain_document
from tensa.engines.open_file import read_case_file
from tensa.engines.sienna.case_builder import document_json, rules_json


def main() -> None:
    logging.disable(logging.CRITICAL)
    # ANDES prints while it reads, and only the answers go to Julia.
    answers, sys.stdout = sys.stdout, sys.stderr
    for line in sys.stdin:
        case, *others = (Path(name) for name in json.loads(line))
        try:
            document = plain_document(read_case_file(case, others or None).held.document)
            told = {"document": document_json(document), "rules": rules_json(document)}
        except Exception as exc:  # noqa: BLE001 - whatever is wrong is the answer
            told = {"error": f"{type(exc).__name__}: {exc}"}
        print(json.dumps(told), file=answers, flush=True)


if __name__ == "__main__":
    main()
