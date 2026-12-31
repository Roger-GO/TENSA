# Concepts

A few ideas explain most of how TENSA behaves: what a session is, where case files live, why a run locks the case, how runs are tracked, and whom the server trusts.

## Sessions

A **session** is one open case, held in TENSA's own form in a process of its own. The server starts that process when a session is created and ends it when the session closes, so a simulation never blocks the server and a crash in one cannot take it down. A session belongs to no engine. Any engine runs an analysis on the case as it stands at that moment, translated for it, and leaves the case as it was ([Engines](engines.md#how-a-case-is-translated)).

- The web UI opens a session when you open the page, and holds it while the tab is open. Every tab has its own session, with its own case and results. A reload of the page ends that session and starts a new one, and the page opens the case again in it, with the edits you made since you opened it. What a run had computed is not in the new session: the results the browser kept are in the run history.
- A script creates a session with `POST /api/sessions` and closes it with `DELETE /api/sessions/{id}`.
- The server keeps at most four sessions at once by default (`--max-sessions`). A fifth gets the status 429 until one closes.
- A session with no activity for 180 seconds is closed (`--idle-timeout-seconds`). A browser tab with the UI open checks in every 30 seconds, so its session lasts until the tab closes. Any request to a session counts as activity for a script.

## The workspace

The **workspace** is the directory the server reads case files from and writes saved ones to. It is `--workspace`, or `~/.tensa/cases` when that is left out, and the server creates it, with permissions that keep other users out, if it is missing. An empty workspace is filled with the five example cases the first time the server starts, and the [example cases](examples.md) page says where each comes from, how to cite it and how to add it again.

Case paths in the API are relative to the workspace. An absolute path or a `..` in one is refused with a 400.

TENSA reads these formats:

| Extension | What it holds |
| --- | --- |
| `.xlsx` | An ANDES case, static and dynamic data in one workbook |
| `.raw` | A PSS/E power flow case. A `.dyr` file next to it, loaded with it, adds the dynamic models |
| `.dyr` | PSS/E dynamic data, loaded together with a `.raw` |
| `.m` | A MATPOWER case |
| `.json` | An ANDES case in JSON |

A case with no dynamic models is `Static-only`. It can run a power flow, a continuation power flow and state estimation. A time-domain simulation or an eigenvalue analysis needs dynamic models, and has nothing to work on without them. The UI's case badge says which kind the loaded case is, and a `.raw` case gets its dynamic models from a `.dyr` file loaded with it.

Beside a case, the server keeps the layout of its diagram (`<case>.layout.json`) and, under `snapshots/`, the snapshots you save. The layout holds where everything on the diagram is placed, which generators have their control chain drawn out, and whether the connectors of devices are drawn straight or with a right angle. It is written when you move something and whenever the system is saved, and it goes where the system goes: a case saved under a new name gets a copy, a snapshot keeps the one it was saved with, and a bundle carries it as `layout.json`.

To add a case, use **Add files** in the UI, drop files on the window, copy them into the directory, or send them with `POST /api/workspace/files?name=<file>`.

## Changing a case after a run

A case can be changed at any time. Elements can be added, edited and deleted, an edit can be undone, and disturbances and PMUs can be added, before a run and after one. The next run is of the case as it then stands, with every edit and disturbance made up to there. The results of earlier runs are kept in the Results bar and the run history, and they are of the case as it was.

TENSA holds the case itself, so it makes an engine's model of it again when something has changed. An answer depends on the case and on what the request asks, never on what ran before it. An eigenvalue analysis, a continuation power flow, a state estimation and a time-domain run each start from the power flow of the case with the settings in `pflow` of their own request, and what a power flow settles, such as the blocks of a switched shunt, stays in its result: the other engines get the position the case gives.

`POST /api/sessions/{id}/reload` goes back to the case as its file has it and drops the edits and the disturbances. With `?keep_edits=true` the edits stay. It is not needed before another run, which starts at 0 s.

A run does not carry on from the one before it. For what comes after the end of a run, ask for a longer one: its first part is the run you had.

## Disturbances

A time-domain run applies disturbances. There are three kinds:

- a **fault**: a three-phase fault at a bus, from one time to another, with a reactance and a resistance;
- a **toggle**: a line or other device connects or disconnects at a time;
- an **alter**: a parameter of a device changes at a time, by a sum, difference, product, quotient or a new value.

A case file can carry its own, and the **Disturbances** list, in the setup of **Time domain** in the Analysis tab, shows them marked as set by the case. A fault with a reactance below 0.01 per unit is nearly bolted. The form warns about it, because a fixed-step integration can diverge on one: raise the reactance, or choose the adaptive QNDF integrator in the setup of the run.

## Runs and jobs

Every analysis is a **job**: it has an identifier, a kind, a status (`pending`, `running`, `done`, `failed` or `cancelled`) and, while it runs, progress. The **Activity** tab of the Results bar lists the jobs of the page, and `GET /api/sessions/{id}/jobs` lists them for a script. A running job can be cancelled.

A time-domain run has two forms:

- **Batch**: `POST /api/sessions/{id}/tds` runs the whole simulation and answers with the result. It is simple, and it has a cap of 300 seconds of wall time.
- **Streaming**: a WebSocket carries the results as the run goes, in Apache Arrow frames, which is what the UI uses. The solver never waits for a client. One that falls too far behind is told to fetch the result again instead of getting a stream with frames missing. The [API guide](api.md#websockets) has the protocol.

The UI keeps its finished time-domain runs and the last power flows in the browser, so a reload does not lose them. The answers in the **Analyses** tab last until the page is reloaded or the case is closed.

## Editing a case

The element builder adds buses, lines, transformers, generators, exciters, governors, a battery, loads and shunts. The **Properties** tab edits or deletes the selected element, whether you added it or the case file brought it, and the parameters of a controller are edited there like any other. The tables of the System bar edit values in place.

**Undo** and **Redo** step back and forward through these edits. The case file is not touched until you save: **Save system as** writes the case with its edits to a file, and **Go back to the file** drops the edits. The only time an edit has to wait is while a run is under way.

## Trust model

TENSA is a local tool, and its security follows from that.

- **The local user is trusted.** A case file can hold Python expressions that ANDES evaluates when it reads the file, so loading a case is running code as you. Load only case files you trust. The same goes for the case files of a third party.
- **Other web pages are not trusted.** The server answers only requests whose `Host` and `Origin` headers name the address it serves (`127.0.0.1` and `localhost` on its port), so a page in another browser tab cannot drive it. Anything else gets a 400.
- **There is no authentication.** The server binds to `127.0.0.1` by default. Binding to another address with `--bind` opens the API to everyone who can reach it, including the ability to read and write the workspace and load case files, and the server warns at startup. Do that only on a network you trust, or put an authenticating proxy or a tunnel in front of it. [Troubleshooting](troubleshooting.md#reaching-the-server-from-another-machine) shows the flags.
- **Windows:** the workspace boundary is best-effort there. ANDES can read files outside the workspace, and the server logs a warning about it at startup.

The [security policy](https://github.com/Roger-GO/TENSA/blob/main/SECURITY.md) on GitHub has the full statement.
