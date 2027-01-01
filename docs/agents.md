# Agents and MCP

TENSA is built so that an AI agent can do everything a person can. The whole application is an HTTP API, and an optional MCP server wraps the main workflow as tools that an assistant such as Claude can call directly.

## Ways to connect an agent

| You have | Use |
| --- | --- |
| An assistant that speaks the Model Context Protocol (Claude Code, Claude Desktop and others) | The [MCP server](#the-mcp-server): `tensa mcp` |
| An agent that calls HTTP | The [API](api.md). Give it [`llms.txt`](https://github.com/Roger-GO/TENSA/blob/main/llms.txt), a condensed API map written for language models: the endpoints, the order they are used in, the enums, and the mistakes worth avoiding |
| A script | The Python client, [`examples/tensa_client.py`](https://github.com/Roger-GO/TENSA/blob/main/examples/tensa_client.py), which uses only the standard library, or `curl` as in [`examples/walkthrough.sh`](https://github.com/Roger-GO/TENSA/blob/main/examples/walkthrough.sh) |

The full contract is the OpenAPI schema at `GET /openapi.json` on a running server, and the [route reference](reference/api.md) renders it.

## The MCP server

Install the extra and start it:

```bash
pip install "tensa[mcp]"
tensa mcp --workspace ~/tensa-cases
```

`tensa mcp` talks MCP over standard input and output, so you do not run it by hand: you tell your MCP client to launch it. It has two modes.

- **`--workspace DIR`** starts a private TENSA server on a free loopback port, serving that workspace, for as long as the MCP process lives. This is the usual setup when a client launches it.
- **`--url http://127.0.0.1:8000`** attaches to a server that is already running, for example one you also have open in the browser, so that you and the assistant share a workspace and can both see the cases.

Give exactly one of the two.

### Claude Code

```bash
claude mcp add tensa -- tensa mcp --workspace ~/tensa-cases
```

If `tensa` lives in a virtual environment that is not active when Claude Code starts, give the full path to the program, such as `/home/you/.venv/bin/tensa`.

### Claude Desktop and other clients

Add a server to the client's MCP configuration file (`claude_desktop_config.json` for Claude Desktop):

```json
{
  "mcpServers": {
    "tensa": {
      "command": "/home/you/.venv/bin/tensa",
      "args": ["mcp", "--workspace", "/home/you/tensa-cases"]
    }
  }
}
```

On Windows the command is the `tensa.exe` in the environment's `Scripts` folder, such as `C:\\Users\\you\\.venv\\Scripts\\tensa.exe` (backslashes are doubled in JSON). Restart the client after you change its configuration.

### The tools

| Tool | What it does |
| --- | --- |
| `list_workspace_files` | Lists the case files in the workspace |
| `list_examples` | Lists the example cases TENSA can add, or describes one in full: citations, licence, caveats and checks |
| `add_example` | Copies an example case into the workspace, to be opened with `load_case` |
| `list_engines` | Lists the engines, whether each is available, and what each can do |
| `create_session` | Creates a session that opens its case in ANDES, or in Sienna if asked, and returns its id |
| `close_session` | Closes a session and frees its worker process |
| `load_case` | Loads a case file by its path in the workspace, with optional additional files such as a `.dyr` |
| `start_blank_system` | Starts an empty system, to build a case element by element |
| `reload_case` | Goes back to the case as its file has it, or with `keep_edits` to the case as it stands without its disturbances |
| `list_analyses` | Lists every analysis with whether the open case has the data for it, what is missing, the options a run has to be given, and the engines that run it |
| `describe_analysis` | Gives the options of one analysis, those only one engine takes, and its result tables |
| `analysis_needs` | Names each value an analysis waits for: the element, the field, its unit, what it is for, and a suggestion with its source where there is one. It also says what is assumed where the case says nothing |
| `fill_values` | Puts those values in the case, on any number of elements at once, all of them or none, as one edit |
| `analysis_rows` | Makes rows to begin from for a table an analysis asks for (relays, tap changers, line lengths), from what the open case holds |
| `run_analysis` | Runs one analysis on one engine, or on several and compares their answers |
| `wait_for_analysis` | Waits for an analysis that is still running, and answers when it ends; with `so_far`, shows what the engines that have finished found |
| `stop_analysis` | Stops one, and answers what it had by then |
| `read_result` | Reads a part of an earlier answer that was shortened |
| `list_export_formats` | Lists the file formats a case can be exported to, and the engines that read each |
| `export_case` | Writes the open case to the workspace in one of those formats; `tensa`, the TENSA workbook, holds all of it |
| `get_topology` | Lists the buses, lines, transformers, generators, loads, shunts and controllers |
| `add_fault` | Registers a three-phase bus fault between two times |
| `add_toggle` | Registers a connect or disconnect of a device at a time |
| `add_alter` | Registers a parameter change of a device at a time |
| `get_alterable_params` | Lists the parameters ANDES accepts for an alter on a model |
| `run_pflow` | Solves the power flow, with optional tolerance, iteration limit, flat start and Q-limit enforcement |
| `run_tds` | Runs a time-domain simulation, recording named ANDES variables and closing frequency loops on batteries if asked |
| `list_dae_variables` | Lists the ANDES variables a run can record |
| `list_tds_controllers` | Lists the controllers a run takes and the devices they can command |
| `get_response_metrics` | Runs a simulation and describes how each named variable responds: peak, nadir, settling time, overshoot, damping |
| `get_operating_point` | Reads bus voltages and angles, line flows, generator outputs and load consumption |
| `get_messages` | Reads what every engine said while the commands ran: warnings and errors by default |
| `run_eig` | Runs the small-signal eigenvalue analysis. ANDES solves the power flow first if there is none; Sienna needs `run_pflow` before it |
| `get_keys` | Lists the key of every element (`bus:7`, `gen:1-1`), which names it the same way in every engine |
| `describe_element` | Lists the models that can be added by group, or the fields of one: what each is, its unit, its default, whether it is required and what a reference names |
| `add_element` | Adds an element to the loaded case, a line by its length and a transformer by its nameplate if you like |
| `edit_element` | Changes parameters of one element |
| `delete_element` | Deletes an element, with what depends on it if asked |
| `undo_last_edit` | Takes back the last add, edit or delete |
| `redo_edit` | Puts back the edit undo took back |
| `network_matrix` | Reads the PTDF, LODF, Ybus or incidence matrix of the case (Sienna) |
| `run_dispatch` | Solves the one-period economic dispatch of the case (Sienna) |
| `convert_result` | Turns one engine's result into a neutral results document |
| `compare_results` | Compares two results documents: the operating point, each series and the eigenvalues |
| `list_api` | Lists the routes of the HTTP API, for what no other tool does |
| `call_api` | Calls one of those routes |

### How an assistant uses them

The server tells the client the usual order itself:

1. `list_workspace_files` (or `list_examples` and `add_example` to put an [example case](examples.md) in the workspace), then `create_session`, then `load_case`.
2. `list_analyses` for what the case can be used for and which engines run it, then `run_analysis` on one engine or several. With several, the answer holds each engine's result and the comparison. The open case stays as it is, so the assistant can edit it and run again. A run that takes longer than 45 seconds is answered while it goes on, and `wait_for_analysis` or `stop_analysis` follows.
   For an analysis that is not ready, `analysis_needs` names the values it waits for and `fill_values` puts them in.
3. `export_case` if the case is wanted as a file, TENSA's own workbook or a format other programs read.
4. `close_session` when done.

The tools `run_pflow`, `run_tds`, `run_eig` and `run_dispatch` run one routine and answer with the engine's own result. They take an `engine` and otherwise use the first that has the routine and is installed; the answer names it. Disturbances come from `add_fault`, `add_toggle` or `add_alter`, once for every engine. An engine that lacks a routine is refused with a message that names those that have it ([Engines](engines.md#which-engine-runs)).

No answer is longer than about 40,000 characters. A longer one comes shortened: its `cut` names each place that was, with the full length, and `read_result` reads any of them. The last eight answers are kept.

An assistant can think, or wait for you, longer than the few minutes the server keeps an unused session. The MCP server therefore keeps the sessions it created open for an hour after their last use.

The case can be changed after any of those runs, and the next run is of the changed case. Every run starts from the case at 0 s and goes through all the disturbances added so far; `reload_case` with `keep_edits=true` drops those. To see what comes after the end of a run, ask for a longer one: it goes through the same first part again and gives the same answer there. A run that converged can still carry a warning, so after an odd result an assistant should call `get_messages`. The private server that `--workspace` starts keeps the default limit of four sessions, so close the ones you no longer need.

A prompt only needs to name the case and the question, for example: "Load `ieee14_full.xlsx`, put a three-phase fault on bus 7 from 1 s to 1.1 s, run 5 seconds, and tell me the lowest generator speed and when it happens."

## Writing your own agent against the API

[`llms.txt`](https://github.com/Roger-GO/TENSA/blob/main/llms.txt) has the complete list. The points that most often decide whether a call works:

- Send `Content-Type: application/json` with every JSON body, or the answer is a 422.
- Case paths are relative to the workspace, and an absolute path is refused.
- Follow `recovery` in an error document. It says in a machine-readable form what to do: reload the case, run a power flow first, retry.
- Read what an analysis takes from `GET .../analyses`: the options, which of them are needed, their units and choices, the kinds of element each names, and the first keys of the case. A request that cannot run is refused before any engine starts, with what to send instead.
- Prefer the batch `POST .../tds` to the WebSocket stream unless you need the data while the run goes. It returns everything in one response.
- A converged run can carry warnings. `GET .../messages?level=warning` shows them.
- Change the case at any time. An answer depends on the case and on the request, and not on what ran before. An analysis that is to start from a power flow with settings of its own, such as the generators held to their reactive limits, gets them in `pflow`.
- `POST .../reload?keep_edits=true` drops the disturbances and keeps the edits. Without the query the edits go too.

## What an agent can do to your machine

The server has no authentication and trusts whoever can reach it. A case file can hold Python expressions that ANDES evaluates when it reads the file, so an agent that can load a case, or add a file to the workspace and load it, can run code as the user who started the server. Keep the server on loopback, give the agent a workspace that holds only what it needs, and read [Concepts](concepts.md#trust-model).
