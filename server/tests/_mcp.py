"""An MCP client for tests: the real ``tensa mcp`` over its standard input and output."""

from __future__ import annotations

import json
import queue
import subprocess
import sys
import threading
from pathlib import Path
from types import TracebackType
from typing import Any


class McpProgram:
    """``tensa mcp`` with the handshake made, and its tools called as a client calls them."""

    def __init__(self, base: str, log: Path) -> None:
        self._log = log
        with log.open("w", encoding="utf-8") as stderr:
            self._program = subprocess.Popen(
                [sys.executable, "-m", "tensa", "mcp", "--url", base],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr,
                text=True, encoding="utf-8",
            )
        self._lines: queue.Queue[str] = queue.Queue()
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()
        self._asked = 0
        self._ask("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"},
        })
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _read(self) -> None:
        assert self._program.stdout is not None
        for line in self._program.stdout:
            self._lines.put(line)

    def _send(self, message: dict[str, Any]) -> None:
        assert self._program.stdin is not None
        self._program.stdin.write(json.dumps(message) + "\n")
        self._program.stdin.flush()

    def _ask(self, method: str, params: dict[str, Any]) -> Any:
        self._asked += 1
        self._send({"jsonrpc": "2.0", "id": self._asked, "method": method, "params": params})
        while True:
            try:
                answer = json.loads(self._lines.get(timeout=600))
            except queue.Empty:
                raise AssertionError(f"no answer to {method}: {self._log.read_text('utf-8')}") from None
            if answer.get("id") == self._asked:
                return answer["result"]

    def tools(self) -> dict[str, dict[str, Any]]:
        return {tool["name"]: tool for tool in self._ask("tools/list", {})["tools"]}

    def text(self, tool: str, **arguments: Any) -> tuple[bool, str]:
        """Whether the tool refused, and all the text it answered."""
        answer = self._ask("tools/call", {"name": tool, "arguments": arguments})
        said = "\n".join(part["text"] for part in answer["content"])
        return bool(answer.get("isError")), said

    def call(self, tool: str, **arguments: Any) -> Any:
        refused, said = self.text(tool, **arguments)
        assert not refused, f"{tool}: {said}"
        return json.loads(said)

    def refusal(self, tool: str, **arguments: Any) -> str:
        refused, said = self.text(tool, **arguments)
        assert refused, f"{tool} was not refused: {said[:500]}"
        return said

    def __enter__(self) -> McpProgram:
        return self

    def __exit__(
        self, kind: type[BaseException] | None, value: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        assert self._program.stdin is not None and self._program.stdout is not None
        self._program.stdin.close()
        try:
            self._program.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self._program.kill()
            self._program.wait()
        self._reader.join(timeout=30)
        self._program.stdout.close()
