# TENSA

[![PyPI](https://img.shields.io/pypi/v/tensa)](https://pypi.org/project/tensa/)
[![server tests](https://github.com/Roger-GO/TENSA/actions/workflows/server.yml/badge.svg?branch=main)](https://github.com/Roger-GO/TENSA/actions/workflows/server.yml)
[![web tests](https://github.com/Roger-GO/TENSA/actions/workflows/web.yml/badge.svg?branch=main)](https://github.com/Roger-GO/TENSA/actions/workflows/web.yml)
[![docs build](https://github.com/Roger-GO/TENSA/actions/workflows/docs.yml/badge.svg?branch=main)](https://github.com/Roger-GO/TENSA/actions/workflows/docs.yml)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24451319.svg)](https://doi.org/10.5281/zenodo.24451319)
[![Documentation](https://img.shields.io/badge/docs-roger--go.github.io%2FTENSA-0f766e)](https://roger-go.github.io/TENSA/)
[![License: GPL-3.0-or-later](https://img.shields.io/badge/license-GPL--3.0--or--later-blue)](./LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab)](https://www.python.org/)
[![Built on ANDES](https://img.shields.io/badge/built%20on-CURENT%2FANDES-2563eb)](https://github.com/CURENT/andes)
[![Agent-ready](https://img.shields.io/badge/agent--ready-llms.txt%20%2B%20MCP-8b5cf6)](./llms.txt)

TENSA is a power system workbench that runs in your browser. You draw a network or open a case file and run studies on its one-line diagram, and anything you do there can also be scripted through the API. The computation is done by four engines, [ANDES](https://github.com/CURENT/andes), [Sienna](https://github.com/Sienna-Platform), [pandapower](https://github.com/e2nIEE/pandapower) and [VeraGrid](https://github.com/SanPen/VeraGrid). You open a system once, and TENSA translates it for whichever of them you run.

![TENSA showing an interactive single-line diagram with a solved power flow](docs/img/hero.jpeg)

## What it does

It's meant for teaching, for exploratory dynamic studies where seeing the system matters, and for people who drive power system tools from scripts or LLM agents.

- Power flow: steady-state voltages, angles and line flows, with the limits the solution breaks.
- Time-domain simulation: the system's response to a fault or line trip, plotted as it computes.
- Eigenvalue analysis: small-signal modes at the operating point, with frequency and damping.
- Continuation power flow: PV and QV curves up to the point where the power flow stops converging.
- State estimation: bus voltages estimated from measurements TENSA can generate from a solved power flow.

Those five are where most studies start. The app lists 48 analyses in all, among them optimal power flow, short circuit, contingencies, unit commitment, hosting capacity and protection. For the case that is open it says which ones can run and what the others still need, such as machine models or generator costs. 21 of them exist in more than one engine: tick several and their differences are shown beside the results.

## Quick start

You need Python 3.12 or newer:

```bash
pip install tensa
tensa serve --open
```

The server starts on a free port and opens your browser. A new workspace gets five example cases: IEEE 14, Kundur, WSCC 9-bus, IEEE 39 and NPCC 140-bus. More are available from the app or with `tensa examples add <id>`. The [quick start](https://roger-go.github.io/TENSA/quickstart/) walks through a first study. Your own cases load as `.xlsx`, `.raw` with `.dyr`, `.m` or `.json`.

For a window of its own instead of a browser tab:

```bash
pip install "tensa[desktop]"
tensa desktop
```

On Linux: `pip install "tensa[desktop]" "pywebview[qt]"`.

It runs on Linux, macOS (Apple silicon) and Windows with Python 3.12 or 3.13. Windows on ARM is not supported: two dependencies publish no wheels for it.

## Demo

The GIF is a scripted walkthrough of the real UI, sped up: it builds WSCC 9-bus from scratch, saves and reloads the case, and runs every analysis. The script calls no model; it clicks and drags at positions written in the file.

[![Demo: a scripted walkthrough builds WSCC 9-bus and runs every analysis](docs/img/demo.gif)](https://github.com/Roger-GO/TENSA/raw/main/docs/demo/ieee9-agent-demo.mp4)

[Full 2-minute MP4](https://github.com/Roger-GO/TENSA/raw/main/docs/demo/ieee9-agent-demo.mp4). The driver script is [`web/scripts/agent-demo.mjs`](web/scripts/agent-demo.mjs). To record it yourself from a source checkout:

```bash
# Terminal 1: serve on a fixed port
tensa serve --port 18800

# Terminal 2: record (writes demo-video/ieee9-agent-demo.webm)
cd web
pnpm exec playwright install chromium
node scripts/agent-demo.mjs http://127.0.0.1:18800
```

## Engines

ANDES comes with `pip install tensa`. pandapower and VeraGrid are Python packages too:

```bash
pip install "tensa[pandapower,veragrid]"
```

Sienna is written in Julia and needs Julia 1.13 on the machine:

```bash
pip install "tensa[sienna]"
tensa warm-cache --engine sienna
```

You choose the engine when you are about to run an analysis. An engine that is not installed is still listed, with the command that installs it. A case can be exported to the file formats of all four. [Engines](https://roger-go.github.io/TENSA/engines/) has the details, and [Analyses](https://roger-go.github.io/TENSA/reference/analyses/) lists what each engine runs.

## Scripts and agents

The UI talks to the server over a documented HTTP and WebSocket API. Scripts and LLM agents can use it too: see the [API guide](https://roger-go.github.io/TENSA/api/), the schema at `GET /openapi.json`, [llms.txt](./llms.txt), and worked examples in [examples/](./examples/). One of them, [`examples/contingency_screening/`](./examples/contingency_screening/), has scripted and LLM agents screen N-2 contingencies on IEEE 39 through the API; it needs `httpx`. There is an MCP server for assistants that speak Model Context Protocol ([setup](https://roger-go.github.io/TENSA/agents/)):

```bash
pip install "tensa[mcp]"
tensa mcp --workspace ~/tensa-cases
```

## Security

There is no authentication. The server listens on loopback only and trusts whoever is logged in to the machine. Case files can contain code that runs when they load, so treat them like scripts. Only use `--bind` on a network you trust. [SECURITY.md](./SECURITY.md) has the details.

## Getting help

One maintainer; replies are best effort. [SUPPORT.md](./SUPPORT.md) says which versions are supported.

- Questions: [GitHub Discussions Q&A](https://github.com/Roger-GO/TENSA/discussions/categories/q-a).
- Bugs and feature requests: [open an issue](https://github.com/Roger-GO/TENSA/issues/new/choose).
- Security problems: report privately via [private vulnerability reporting](https://github.com/Roger-GO/TENSA/security/advisories/new), per [SECURITY.md](./SECURITY.md).
- Anything else: the [documentation](https://roger-go.github.io/TENSA/).

Conduct: [CODE_OF_CONDUCT.md](./CODE_OF_CONDUCT.md).

## Citation

If you use TENSA in your work, please cite it. GitHub's "Cite this repository" button reads [CITATION.cff](./CITATION.cff). Short form:

> Gracia Otalvaro, R. (2026). TENSA: an interactive web workbench for power system simulation. https://doi.org/10.5281/zenodo.24451319

Please cite the engine that did the computation as well. [Citing TENSA](https://roger-go.github.io/TENSA/citing/) has the reference for each.

## Contributing

PRs welcome. [CONTRIBUTING.md](./CONTRIBUTING.md) covers setup and tests, [AGENTS.md](./AGENTS.md) has notes for AI coding agents, the [changelog](./CHANGELOG.md) lists what changed. For anything bigger than a small fix, open an issue first.

## License

[GPL-3.0-or-later](./LICENSE), the same license as ANDES. The web UI bundles third-party libraries under their own licenses, listed in `THIRD-PARTY-LICENSES.txt` beside each build.
