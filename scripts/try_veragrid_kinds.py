"""Find out which kinds of dynamic model VeraGrid runs, and why it does not run the others.

VeraGrid's reader has a list of the PSS/E models it takes (``PsseDynamicBinding``). Being on it is
no promise: some models it puts together have no steady state, or no solution when the network
is disturbed, and some it takes only as a load without its dynamics. This script puts each one in
the small network of ``server/tests/_dynamic_kinds.py`` and asks of it what the catalogue says by
naming an engine for a kind. The kinds that fail go to ``scripts/veragrid_not_run.json`` with the
reason, which ``scripts/make_catalogue.py`` reads: they get no VeraGrid in the catalogue, and the
reason is what a person is told. A reason that is there already stays as it is written.

    python scripts/try_veragrid_kinds.py [--jobs 2] [KIND ...]

It needs the environment VeraGrid is in and takes about half a minute a kind.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import multiprocessing
import sys
import threading
import time
from multiprocessing.pool import ThreadPool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOT_RUN = ROOT / "scripts" / "veragrid_not_run.json"
#: How long a kind is given, the compilation of its equations included.
LIMIT_S = 900


def attempt(kind: str) -> tuple[str, str | None, float]:
    """Why ``kind`` does not run, or None, and how long it took to find out."""
    sys.path[:0] = [str(ROOT / "server" / "src"), str(ROOT / "server")]
    from tests._dynamic_kinds import try_kind

    start = time.monotonic()
    # VeraGrid prints each step it has no solution for.
    with contextlib.redirect_stdout(io.StringIO()):
        try:
            reason = try_kind(kind)
        except Exception as exc:  # noqa: BLE001 - whatever ends a trial is why the kind does not run
            reason = f"{type(exc).__name__}: {exc}"
    return kind, reason, time.monotonic() - start


_own = threading.local()


def in_time(kind: str) -> tuple[str, str | None, float]:
    """``attempt`` in a process of this thread's own, which is ended when it takes too long."""
    if getattr(_own, "pool", None) is None:
        _own.pool = multiprocessing.get_context("spawn").Pool(1)
    try:
        answer: tuple[str, str | None, float] = _own.pool.apply_async(attempt, (kind,)).get(LIMIT_S)
        return answer
    except multiprocessing.TimeoutError:
        _own.pool.terminate()
        _own.pool = None
        return kind, f"VeraGrid does not finish a few seconds of it within {LIMIT_S // 60} minutes", LIMIT_S


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("kinds", nargs="*", help="the kinds to try; all VeraGrid reads without any")
    parser.add_argument("--jobs", type=int, default=2, help="how many are tried at once")
    args = parser.parse_args()
    sys.path[:0] = [str(ROOT / "server" / "src"), str(ROOT / "server")]
    from tests._dynamic_constants import KINDS

    reasons: dict[str, str] = (
        json.loads(NOT_RUN.read_text(encoding="utf-8")) if NOT_RUN.is_file() else {}
    )
    with ThreadPool(args.jobs) as threads:
        for kind, reason, took in threads.imap_unordered(in_time, args.kinds or KINDS):
            print(f"{kind}: {reason or 'runs'} ({took:.0f} s)", flush=True)
            if reason is None:
                reasons.pop(kind, None)
            else:
                reasons.setdefault(kind, reason)
            # After each one: a run of an hour that is stopped keeps what it found.
            text = json.dumps(dict(sorted(reasons.items())), indent=1) + "\n"
            NOT_RUN.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
