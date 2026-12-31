# API guide

Everything the UI does goes through an HTTP and WebSocket API, so a script or an agent can do all of it. This page says how the routes fit together. The [route reference](reference/api.md) lists every route with its parameters and bodies, and the [models](reference/models.md) describe the JSON each one takes and returns.

The server also publishes the API itself: `GET /openapi.json` is the OpenAPI schema, `/docs` is an interactive Swagger UI, and `/redoc` is a reference page. [`llms.txt`](https://github.com/Roger-GO/TENSA/blob/main/llms.txt) is a condensed map written for language models, and the [`examples/`](https://github.com/Roger-GO/TENSA/tree/main/examples) folder has a curl walkthrough and a Python client.

## Basics

- **Base URL.** Every route is under `/api`: `http://127.0.0.1:8000/api/...` for a server started with `--port 8000`.
- **JSON bodies need a content type.** A request with a JSON body must send `Content-Type: application/json`. The `json=` argument of `httpx` and `requests` does, but `curl -d` and the `data=` argument of `requests` do not, and without the header the body is not read and the route answers 422.
- **No authentication.** The server trusts the local user and accepts only requests that name its own address in the `Host` and `Origin` headers. See [Concepts](concepts.md#trust-model).
- **Case paths are relative to the workspace.** `"ieee14_full.xlsx"` names a file in the directory given to `--workspace`. An absolute path, or one with `..`, is refused with a 400. Put a file there with `POST /api/workspace/files?name=<file>`, whose body is the file's bytes (not a multipart form, which answers 415).
- **Identifiers are strings.** The routes that change the case or run one routine name a bus, line or generator by its `idx`, as in `"7"` or `"Line_6"`, which the topology lists. The analyses name it by its key, as in `bus:7` or `branch:7-8-1`, which is the same in every engine and which `GET /api/sessions/{id}/keys` lists. A reference from one device to another (`bus`, `gen`, `syn`) can be sent as `"5"` or `5`.
- **Health check.** `GET /api/health` needs no session and answers `{"status": "ok", ...}` with the TENSA and ANDES versions, the open sessions against the `--max-sessions` limit, and whether the code ANDES generates is ready. It never waits for a worker, so it answers while a run holds every session: it is the call for a script that waits for the server to come up, a process supervisor or a container health check.

## The workflow

A script usually goes through these steps.

1. `POST /api/sessions` creates a session and answers with its `session_id`.
2. `POST /api/sessions/{id}/case` loads a case: `{"primary_path": "ieee14_full.xlsx"}`, with an optional `"addfiles": ["ieee14.dyr"]` for the dynamic data of a `.raw` case. The answer is the topology: buses, lines, transformers, generators, loads, shunts and controllers, with every other device of the case (a motor, an area, a DC node) under `others`.
3. Change it, now or after any run: `POST /api/sessions/{id}/disturbances` adds faults, trips, load changes and changes of a reference or a parameter, `POST /api/sessions/{id}/elements` adds an element (`GET /api/topology/schema` lists every model a case can hold and the parameters of each), `PUT` and `DELETE` on `/api/sessions/{id}/elements/{model}/{idx}` edit and delete one, and `POST /api/sessions/{id}/undo-last-edit` takes the last edit back.
4. `POST /api/sessions/{id}/pflow` solves the power flow and `POST /api/sessions/{id}/tds` runs a time-domain simulation. Each is of the case as it stands, with the disturbances added so far.
5. `GET /api/sessions/{id}/operating-point` reads the result: bus voltages and angles, line flows, generator outputs and load consumption. After a time-domain run it is the final state of the run.
6. `POST /api/sessions/{id}/reload` goes back to the case as its file has it, without the edits and the disturbances. With `?keep_edits=true` the edits stay. Neither a change nor another run needs one: every run starts from the case at 0 s. For what comes after the end of a run, ask for a longer one, whose first part is the same.
7. `DELETE /api/sessions/{id}` closes the session.

A disturbance has a `kind` that picks its fields:

```json
{"kind": "fault", "bus_idx": "7", "tf": 1.0, "tc": 1.1, "xf": 0.05, "rf": 0}
{"kind": "toggle", "model": "Line", "dev_idx": "Line_6", "t": 1.0}
{"kind": "alter", "model": "PQ", "dev_idx": "PQ_1", "src": "p0", "t": 1.0, "method": "*", "amount": 1.2}
```

The first is a three-phase fault at bus 7 from 1.0 s to 1.1 s. The second trips a line at 1.0 s. The third raises the active power of a load by 20 percent at 1.0 s: `method` is one of `+`, `-`, `*`, `/` or `=`, and `GET /api/sessions/{id}/topology/models/{model}/alterable_params` lists the `src` names a model accepts.

### Power flow

The body of `POST .../pflow` is optional, and each setting in it applies to that run only: `tolerance`, `max_iterations`, `flat_start` and `enforce_q_limits`. A setting left out keeps the case's own. An analysis that starts from a power flow solves it for itself and remembers none of these settings, so it takes them as `pflow` in its own body: `{"pflow": {"enforce_q_limits": true}}`. The result has `converged`, `iterations`, the voltages and angles, the flow at both ends of every line with its loss and loading, each generator's reactive limits, a `summary` of generation, load, shunts, losses and the slack output, and the `settings` the run used. A power flow that does not converge answers 200 with `converged: false`: retry with a higher `max_iterations`, `flat_start` set to true, or a looser `tolerance`.

### Time-domain simulation

`POST .../tds` takes `tf`, the final time in seconds, and optionally `h` (the step of the trapezoidal integrator), `integrator` (`trapezoidal` or `qndf`), `dae_vars`, `controllers` and `tds_config_overrides`. It runs the whole simulation and answers when it is done. A batch run is capped at 300 seconds of wall time.

`dae_vars` names ANDES variables to record, written as ANDES writes them (`omega GENROU 1`, `vf GENROU 2`). Their values at every step come back under `traces`. `GET .../dae-variables` lists the names a case offers, and takes `q`, `kind` and `model` to narrow the list. `controllers` closes a frequency loop on a battery or another distributed generation device: parameters of a `droop` or an `ffr`, never code. `GET .../tds/controllers` lists the devices a controller can command.

Two routes work on what a run produced and hold no session. `POST /api/response-metrics` answers with each signal's nadir, rate of change, settling time, overshoot and damping, and `POST /api/comtrade` writes signals as an IEEE C37.111 COMTRADE record in a `.zip`. Neither takes the `traces` object as it stands, because their fields have other names. `traces` holds one `t` shared by all the variables and a `variables` list of `name` and `values`. `/response-metrics` wants a `series` list in which each item has its own `t` and its values as `y`, and `/comtrade` wants the shared `t` and the signals as `channels` (an optional `unit` can go on each). A request that sends `traces` itself answers 422.

```python
import httpx  # pip install httpx

base = "http://127.0.0.1:8000/api"
session_id = "..."  # the id that POST /api/sessions answered with, after a case is loaded
run = httpx.post(
    f"{base}/sessions/{session_id}/tds",
    json={"tf": 5.0, "dae_vars": ["omega GENROU 1", "omega GENROU 2"]},
    timeout=330,
).json()
traces = run["traces"]

metrics = httpx.post(
    f"{base}/response-metrics",
    json={
        "series": [
            {"name": v["name"], "t": traces["t"], "y": v["values"]} for v in traces["variables"]
        ]
    },
).json()
print(metrics["results"][0]["nadir"])

record = httpx.post(
    f"{base}/comtrade",
    json={"t": traces["t"], "channels": traces["variables"], "name": "fault"},
)
open("fault.zip", "wb").write(record.content)
```

Both take more settings, such as `t_start`, `t_end` and `settling_band` for the metrics and `station` and `trigger_t` for the record. The [route reference](reference/api.md) lists them.

### Any analysis on any engine

`GET /api/sessions/{id}/analyses` lists every analysis with its options, the engines that run it, and whether the open case is ready for it. `POST` on the same path runs one, on one engine or several. The session keeps the engine it was opened with, and TENSA translates the case for the others.

```bash
curl -s -X POST $BASE/sessions/$SID/analyses \
  -H 'Content-Type: application/json' \
  -d '{"routine": "short_circuit", "engines": ["pandapower", "veragrid"], "options": {"buses": ["bus:4"]}}'
```

[Engines](engines.md) describes the answer, how several engines are compared, and the export of a case to each engine's files. [Analyses](reference/analyses.md) has the options of every analysis.

The listing also says how to fill a request in. An option names the kinds of element its keys are of (`elements`), an option that takes rows names its columns and which of them a row needs, `elements` beside the analyses has the first keys of the case, and `disturbances` the kinds a time-domain run takes with their fields. A disturbance of a run names its element by key:

```bash
curl -s -X POST $BASE/sessions/$SID/analyses \
  -H 'Content-Type: application/json' \
  -d '{"routine": "tds", "engines": ["andes", "veragrid"], "options": {"t_end": 5},
       "disturbances": [{"kind": "bus_fault", "bus": "bus:7", "t_on": 1.0, "t_clear": 1.1, "r_pu": 0, "x_pu": 0.05}]}'
```

A request that cannot run is refused with a 422 before any engine starts. The answer says what to send instead: the options there are, the keys the case has, or, in `missing`, what the case lacks. An analysis is a job, so `GET .../jobs?kind=analysis` finds it from another connection and `DELETE .../jobs/{job_id}` stops it.

### Filling in what an analysis needs

`GET .../analyses?routine=opf` answers with one analysis and every value the case still lacks for it. `missing` is what stops it on every engine, `conditional` what stops the engines it names or matters only with an option (`when`; `settled_by` names the option of the engine that lets it run all the same, as `leave_out_unsupported` does for a dynamic model it has no equations for), and `assumed` what is taken where the case says nothing. Each has its `places`: the element, the field, the unit, the sheet and column of the TENSA workbook, and a `suggestion` with its source where there is an honest one. TENSA never takes a suggestion by itself.

The values go back in one request, for as many elements as needed:

```bash
curl -s -X POST $BASE/sessions/$SID/analyses/fill \
  -H 'Content-Type: application/json' \
  -d '{"routine": "opf", "values": {"gen:1-1": {"cost_c1": 21, "p_min_mw": 0, "p_max_mw": 70},
                                     "gen:2-1": {"cost_c1": 34, "p_min_mw": 0, "p_max_mw": 50}}}'
```

All of them are put in the case or none is. A value that cannot be taken gives a 422 whose `problems` names the element, the field and the reason. The answer has the analysis as it is now, and one `undo-last-edit` takes the values back. The route works after a run too; the results before it are of the system as it was.

### Routes of one analysis

These run one routine and answer with the engine's own result. Each that calculates takes an optional `engine`, and its answer names the one that ran ([Which engine runs](engines.md#which-engine-runs)).

| Route | What it does |
| --- | --- |
| `POST .../eig` | Eigenvalue analysis around the solved power flow, which is solved first if there is none |
| `POST .../cpf`, `POST .../cpf/qv` | Continuation power flow: the nose curve and the QV curve of a bus |
| `POST .../se/measurements/generate`, `POST .../se` | State estimation from generated measurements |
| `POST .../sweep` | A parameter sweep over disturbance or simulation values, one time-domain run per value |
| `POST .../snapshot`, `POST .../snapshot/restore` | Save and restore a snapshot |
| `POST .../bundle/export`, `POST .../bundle/import` | A reproducibility bundle as a `.zip` |
| `GET .../report?routine=pflow`, `tds` or `eig` | The text of an ANDES report for that analysis, with its tables, as `plain_text` and `structured`. The routine is required, and the answer is 409 until the session has run it |
| `GET .../jobs`, `DELETE .../jobs/{job_id}` | List the session's jobs, cancel one |
| `GET .../messages` | What ANDES logged while commands ran |

## Errors

Every error the server raises itself is an RFC 7807 problem document:

```json
{
  "type": "about:blank",
  "title": "Not Found",
  "status": 404,
  "detail": "session 'nope' is not active: it was closed, or the server was started again. Create a session and load the case again.",
  "instance": null,
  "recovery": null
}
```

`recovery`, when it is set, says what to do about it in a form a program can follow: `{"kind": "reload-case", "label": "..."}`. The kinds are `load-case`, `reload-case`, `run-pflow`, `retry`, `add-measurements`, `wait-for-job`, `wait-for-sweep` and `none`. The usual statuses are:

| Status | Meaning |
| --- | --- |
| 400 | A path outside the workspace, an unsafe file name, or a bad `Host` or `Origin` header |
| 404 | The session or the thing asked for does not exist (a session that was closed or went idle is gone) |
| 409 | The call is out of order, as with no case loaded, or something else holds the session (`recovery.kind` is then `wait-for-job`) |
| 413, 415 | A body that is too large, or of the wrong media type |
| 422 | The request does not match its schema, or ANDES refused it. A JSON body sent without its content type is one |
| 429 | The session cap is reached. Close a session and try again |

A request that fails validation answers 422 as one of these documents, and its `detail` names the fields at fault, as in `the request is not valid: primary_path is required`.

## WebSockets

The WebSocket routes are not part of an OpenAPI schema, so this is where they are described. Each starts the same way: connect, the server sends `{"type": "ready"}`, and the client sends its first command frame. A close code of 4404 means the session is unknown, and 4500 means the worker failed (a JSON `{"type": "error", ...}` frame comes just before the close).

| Route | What it carries |
| --- | --- |
| `/api/ws/{session_id}` | A live time-domain run |
| `/api/ws/{session_id}/jobs/events` | A `snapshot` of the jobs, then a `job` frame for each change of state |
| `/api/ws/{session_id}/sweep/{sweep_id}` | Progress of a sweep, one frame per iteration |

### Streaming a time-domain run

Send `{"type": "start_tds", "tf": 5.0}`. It takes the same `h`, `dae_vars` and `controllers` as the batch route, and `vars` to choose the groups of variables streamed (`bus_v`, `gen_state`, `gen_power`, `line_flow`, `load_pq`). The server answers with:

1. A text frame `{"type": "stream_start", "run_id": "...", "metadata": {...}}`. `metadata.var_columns` names the columns once.
2. Binary frames, one Apache Arrow IPC stream each. A frame has a `t` column and a `v` list column that holds the row's values in the order of `var_columns`.
3. A text frame `{"type": "done", "converged": true, "final_t": 5.0, ...}`.

```python
import asyncio
import json

import pyarrow as pa
import websockets  # pip install websockets pyarrow


async def stream(session_id: str) -> None:
    async with websockets.connect(f"ws://127.0.0.1:8000/api/ws/{session_id}") as ws:
        assert json.loads(await ws.recv())["type"] == "ready"
        await ws.send(json.dumps({"type": "start_tds", "tf": 5.0}))
        async for message in ws:
            if isinstance(message, bytes):
                table = pa.ipc.open_stream(message).read_all()
                print(table.column("t")[0].as_py(), table.column("v")[0].as_py()[:3])
            elif json.loads(message)["type"] in ("done", "resync", "error"):
                break
```

The run never waits for a client. A client that falls too far behind, or that comes back after the server's buffer of about 30 seconds of frames has moved on, receives `{"type": "resync", "cause": "client_lagged" | "buffer_evicted", ...}` and the socket closes: fetch the result again with the batch route. A client that lost its connection can resume with `{"type": "resume", "run_id": "...", "last_seq": N}` while its frames are still buffered.

Prefer the batch route unless you need the data while the run goes: it returns the complete result in one response and needs no Arrow decoding.
