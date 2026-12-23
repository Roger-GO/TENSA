# TENSA

**T**ransients, **E**igenvalues & **N**etwork **S**imulation **A**pplication is an interactive, web-based workbench for power system modeling, simulation and analysis. You build a system visually, run power flow and dynamic studies with one click, watch the results stream in while a run is still going, and drive the same operations from a documented API. It runs on your own machine, in your browser.

Four engines do the computation: [ANDES](https://github.com/CURENT/andes), [Sienna](https://github.com/Sienna-Platform), [pandapower](https://github.com/e2nIEE/pandapower) and [VeraGrid](https://github.com/SanPen/VeraGrid). You open a system once, and TENSA translates it for whichever of them you run. TENSA is the workbench around them: the one-line diagram, the tables, the plots, the job handling, and an HTTP and WebSocket API that scripts and AI agents can use as well as the UI can.

![TENSA showing an interactive single-line diagram with a solved power flow](img/hero.jpeg)

## What it does

It's meant for teaching, for exploratory dynamic studies where seeing the system matters, and for people who drive power system tools from scripts or LLM agents.

- Power flow: steady-state voltages, angles and line flows, with the limits the solution breaks.
- Time-domain simulation: the system's response to a fault or line trip, plotted as it computes.
- Eigenvalue analysis: small-signal modes at the operating point, with frequency and damping.
- Continuation power flow: PV and QV curves up to the point where the power flow stops converging.
- State estimation: bus voltages estimated from measurements TENSA can generate from a solved power flow.

Those five are where most studies start. The app lists 48 analyses in all, among them optimal power flow, short circuit, contingencies, unit commitment, hosting capacity and protection. For the case that is open it says which ones can run and what the others still need, such as machine models or generator costs. 21 of them exist in more than one engine: tick several and their differences are shown beside the results.

## What you can do

- **Build or open a system.** Open one of the [example cases](examples.md) (IEEE 14, Kundur, WSCC 9-bus, IEEE 39 and NPCC 140-bus are there in an empty workspace, and more are one click away), drop in your own `.xlsx`, `.raw`, `.dyr`, `.m` or `.json` files, or start blank and add buses, lines, transformers, generators, exciters, governors, a battery, loads and shunts from the UI.
- **Run analyses.** The [list](reference/analyses.md) says what the open case is ready for. You choose the [engine](engines.md), or several to compare, when you run one. Each run is a job you can watch and cancel.
- **Disturb the system.** Bus faults, line or device trips, and scheduled parameter changes, applied in a time-domain run.
- **Read the results.** Voltage, flow and loading on the diagram, tables of every device, plots with cursors and response metrics, a list of the limits a power flow breaks, and a comparison of two power flows.
- **Keep and share them.** Save a system as a workbook, export it to a file any of the engines opens, take snapshots, export a self-contained HTML report, a COMTRADE record, CSV, or a reproducibility bundle.
- **Automate it.** Everything the UI does goes through the [API](api.md), so a script or an agent can do it too, and an [MCP server](agents.md) lets an assistant such as Claude run simulations as tools.

## Where to go next

| If you want to | Read |
| --- | --- |
| Install TENSA on Linux, macOS or Windows | [Install](install.md) |
| Load a case, run a power flow and a fault study | [Quick start](quickstart.md) |
| Know what each part of the window does | [UI tour](ui-tour.md) |
| Understand sessions, the workspace and why a run locks the case | [Concepts](concepts.md) |
| Drive TENSA from a script | [API guide](api.md) and the [route reference](reference/api.md) |
| Choose an engine, compare several, or export a case for one | [Engines](engines.md) |
| Let an AI assistant run simulations | [Agents and MCP](agents.md) |
| Look up a `tensa` command or option | [Command line reference](reference/cli.md) |
| Fix something that does not work | [Troubleshooting](troubleshooting.md) |
| Ask a question, report a bug, or know which versions are supported | [Support](support.md) |
| Cite TENSA and its engines in your work | [Citing TENSA](citing.md) |
| Change the code or the docs | [Contributing code](contributing-code.md) and [Contributing to the docs](contributing.md) |

## Good to know

- **It is local.** The server binds to loopback by default, there is no account, and nothing phones home. It has no authentication, so it trusts the user who runs it. [Concepts](concepts.md#trust-model) says what that means for case files and for network access.
- **Versions.** These pages describe the version of TENSA in the repository they were built from. `tensa --version` prints the TENSA and ANDES versions you have installed.
- **Help.** TENSA has one maintainer, so replies are best effort. [Support](support.md) says where to ask, how to report a bug or a vulnerability, and which versions are supported.
- **License.** TENSA is released under the GNU General Public License v3.0 or later (`GPL-3.0-or-later`), the same license as ANDES. The libraries the web UI is built with keep their own licenses, which the UI carries in `THIRD-PARTY-LICENSES.txt`: a running server serves it at `/THIRD-PARTY-LICENSES.txt`.
