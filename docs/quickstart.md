# Quick start

This page takes you from an installed TENSA to a power flow and a fault study on the IEEE 14-bus system, first in the browser and then from a script. [Install](install.md) comes first if you have not done it.

## 1. Start the server

```bash
tensa serve --workspace ~/tensa-cases --port 8000 --open
```

The server logs the address it serves and the workspace it uses, and `--open` opens your default browser there:

```text
2026-10-06 09:30:12,345 [INFO] tensa.serve: serving http://127.0.0.1:8000/ (workspace: /home/you/tensa-cases)
```

The workspace is the directory the server reads case files from. If it is empty, the server fills it with five example cases the first time it starts: IEEE 14 (`ieee14_full.xlsx`), Kundur (`kundur_full.xlsx`), WSCC 9-bus (`wscc9.xlsx`), IEEE 39 (`ieee39_full.xlsx`) and NPCC 140-bus (`npcc.xlsx`). Leave the server running. `Ctrl+C` in its terminal stops it, as does a `kill` of its process: it ends the sessions and their workers first, and is gone within a few seconds even with a page still open.

If you leave out `--open`, open the address in a browser yourself. Use `http://127.0.0.1:8000` or `http://localhost:8000`, the two spellings the server accepts by default.

To have the app in a window of its own instead of a browser tab, run `tensa desktop`, which [Install](install.md#a-window-of-its-own) describes. The rest of this page is the same there.

## 2. Load a case

In the left sidebar, under **Saved cases**, click `ieee14_full.xlsx`. The one-line diagram appears, the **Buses** table at the bottom lists the 14 buses, and the left sidebar shows the case with how many buses it has. The **Analysis** tab on the right says which analyses the case is ready for.

The first case you load after installing can take about 10 seconds, and longer on a slow machine, while ANDES generates its code. Later loads are quick.

A card near the case list walks you through these first steps. It appears once per browser profile and the **x** closes it.

## 3. Run a power flow

In the **Analysis** tab on the right, **Power flow** is already picked, with a box for each engine under it. Leave **ANDES** ticked and click **Run power flow** at the foot of the tab. A toast says `PF converged in 3 iterations`, and the page fills with the result:

- The diagram shows each bus voltage in per unit and the flow on every line and transformer. Buses and lines turn amber and red as they near and pass their limits.
- The **Buses**, **Lines**, **Transformers**, **Generators**, **Loads** and **Shunts** tabs of the **System** bar at the bottom hold the numbers.
- The **Results** bar above it has a **Power flow** tab with the totals of the system, and a **Violations** tab that counts the limits the solution breaks and lists them. The bar starts out closed: click a tab to open it.

You can change the case now or at any later point: double-click a value in a table, or select an element and edit it in the **Properties** tab. The result stays, with a line over it that says which change it was made before, and the next run is of the case as you left it. [Concepts](concepts.md#changing-a-case-after-a-run) has the details.

To check the solution against another engine, tick **pandapower** or **VeraGrid** as well and click **Run power flow**. The differences open in the **Analyses** tab of the Results bar. An engine that is marked **not available** has to be installed first, as [Engines](engines.md#installing-an-engine) describes.

## 4. Add a fault and run a time-domain simulation

1. In the list of the **Analysis** tab, under **Dynamics**, click **Time domain**. Leave only **ANDES** ticked.
2. Under **Disturbances**, click **Add disturbance**. Leave **What happens** on `Fault at a bus`, pick `4 - BUS4` as the bus, and click **Add**. The defaults apply a three-phase fault at 1 s and clear it at 1.1 s. The list says `Applied in the next time-domain run`.
3. Click **Run time domain**. The default run lasts 10 s. The results stream in as the run goes, and the badge in the top bar ends at `Done at t=10.00`. To try something else, change the case or the disturbances and click **Run time domain** again. Every run starts at 0 s, and the earlier ones stay in the run history.

The **Results** bar opens on its **Plot** tab: the bus voltages dip when the fault is applied and recover when it clears. The buttons above the plot switch it to bus angle, generator speed or generator angle. **Expand plot** (or `Ctrl+Shift+M`, `Cmd+Shift+M` on a Mac) gives the plot the whole window.

![A time-domain run of IEEE 14 with a fault on bus 4, plotted in the results view](img/ui-tds.jpg)

## 5. Keep what you did

The **Export** menu in the top bar saves a self-contained HTML report of the runs, a reproducibility bundle, or a snapshot. It also has **Export the case**, which writes the case as TENSA's own workbook or in a format other programs read. **Workspace** has **Save system as** to write the case back to a file. The [UI tour](ui-tour.md) covers each of them.

## The same from a script

Everything the UI does goes through the HTTP API. With the server from step 1 running, this is the same study with `curl`:

```bash
BASE=http://127.0.0.1:8000/api

SESSION=$(curl -s -X POST $BASE/sessions | python3 -c "import json,sys; print(json.load(sys.stdin)['session_id'])")

curl -s -X POST $BASE/sessions/$SESSION/case \
  -H 'Content-Type: application/json' \
  -d '{"primary_path": "ieee14_full.xlsx"}'

curl -s -X POST $BASE/sessions/$SESSION/disturbances \
  -H 'Content-Type: application/json' \
  -d '{"disturbances": [{"kind": "fault", "bus_idx": "4", "tf": 1.0, "tc": 1.1, "xf": 0.05, "rf": 0}]}'

curl -s -X POST $BASE/sessions/$SESSION/pflow \
  -H 'Content-Type: application/json' -d '{}'

curl -s -X POST $BASE/sessions/$SESSION/tds \
  -H 'Content-Type: application/json' -d '{"tf": 5.0}'

curl -s -X DELETE $BASE/sessions/$SESSION
```

These commands are for a POSIX shell. On Windows, use the Python client below, or `Invoke-RestMethod` in PowerShell.

A session is one open case in its own process. You create it, load a case into it, add disturbances, run a power flow and then a simulation, and close the session when you are done. A request with a JSON body needs the `Content-Type: application/json` header, or the server answers 422.

The repository has a Python client that uses only the standard library, `examples/tensa_client.py`. Copy that one file next to your script:

```python
from tensa_client import TensaClient

client = TensaClient("http://127.0.0.1:8000")
with client.session() as s:
    s.load_case("ieee14_full.xlsx")
    s.add_fault(bus_idx="4", tf=1.0, tc=1.1)
    print(s.run_pflow()["converged"])
    print(s.run_tds(tf=5.0)["converged"])
```

The [API guide](api.md) explains the routes, the errors and the streaming protocol, and the [route reference](reference/api.md) lists every one of them.

## Where next

- [UI tour](ui-tour.md): what each part of the window does.
- [Concepts](concepts.md): sessions, the workspace, and the rule about when a case can be changed.
- [Troubleshooting](troubleshooting.md), if a step above did not go as described.
