# Engines

TENSA has four engines behind one interface:

| Name | Engine |
|---|---|
| `andes` | ANDES 2.x, in Python |
| `sienna` | PowerSystems.jl, PowerFlows.jl, PowerSimulationsDynamics.jl and PowerSimulations.jl, in Julia |
| `pandapower` | pandapower 3.5, in Python |
| `veragrid` | VeraGridEngine 7, in Python |

You open or build a system once, and TENSA holds it in a form of its own. Opening, editing and saving use no engine, so a system no engine could run opens and can be edited like any other. An engine comes in when you run an analysis: TENSA makes that engine's model of the system as it stands then, and makes it again after a change.

TENSA looks at what the case holds and lists the analyses it can run: a case with no dynamic models gets no time-domain simulation, and one with no generator costs gets no optimal power flow. Each entry of the list says what is missing, and choosing it shows a field for every value to fill in. When you run an analysis you choose the engine, or several of them, and with several their answers are compared beside the results.

[Analyses](reference/analyses.md) lists every analysis with the engines that run it, what a case needs for it and its options.

## Running an analysis

In the UI, the **Analysis** tab of the right sidebar has the list. Pick an analysis, tick the engines, set its options and run it. The answers open in the **Analyses** tab of the Results bar, under the diagram, with the differences between the engines first. The [UI tour](ui-tour.md#the-analysis-tab) goes through it.

Over HTTP, `GET /api/sessions/{id}/analyses` answers the same list for the open case, and `POST` on the same path runs one:

```bash
curl -s -X POST $BASE/sessions/$SID/analyses \
  -H 'Content-Type: application/json' \
  -d '{
    "routine": "pflow",
    "engines": ["andes", "pandapower", "veragrid"],
    "options": {"tolerance": 1e-8},
    "engine_options": {"pandapower": {"method": "iwamoto"}}
  }'
```

`options` hold for every engine and `engine_options` for one. The answer has one entry of `outcomes` per engine, in the order you asked, and `comparisons` with the first engine that has a solution. One that ran and found none is in `unsolved`, with what it says of it, and in no comparison. An engine that fails has its reason in its own entry, and the others keep their results. The first run of an engine waits while it loads, up to a minute; `POST /api/sessions/{id}/analyses/engines` with `{"engines": ["veragrid"]}` starts it ahead, as the page does when you tick it. The request answers when the last engine is done. Until then `GET /api/sessions/{id}/analyses/{routine}/so-far` has the results of the engines that have finished and names the others in `waiting`; the page shows each result the same way, as it comes. An agent has the same calls as MCP tools ([Agents and MCP](agents.md)).

## How a case is translated

The case that is open is written once in a form no engine owns, the case document: buses, branches, generators, loads and shunts with their units, and the dynamic models. Every engine reads it from there or from a file written from it. Elements keep their [keys](#element-keys), so a bus or a line is the same one in every answer.

Engines differ in what their data can say, and TENSA converts what differs: the base of an impedance, the rated voltage of a transformer, a load that depends on the voltage, bus numbers a file format has no place for. What cannot be converted is named in the notes of the run.

## Saving and exporting

**Save system** writes the TENSA workbook (`.xlsx`), which holds the whole case. **Export** writes a copy in that or another format: `GET /api/export-formats` lists the formats with what each keeps and leaves out, and `POST /api/sessions/{id}/export` writes one.

| Format | Files | Read by |
|---|---|---|
| `tensa`, the TENSA workbook | `.xlsx` | TENSA, for every engine |
| `xlsx`, the ANDES workbook | `.xlsx` | ANDES |
| `andes-json` | `.json` | ANDES |
| `psse` | `.raw`, and `.dyr` with dynamic models | ANDES, Sienna, VeraGrid |
| `matpower` | `.m` | ANDES, Sienna, pandapower, VeraGrid |
| `pandapower` | `.json` | pandapower |
| `veragrid` | `.veragrid` | VeraGrid |
| `sienna`, a system of PowerSystems | `.json`, with `_metadata.json` and, for a case with load profiles, `_time_series_storage.h5` beside it | Sienna |
| `tensa-case`, the case document | `.tensa.json` | TENSA, for every engine |

The notes of an export say where the file differs from the case, with the elements each note is about. The files of other programs differ in these ways:

- A RAW file has a rating for each branch but no cost curves, angle limits or time series. It has an id of two characters for each element, so a longer one gets a new id. A switched shunt keeps its steps where they are of susceptance only.
- A MATPOWER file has one demand and one shunt at each bus and no ids. The part of a load drawn at constant impedance goes into the shunt of its bus. The part drawn at constant current is written as constant power, so the solution of the file is not quite that of the case.
- Neither has a place for the charging of a transformer that is off its nominal ratio (RAW) or for the conductance of a branch (MATPOWER). These are written as shunts at the buses, which gives the same network.
- A file of PowerSystems keeps what its types have no field for in the `ext` of each component. TENSA reads it back from there; other programs do not. Keep the files together, because the first one names the others.
- pandapower takes one voltage dependence for the loads of a bus, the mean by power, which gives the same sum.
- RAW, MATPOWER, pandapower and VeraGrid files cannot tell a load the case says is constant power from one it says nothing of. Both come back with nothing said, and a time-domain run then takes both as constant impedance. The notes name the loads that lose the statement. The other formats keep it.

## Installing an engine

ANDES comes with TENSA. The others are extras:

```bash
pip install "tensa[pandapower,veragrid]"
```

Sienna needs `pip install "tensa[sienna]"`, Julia 1.13 (on `PATH` or in `TENSA_JULIA`) and a run of `tensa warm-cache --engine sienna`, again after a TENSA upgrade. Some studies of pandapower are solved by PowerModels and need that Julia as well.

`GET /api/engines` lists every engine with its versions, what it can do and, for one that cannot start, the reason. It needs no session and loads no engine. An engine that is not installed still shows in the UI, with that reason.

## Which engine runs

A session has no engine. It holds one system, and every request that calculates something takes an optional `engine`:

```bash
curl -s -X POST $BASE/sessions/$SID/pflow \
  -H 'Content-Type: application/json' \
  -d '{"engine": "sienna"}'
```

The routes that answer a `GET` take it as a query parameter (`?engine=sienna`). Left out, it is the first of `andes`, `sienna`, `pandapower` and `veragrid` that has the operation and is installed, so it depends on what the server has. The answer names the engine that ran. A script that has to run in the same engine everywhere names it.

A read of what an earlier run left (the participation factors of a mode, the state matrix, the operating point) takes the engine of the last such run. After a change of the case it is refused with a sentence that says so, since those results are of another system.

Disturbances belong to the system too. You add one once, and every engine that runs a simulation goes through the same list. An event an engine cannot do is named in the notes of its run or refused, never skipped in silence.

An engine may have no equations for a dynamic model of the case, or none that can be relied on. A run that needs the models is then refused with a 422 that lists them, and with `"leave_out_unsupported": true` it goes without them. PowerSimulationsDynamics builds a unit whole: a converter with its electrical and plant control, a controller with its machine. A unit that has only a part of that is refused in Sienna in the same way, with a sentence that names the kinds it needs beside the ones it has. A unit VeraGrid cannot put together is refused there in the same way.

A generator left without a model gives the active and reactive power it starts from, and once its voltage is below 0.7 of what it was at the start, less by the square of the voltage. The rule is the same in ANDES, Sienna and VeraGrid, and the notes of the run name the generators. Constant power alone has no solution close to a fault, because the current grows without end as the voltage falls. A part of the network in which every generator is left without a model is refused with the switch on too, since nothing there sets the frequency. A generator the case itself gives no dynamic model is another matter: ANDES holds its voltage, and Sienna and VeraGrid refuse the run until it has one.

A generator takes one model that stands for it (a machine, a converter or a distributed source). A second one is accepted only where the shares of the two (`gammap` and `gammaq`) add up to no more than 1, and a case that comes with more is told of in what its dynamic analyses need.

These routes take any system. The engines that have each are in brackets:

- **Network matrices** (`sienna`, `pandapower`, `veragrid`). `GET /api/sessions/{id}/network-matrix?kind=ptdf|lodf|ybus|incidence` builds the matrix, per unit on `base_mva`, with its axes in TENSA keys. The dense kinds answer `values` row by row; `ybus` answers its nonzero `entries` as `{row, col, re, im}`. Circuits between the same two buses share one row, and `notes` names them. `GET /api/sessions/{id}/ybus` is the admittance matrix ANDES builds.
- **AC power flow in Sienna.** `POST /api/sessions/{id}/pflow` with `"engine": "sienna"` takes the AC solvers of PowerFlows as `method`: `newton` (also `ac`, the default), `trust_region`, `levenberg_marquardt`, `robust_homotopy` and `gradient_descent`. All of them solve the same equations to the same tolerance from the voltages of the case, and one that does not get there answers `converged: false`. Gradient descent needs far more iterations than the others. `enforce_q_limits` holds the generators of a voltage-controlled bus to their reactive limits; the answer's messages name the buses that were held.
- **DC power flow in Sienna.** The same request takes `method`: `dc` or `ptdf-dc`, PowerFlows' `DCPowerFlow` and `PTDFDCPowerFlow`. A DC result has the AC result's shape with every reactive power null and every voltage at 1 pu, which is what the DC equations take it to be, and says its method in `settings`.
- **Economic dispatch** (`sienna`). `POST /api/sessions/{id}/dispatch` solves the one-period economic dispatch of the case with PowerSimulations and HiGHS, or with Ipopt where HiGHS stops with an error on quadratic costs (a note of the answer says so). The body is `{"network_model": "copper_plate"|"dc"|"ptdf"|"ac", optional "duals": false}`. With `network_model` `ac` the model holds the full AC power flow equations, solved with Ipopt, and the answer also carries the bus voltages and angles, the generator reactive powers, the branch flows at both ends and the losses. Every bus is then held to the voltage limits of the case; optional `v_min_pu` and `v_max_pu` are those of the buses the case gives none, and a bus left without a limit is a 422. The answer carries `objective_check_per_h` (the cost as MATPOWER counts it, recomputed from the dispatch and the file's gencost, every unit's constant term included), `objective_per_h` (the solver's objective, which leaves the constant terms out) and `fixed_per_h` (the sum of the constant terms, the difference between the two), generators keyed by neutral key, and every slack variable past 1e-6 MW. The bus shunts of the case are in every network model, circuits in parallel each keep their own flow and rating, and a phase shifter has its angle in the `dc` and `ac` models (`ptdf` refuses such a case). In the `dc` model the angle across a line is held to the limits of the case, and no other limit of an angle is added. The `dc` model has the branch of a DC power flow, 1 / (x · ratio), as the other engines have.
- **Unit commitment** (`sienna`). `POST /api/sessions/{id}/uc` commits and dispatches the case over a horizon at a resolution with PowerSimulations and HiGHS. The body is `{"network_model": "copper_plate"|"dc"|"ptdf", "horizon_h": 1..168, "resolution_min": 15|30|60, "series": one positive load factor per period, optional "overrides": {gen:<bus>-<id>: {"startup_cost", "min_up_h", "min_down_h", "must_run"}}}`. Every generator starts off, so one on in the first period pays its start-up, and each is held to the ramp rate its `op` block publishes. The answer gives each period's on/off and MW per generator, the cost split into energy, start-up, shut-down and fixed, the solver's objective beside the recomputed cost, and slacks.
- **A day in two stages** (`sienna`). `POST /api/sessions/{id}/sim` runs a PowerSimulations simulation of one day: a day-ahead unit commitment at hourly resolution, then a real-time economic dispatch every 15 minutes held to that commitment (a generator the day-ahead stage left off runs at 0 MW in real time). The body is `{"load_profile": 96 factors of each load, one per 15 minutes, "network_model": "copper_plate"|"dc"|"ptdf"}`; the day-ahead stage sees each hour as the mean of its four quarter-hours. The answer gives, per stage, each generator's MW per step, the day-ahead on/off per hour, the cost of each stage recomputed from its dispatch and the file's gencost, and slacks.
- **Dynamic lines and inverters** (`sienna`). A TDS request that names `sienna` may carry `ext_sienna`: `dynamic_branches` turns branches into PSID `DynamicBranch` and the run reports each one's current at both ends (`i_from|<key>`, `i_to|<key>`); `inverters` gives a generator with no dynamic model one of two PSID inverters, `gfl-omib` (grid following) and `gfm-omib` (grid forming), each a parameter set PSID 0.16.2 itself tests. Another engine refuses the block with 422.

```json
{"engine": "sienna", "ext_sienna": {"dynamic_branches": [{"target": "branch:7-8-1"}],
                                    "inverters": [{"target": "gen:2-1", "parameter_set": "gfl-omib"}]}}
```

## An operation an engine lacks

A request that names an engine without the operation is refused before anything starts: a 409 problem document (category `engine_unsupported`) whose `detail` names the operation, the engine and the engines that have it, which are also in `engines_with_op`. An engine that is not installed is a 409 as well, with the reason and how to install it. `GET /api/engines` lists the operations of each.

## Element keys

Every element has a `key` built from the case, unique in it and the same in every engine that loads it: `bus:7`, `branch:7-8-1`, `gen:1-1`, `load:7-1`, `shunt:7-1`, and `gen:1-1/machine` for a dynamic model of a unit. `idx` is the id the open case shows for an element, and the results of every engine use it.

Keys are those of the case document, which every engine is handed. ANDES's PSS/E reader discards the circuit id of a branch and the id of a load or shunt, so TENSA reads the identity columns of a `.raw` or `.m` file itself (bus numbers, ends, ids, in file order). No engine invents an id.

`GET /api/sessions/{id}/keys` returns the whole map both ways. Every `TopologyEntry` carries `key`, and a power flow result carries `keys`, per kind, mapping the stringified `idx` of each result entry to its key.

## Comparing the engines

Three routes need no session and work on results documents, the engine-neutral form of a result (`tensa_results: 1`).

- `POST /api/results/convert` turns one engine result into a results document. The body is `{"kind": "pflow"|"tds"|"eig"|"dispatch", "engine", "result", optional "versions", "study", "keys", "status"}`; the answer is `{"document", "skipped", "notes"}`.
- `POST /api/compare` takes two results documents (`{"reference", "comparison", optional "tolerances"}`) and answers the power flow comparison first (a dynamic difference that starts from a different operating point is reported as that, with `operating_point_differs`), then per series the largest and the time-weighted RMS difference over the overlap of the time ranges with the swing of the reference, then the eigenvalues matched as modes. Differences are comparison minus reference, wrapped to [-pi, pi) for radians. Unmatched keys and modes are listed, never ignored. Bus and rotor angles are compared relative to the mean angle of the middle half of their island, because every engine measures angles from a frame of its own; a frequency that differs shows in the rotor speeds. The step in which a fault or a switching falls is left out of the series: a voltage jumps there, and one engine has its samples 0.1 ms around the jump where another has them a whole step apart. The instants come from the `study` of the documents and are listed as `events` in the answer. `covered` is set when the two were compared over less than the run that was asked for (`options.t_end` of the `study`, or the longer of the two), with the instant the comparison ends at and the one each document ends at.
- `POST /api/studies` runs one study on several engines: `{"case": {"primary_path", "addfiles"}, "engines": ["andes", "sienna"], "study": {"tensa_study": 1, "routine", "options", "load_model", "disturbances", "record"}, optional "tolerances"}`. It opens the case once, runs the study on each engine, closes the case, and answers `{"outcomes", "comparisons"}`: each engine's results document, or its refusal for a routine it lacks, and each engine after the first compared against it as `POST /compare` answers. A study past 1800 s over all engines is 504.

A worked example, Kundur with a bus fault on ANDES and Sienna. Sienna has no EXDC2, the exciter of `kundur_full.dyr`, so the study uses a copy of it that keeps the four GENROU records only (`kundur_genrou.dyr`, made by hand in the workspace):

```bash
curl -s -X POST $BASE/studies \
  -H 'Content-Type: application/json' \
  -d '{
    "case": {"primary_path": "kundur.raw", "addfiles": ["kundur_genrou.dyr"]},
    "engines": ["andes", "sienna"],
    "study": {
      "tensa_study": 1,
      "routine": "tds",
      "options": {"t_end": 5.0},
      "load_model": "impedance",
      "disturbances": [{"kind": "bus_fault", "bus": "bus:8", "t_on": 1.0, "t_clear": 1.1, "r_pu": 0, "x_pu": 0.05}],
      "record": [{"quantity": "rotor_speed", "of": "gen:*"}]
    }
  }'
```

In the UI, an analysis run on several engines has these comparisons in the **Differences** part of its answer: a sentence for each engine, a table of what is outside the tolerances and, for a time-domain simulation, a plot that draws the engines together. **Compare results**, in the command palette and in the export menu of the plot, compares two finished runs of the open session, or two results documents from files, and can lay the series of a row over the plot.

## Fidelity

Every dynamic model of a case has a state in each engine that runs dynamics:

- `exact`: the engine has the model and a like-for-like run agreed with ANDES within the comparison tolerances.
- `known-difference:<id>`: the engine has the model and a registered entry says how it differs.
- `unverified`: the engine has the model and nobody has compared it yet. This is where every model starts.
- `unsupported`: the engine has no such model; `handling` says what a run does about it (`refused`, `dropped`, or `substituted:<model>`).

`GET /api/sessions/{id}/fidelity?engine=sienna` lists the elements that are not `exact` in that engine, one entry per dynamic model, keyed by unit and role (`gen:1-1/governor`), sorted by key. The audits run ANDES and Sienna against each other, so a case whose models are all common ones answers an empty list. A run of a case with `unsupported` elements is refused unless it is asked to leave them out.

The models ANDES and Sienna share were audited like for like on PowerSimulationsDynamics' own PSS/E benchmarks (one small case per model, with PSS/E's results), each run in the two with the same disturbance and compared through `POST /compare` (`server/tests/integration/test_model_audits.py`):

| Model | Outcome | Largest rotor speed difference (pu) |
|---|---|---|
| GENROU | `exact`; the electromechanical modes are equal | 2.0e-7 |
| GENCLS | `exact`; modes equal | 9.3e-7 |
| SEXS | `exact` | 8.1e-7 |
| IEEEST | `exact` | 1.9e-7 |
| ESST1A | `exact` | 6.0e-6 on a swing of 7.7e-3 |
| ESAC1A | `known-difference:esac1a-rate-feedback` | 5.7e-4 |
| EXAC1 | `known-difference:exac1-transducer` | 1.0e-4 |
| EXST1 | `known-difference:exst1-output-limiter` (modes equal) | 4.5e-4 |
| GAST | `known-difference:gast-torque` | 1.5e-5 |
| HYGOV | `known-difference:hygov-torque` | 1.4e-5 |
| TGOV1 | `known-difference:tgov1-torque` | 1.0e-5 |
| REGCA1, REECB1, REPCA1 | `unverified` | 3.7e-8 |

The converter chain stays `unverified`: its runs agree, but its case has no electromechanical mode, and the converter's own eigenvalues differ between the engines (ANDES -50.0 ± 4.40j, Sienna -45.2 ± 8.70j) for a reason not yet found. The runs were made at a step of 1/480 s in ANDES and 1/240 s in Sienna: at Sienna's default largest step of 1/30 s the step error alone is 3.0e-5 pu of rotor speed on the GENROU case.

The known differences live in `server/src/tensa/engines/known_differences.json`, one entry each, and `server/tests/integration/test_known_differences.py` reproduces each one's evidence (`test_known_differences_veragrid.py` for those with VeraGrid). Two are between ANDES and VeraGrid, in the models of a converter: VeraGrid's low voltage logic acts on the order of the active current and ANDES's on the current itself, and ANDES divides the power orders of a REECB1 by the voltage where VeraGrid divides by the measured one. Three are in the models of ANDES 2.0.0 (the ESAC1A rate feedback is computed and never subtracted and its regulator output is never limited, the EXAC1 voltage transducer is bypassed, the EXST1 limiter tests the wrong signal) and three are the torque a turbine model hands the machine (Sienna P_m / ω, ANDES P_m; ANDES's HYGOV also integrates with a gain that does not depend on its Tr). The first entry, as the register holds it:

```json
{"id": "tgov1-torque", "model": "TGOV1", "engines": ["andes", "sienna"],
 "summary": "Sienna hands the machine a torque of P_m / omega; ANDES and VeraGrid hand it P_m.",
 "effect": "Sienna is more damped: equivalent to D raised by P_m0 (machine base) on the unit in ANDES.",
 "small_signal": true,
 "evidence": "Kundur, GENROU + TGOV1: ANDES with D = P_m0 reproduces Sienna's eigenvalues to four digits.",
 "check": "server/tests/integration/test_known_differences.py::test_tgov1_torque"}
```

ANDES 2.0.0 reads the columns of an `ESAC1A` or `ESST1A` record of a `.dyr` file in an order other than PSS/E's. TENSA puts the file's values back when it opens the case and says so in the Messages log, so ANDES runs those exciters as PSS/E and Sienna do.

A stabiliser record can switch its filter off with zeros, as ANDES's IEEE 14 and IEEE 39 cases do. ANDES 2.0.0 then gives the filter a mode of its own near +1 1/s that moves the others, so TENSA reduces such a case exactly instead. PowerSimulationsDynamics has no solution for the block, so Sienna gives it a lag of 0.01 ms for the eigenvalues, and two of 0.1 ms in a time-domain run, whose solver would stop at a switching otherwise. The notes of the result say so. The lags add modes near -100000 1/s and move those of the machines by less than 0.001 1/s.

An eigenvalue analysis linearises at the power flow of the case as it stands, in every engine. A time-domain run before it changes nothing in it.

An entry needs a test that reproduces its evidence. A model only Sienna has stays `unverified` until it is checked against a published result.

## How the engines agree

Measured agreement, with the case each number belongs to.

Power flow, through the real API (Phase 4 report):

| Case | V (pu) | Angle (rad) | Branch P / Q (MW / MVAr) | Generator P / Q |
|---|---|---|---|---|
| kundur | 3.4e-7 | 1.1e-6 | 6.6e-4 / 8.2e-4 | 6.5e-4 / 8.2e-4 |
| ieee39 | 2.5e-7 | 1.7e-7 | 3.3e-4 / 4.1e-3 | 1.8e-4 / 3.9e-3 |
| case14.m | 6.0e-8 | 1.2e-7 | 6.3e-5 / 6.5e-5 | 7.9e-5 / 1.2e-4 |

At the level of the Julia module the comparison also covers ieee14, wscc9, npcc and wecc: at most 3e-6 pu and 9e-6 rad. The engines are held to each other at 2e-5 pu and 2e-5 rad on the power flow.

Time-domain, ANDES and Sienna on Kundur with its machines alone (the GENROU records of `kundur_full.dyr`) and the same bus fault: rotor speeds agree within 5e-6 pu on a 9e-3 swing over the whole run; once the fault is cleared, bus voltages within 2.3e-4 pu and bus angles relative to the reference within 4.5e-4 rad. Absolute angles are not compared: each engine lets them drift with frequency in its own frame. Through `POST /studies` on Kundur with GENROU only and a bus-8 fault, the rotor speeds of ANDES and Sienna agree to 2e-5 pu.

Example cases under the cross-engine check: IEEE 30 and IEEE 57 agree to 1.5e-7 and 7.4e-7 pu; RTS 24, RTS-GMLC and ACTIVSg200 pass at the decision-30 tolerances; IEEE 118 and 300 agree to 3.1e-7 and 1.3e-6 pu and pass with a losses tolerance of 2e-3 and 5e-3 MW, as PowerNetworkMatrices holds the admittance matrix in single precision. The PEGASE files give three and six branches a phase shift with a ratio of 0, which MATPOWER takes as 1. Each is opened as a phase shifter, so both engines solve it with the shift: ANDES and Sienna agree to 2.7e-7 and 4.3e-7 pu and 2.2e-7 and 2.4e-6 rad.

Operations, MATPOWER case14: the DC OPF at the published 7642.59 $/h and the AC OPF at the published 8081.53 $/h.

Dynamic lines and inverters, on Kundur with circuit 7-8-2 tripped at 0.1 s and 7-8-1 dynamic: bus 8's voltage agrees with the static run to 1.2e-7 before the trip, differs by up to 2.8e-3 in the milliseconds after it and agrees to 4.7e-5 from 0.5 s on; an inverter on bus 2's generator holds its 700 MW through a 1 s run.

## Limits a user meets

- **First-use delay.** Julia starts with the first analysis a session runs in Sienna, never in the server process. On a Windows laptop with Julia 1.13.4 the first power flow of a session took 17 to 23 s with that start, and the first eigenvalue analysis, time-domain run, optimal power flow or unit commitment about 20 to 55 s; the next run of the same kind takes under a second where the solution itself is quick. That is with the engine's own Julia modules compiled, which `tensa warm-cache --engine sienna` does as its last step. Without them Julia compiles each function at its first use, in every session, and the same first runs took 2 to 5 minutes; `GET /api/engines` then has a `slow_reason` with the command. `tensa warm-cache --engine sienna` also installs and precompiles the environment once; `tensa serve` never starts it on its own, and until it has run the engine is reported as not available, with the command to run.
- **Dispatch, unit commitment and the two-stage day need the cost and the active power limits of every generator in service.** A PSS/E `.raw` file carries no costs; `POST /api/sessions/{id}/analyses/fill` or an edit puts them in the case. A case without them is refused with 422 before Julia runs. A branch the case gives no rating has no limit in any of them.
- **A time-domain or eigenvalue run in Sienna needs a dynamic model on every generator in service.** PowerSimulationsDynamics has none for a generator that is only a power and a voltage. The analysis page says which generators lack a machine and offers a classical one. The `ext_sienna` inverter block gives such a generator a PSID inverter instead.
- **`flat_start: false` is refused** under Sienna, as every power flow option it does not have; the UI sends it only when the user sets it.
- **Nothing has to be run first.** A dynamic analysis solves the AC power flow it starts from, in every engine, so a DC power flow or another setting used before it changes nothing.
- **A disturbance that would island the system** is reported as unsupported for Sienna before the run: a `NetworkSwitch` takes a whole admittance matrix and PSID refuses one that splits the network. Whether it would is decided on the network as it is at that time, so a branch that was closed again no longer counts as out.
- **What a Sienna run can go through** is the study document's `branch_trip`, `branch_close`, `bus_fault`, `gen_trip`, `load_step` and `setpoint`, any number of them in one run, and a `set` of what stands for one of these: `in_service` of a branch, a generator or a load, `p_mw` and `q_mvar` of a load, `r_pu` and `x_pu` of a branch, `angle_deg` of an infinite bus. PowerSimulationsDynamics changes no other parameter during a run and brings no generator back, and a request for either is refused.
- **A model that starts beyond its limit.** A time-domain run and an eigenvalue analysis start at the power flow, which knows nothing of the ceiling of an exciter or the valve of a turbine. Where it asks more of a model than the limit in the case allows, the answer names the model, where it starts and its limit, and says what the engine did: ANDES moves the limit to the start for that answer, VeraGrid keeps the limit, so the unit leaves the power flow although nothing acts on it, and Sienna refuses a governor there. Change the limit, or the voltage or the power of the unit, and every engine starts at rest.
- **A load step** gives the new powers in MW and MVAr at the voltage the load starts from. A load then draws them as it varies with the voltage: with the square of it where it is a constant impedance, and in the shares it had where the case gives it some.
- **A solar plant in VeraGrid.** VeraGrid takes a REECB1 with some values only, and TENSA asks nobody to change a plant for that. Constants that a flag leaves in no equation go to it as 0. Where a value that does act is not taken (`Vref0`, or `Ki` of the plant control), the REECB1 is run as a REECA1 with the same constants, by the conversion WECC published when it retired the REEC_B. A plant control with `Fflag` 0 gets `Kpg` and `Kig` of 0, since VeraGrid would go on controlling the active power with them. The case keeps its models, and the notes of the run name each unit this was done for.
- **What a load is in a time-domain run or an eigenvalue analysis** is the same in ANDES, VeraGrid and Sienna. With nothing asked, or with `load_model: "as-case"` where a request takes it, a load follows the shares of constant impedance, current and power the case gives it, and a load with none is a constant impedance. `impedance` or `power` makes that of every load, those with shares too. The power flow does not change: the shares are of the power each load draws at the voltage the power flow found. A note of the result names the loads that follow shares, or whose shares are not used. A motor or a composite load keeps its own model.
- **A setpoint** has a `value` and a `method` (`=`, the default, or `+`, `-`, `*`, `/`), applied to the reference the device holds when the run starts. `p_ref` and `q_ref` are per unit of the system base, `v_ref` per unit of the bus voltage, `omega_ref` per unit. An exciter's reference holds its steady error, so its absolute value is the engine's own and a step (`+`) is what engines can be compared on. A reference that no model of the generator reads is refused by name.
- **PSID's own docs call the validation of its small-signal results work in progress**; every cross-engine `eig` comparison shows that note.
