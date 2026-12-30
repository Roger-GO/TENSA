# Analyses on any engine

This is the contract for running an analysis on any engine that has it. It adds to
`spec.md` and wins over it where the two differ.

## 1. The idea

A case is opened or built once, in one session. TENSA reads what the case holds and says
which analyses it is ready for. Each analysis names the engines that can run it, and the
user runs it on one of them or on several. When more than one engine ran the same
analysis, the comparison is shown with the results. It is not a place of its own.

The case has one neutral form, the case document (`engines/case_doc.py`), in which every
element has a key. An engine gets the case translated from that form and answers in keys.

## 2. Home engines and analysis engines

- A **home engine** opens case files, holds the session's case and takes its edits:
  `andes`, `sienna`. `HOME_ENGINES` in `engines/ops.py` lists them.
- An **analysis engine** runs analyses on a translated case and opens no file for the user:
  `pandapower`, `veragrid`. `POST /sessions` with one of these answers 422 and says so.

`ENGINE_NAMES = ("andes", "sienna", "pandapower", "veragrid")`. No engine is a default, a
reference or an add-on in anything a user reads.

## 3. Side sessions

An analysis asked for through `POST /sessions/{id}/analyses` never runs in the session that
holds the case. It runs in a **side session**: a worker of its own for one engine, owned by
the home session, loaded with a copy of the case as it stands with its edits. So an
analysis neither changes nor locks the open case, and several engines run at once.

- A home session has at most one side session per engine. It is made on first use, kept,
  loaded again when the case has changed, and closed with its home session.
- Side sessions are not in `list_sessions` and do not count towards `max_sessions`. The
  idle reaper leaves one alone while its home session lives.
- The case has changed when the fingerprint of the exchange (section 4) differs.

## 4. The exchange

The home worker's op `export_exchange` with args `{"directory": str}` writes the case for
other engines into `directory` (a folder in the session's scratch folder) and answers

    {"document": <case document>, "raw": "<path>", "dyr": "<path>" | null,
     "matpower": "<path>" | null, "native": {"path", "addfiles", "has_events"} | null,
     "fingerprint": "<sha256 hex>", "notes": [str]}

- `raw` (PSS/E v33, `engines/doc_raw.py`) and `matpower` (`engines/doc_matpower.py`) are
  written from the case document, never from an engine's own objects. They carry the bus
  numbers, circuit ids and device ids the keys are made of, so an engine that reads them
  arrives at the same keys. `matpower` is null for a case without costs.
- `dyr` is written by `core/dyr_writer.py` for ANDES, with the document's generator ids, and
  is the case's own `.dyr` for Sienna. It is null for a case with no dynamic model.
- `native` is what the home engine itself opens again: the case's own files when the case
  has no edit; else the `raw` and the `dyr` when those leave nothing out; else, for ANDES,
  an xlsx copy. `has_events` says whether those files hold events that act in a run.
- `fingerprint` covers the document without its `source`, and the bytes of `dyr`.
- `notes` says, one sentence each, everything the files leave out.

How each engine takes it: the home session's own engine through `load_case` on `native`;
otherwise `andes` and `sienna` through `load_case` (`path` = raw, `addfiles` = [dyr]), and
Sienna takes `matpower` for `opf`, `uc` and `sim`. `pandapower` and `veragrid` take the op
`load_exchange` with the whole answer as its args: pandapower builds its network from the
document, VeraGrid reads `raw` and `dyr`, and `matpower` for `opf`.

## 5. The analyses

`engines/analyses.py` holds the table as data.

| routine | engines | needs | compared |
|---|---|---|---|
| `pflow` | andes, sienna, pandapower, veragrid | network | yes |
| `dcpf` | sienna, pandapower, veragrid | network | yes |
| `eig` | andes, sienna, veragrid | network, dynamics | yes |
| `tds` | andes, sienna, veragrid | network, dynamics | yes |
| `opf` | sienna, pandapower, veragrid | network, costs | yes |
| `short_circuit` | pandapower, veragrid | network, machine-impedance | yes |
| `matrices` | sienna, pandapower, veragrid | network | yes |

Needs: `network` is a bus, a branch or a generator beyond a bare bus, and one generator in
service; `dynamics` is a dynamic record of role machine or plant for at least one generator
in service; `costs` is `op.cost`, `op.p_min_mw` and `op.p_max_mw` on every generator in
service; `machine-impedance` is a subtransient reactance for at least one generator in
service (`GeneratorRecord.x_subtransient_pu`, on the machine base); `ratings` is a rating on
at least one branch in service; `areas` is buses in two areas.

These are the kinds of data an example case is said to hold. What an analysis waits for on a
case is worked out by the rules of `engines/needs.py`, one row for each thing that can be
missing: how to find it, the analyses and the engines it matters to, and the option that brings
it (`RULES`), and what is taken where the case says nothing (`ASSUMED`). A rule every engine of
an analysis has is `missing` and stops it. One that some engines have, or that only an option
brings, is `conditional`: the analysis is ready, and the list says for whom it is not.

These seven have an op of their own. Every other analysis is a **study**: a row of
`ROUTINES` in `engines/routines.py`, answered by the one op `run_routine` (section 10). The
list a user sees is both, in the order of `ANALYSES`.

`GET /sessions/{id}/analyses` answers `{"analyses": [...]}`, for each routine in the table's order:

    {"routine", "label", "group", "description", "study": bool,
     "ready": bool, "missing": [<need>], "conditional": [<need>], "assumed": [<need>],
     "comparable": bool,
     "options": [<option>],
     "engines": [{"engine", "available": bool, "reason": str | null, "options": [<option>],
                  "choices": {option: [the choices this engine has]}}],
     "summary": [<column>], "tables": [<table>], "curves": [<curves>]}

An option is `{"name", "label", "kind", "unit", "default", "required", "minimum", "maximum",
"choices", "help", "columns", "of", "typical", "choice_labels", "case_choices", "from_case",
"rows_of"}` with the kinds of `OptionKind`; the client draws its form from them and knows no
analysis by name. `of` is the kinds of element a key can name, so a form offers those alone, and
`case_choices` is what the open case has to choose from (its areas). `typical` is a usual value
for an option without a default: a form offers it and nothing takes it by itself, because a study
never runs on a number nobody gave. The columns of a table say the same of themselves (`Entry`),
and `required` there is checked for every row before an engine starts. The options of an engine (`ENGINE_OPTIONS`, for example
the solution method of its power flow) are the ones only that engine takes. `summary`,
`tables` and `curves` say what a study answers, and are empty for the seven others.

`missing` is empty when `ready`. `detail` is one plain sentence that says what the case
lacks and how to add it, for example "The case has no dynamic models. Open it with its
.dyr file, or add a machine to a generator." A need is

    {"need", "id", "detail", "enough": "one" | "all", "values": int, "engines": [str], "when",
     "count": int, "places": [{"key", "kind", "name", "field", "label", "unit", "sheet",
       "column", "why", "suggestion": {"value", "source"} | null, "now", "choice"}]}

A place is one value to fill in, and `label`, `unit`, `sheet` and `column` are the workbook's
(`engines/language/fill.py` reads them off `workbook.py`). The whole list gives the counts and
leaves `places` empty; `?routine=` answers one analysis with them. A `suggestion` is there when
the case itself, or a standard that is named, gives one, and nothing takes it but a person or
an agent that says so.

`POST /sessions/{id}/analyses/fill` takes `{"values": {key: {field: value}}, "routine"}` and
puts all of them in the open case or none (422 with `problems`). It is one edit of the
document, the op `fill` of the edit log, so one undo takes it back. After a run the engine's
system is built again from the document with the edits and the disturbances, and `reset` says
that the results before it are of the case as it was. A session whose engine keeps its own
edits (Sienna) has no such document to fill, which `can_fill` and `can_fill_reason` of the
list say. An engine that is not installed is listed
with `available: false` and the reason, which holds the command that installs it.

## 6. Running

`POST /sessions/{id}/analyses` takes

    {"routine", "engines": [str, ...], "options": {}, "engine_options": {"<engine>": {}},
     "load_model": null | "impedance" | "power",
     "disturbances": null | [study disturbance], "tolerances": {}}

`disturbances: null` means what acts in the open case: the case's own events (the
document's `events`) and the ones added in the session. A list, an empty one too, is all
that acts: events that a `native` file holds are switched off. It answers

    {"routine", "outcomes": [{"engine", "ran": bool, "seconds": float,
       "document": <results document> | null, "problem": <problem document> | null,
       "notes": [str]}],
     "comparisons": [<comparison of outcome n with the first outcome that ran>]}

The outcomes are in the order the engines were asked for. An engine that fails has its
problem beside the others' results and never hides them. The status is 200 when the
request was well formed, even if every engine failed; 422 for a routine or an engine that
is not in the table, or for a case that is not ready, with the `missing` list.

`options` hold for every engine and `engine_options` for one; both are checked with
`check_values` before anything starts, and one that does not fit is a 422 that names it.
`engine_options` of an engine that is not asked is a 422 as well.

The document of a study has its answer in `tables.study`, as `finish` made it. Its
comparison is `{"engine", "study": <answer of compare_answers>}` in place of the compare
document of the seven others.

`POST /sessions/{id}/analyses/rows` takes `{"routine", "option", "keys": [str, ...] | null}` and
answers `{"rows", "notes"}`: rows to begin from for an option with a `from_case` sentence, one for
each element named or for all in service of the kinds in `rows_of` (`engines/case_rows.py`). They
hold what the case knows (a relay picks up at 1.25 times the rating of its branch) and the usual
values, null where neither has anything, and the notes say what was worked out. Nothing runs.

A refusal, a status and a note name an option by its wire name, which is what a script sent. The
page puts the option's label there (`web/src/components/analyses/wording.ts`), for every option.

`compare_answers` gives each quantity its `scale`, the largest value either answer has of it, and
the page calls two engines in agreement while no difference is over a thousandth of that.

`POST /sessions/{id}/analyses/engines` takes `{"engines": [str, ...]}` and starts the side
session of each without a case, so that its packages load while the user fills in the form.
It answers at once with `started` and `not_started` (the reason by engine). A run needs no
such call before it, and the page makes it a second after an engine is chosen.

`GET /sessions/{id}/analyses/{routine}/so-far` answers, while a run goes, the outcomes of the
engines that are done, their `comparisons` and the engines in `waiting`. The `progress` of the
run's job moves with each engine. After the run it is a 404: the request has the whole answer.

## 7. Worker ops of the analysis engines

Both answer `load_exchange`, `list_keys`, `run_pflow`, `run_dcpf`, `run_opf`,
`run_short_circuit`, `network_matrix` and `export_case`. `veragrid` also answers `run_eig`
and `run_tds`. In every answer the idx of an element **is its key**.

- `run_pflow`, `run_dcpf`: the shape of `core.wrapper.results.PflowResult` as a dict, in
  the same units and signs as ANDES's answer, with `keys` mapping each key to itself.
- `run_eig`: the shape `run_eig` of the Sienna runtime answers.
- `run_tds`: `{"converged", "final_t", "status", "message", "versions", "traces":
  {"t": [...], "variables": [{"name", "values"}], "truncated": false}}`, named as in
  `engines/series_names.py` (`bus_v|bus:7`, `rotor_speed|gen:1-1`).
- `run_opf`: `{"converged", "status", "objective_usd_h", "network_model",
  "generators": [{"key", "p_mw", "q_mvar"}],
  "buses": [{"key", "v_pu", "angle_rad", "price_usd_mwh"}],
  "branches": [{"key", "p_from_mw", "loading_pct"}]}`; null where the network model has no
  such value.
- `run_short_circuit`: `{"fault_type": "three_phase", "method": str, "prefault": str,
  "buses": [{"key", "ik_ka", "sk_mva"}]}`: the initial symmetrical three-phase current.
- `network_matrix`: the shape the Sienna runtime answers for the same `kind`. The kinds, their
  axes and the engines that have each are `KINDS` of `engines/matrix_answer.py`: `ptdf`,
  `lodf`, `ybus` and `incidence` in the three, `yf`, `yt`, `bbus` (ABA) and `bf` (BA) in
  pandapower and VeraGrid, `otdf` (which needs `outage`, a branch) in pandapower alone and
  `adjacency` in VeraGrid alone. An engine lists those it has under `choices` in
  `GET /sessions/{id}/analyses`, and a run that asks it for another is a 422 before it starts.
- `export_case` with `{"path": str}`: writes the engine's own file.

A run that does not converge or that stops early is an answer with `converged: false`, the
time it reached and a sentence that says so. It is never an empty result and never raises.

## 8. Saving and exporting

`GET /export-formats` answers `{"formats": [...]}`, each `{"format", "label", "extensions", "read_by":
[engine], "available", "reason", "keeps": [str], "leaves_out": [str]}`.
`POST /sessions/{id}/export` takes `{"format", "filename", "overwrite": false}`, writes
into the workspace and answers `{"files": [str], "notes": [str]}`.

| format | files | read by |
|---|---|---|
| `xlsx` | .xlsx (what Save writes) | andes |
| `andes-json` | .json | andes |
| `psse` | .raw, and .dyr with dynamics | andes, sienna, veragrid |
| `matpower` | .m | andes, sienna, pandapower, veragrid |
| `pandapower` | .json | pandapower |
| `veragrid` | .veragrid | veragrid |
| `tensa-case` | .tensa.json (the case document) | none |

## 9. What the trials found

Measured with pandapower 3.5.6 and VeraGridEngine 7.0.4 against ANDES 2.0.0.

- VeraGrid takes a `.dyr` only through `FileOpenOptions(psse_dyr_file=...)`, and refuses a
  `.dyr` for a `.raw` older than version 33.
- VeraGrid gives models to the machines only. Every line, transformer, load and shunt has
  to be given its RMS model (`set_rms_model`), after every bus that has none was
  initialised (`initialize_bus_rms`), or the eigenvalues are wrong and nothing raises.
- VeraGrid takes a generator whose reactive limits are equal for one with fixed reactive
  power. `is_controlled` is set to True again, or the power flow is another one.
- A fault that is cleared in one step lands on a solution with zero voltages. The fault's
  susceptance is taken away in twelve steps one microsecond apart, each a fixed fraction of
  the last. `converged` is false after a run whose solver gave up, and the rest is NaN.
- The columns of a VeraGrid run are found by `results.uid2idx[results.vars_glob_name2uid[name]]`,
  never by the order of the names; a name with no entry in `uid2idx` has no column.
- With these, the modes agree (Kundur classical to four digits, Kundur with GENROU, EXDC2
  and TGOV1 0.6468 Hz against 0.6473, IEEE 14 within 0.03 rad/s) and so does a cleared
  fault on Kundur (relative angles within 2 degrees at a 1/120 s step).
- VeraGrid's first power flow takes about 20 s, while numba compiles.

Of ANDES:

- `Line.tap` is the ratio of the two bus voltages; `Vn1` only sets the base of the impedance.
  The document's `tap` is between the rated voltages.
- A `ZIP` load holds its power at the voltage of the power flow, the document at 1 pu.
  `load_step` still gives `p_mw` at the voltage the load runs at.
- A time-domain run switches off the static generators a machine replaces (`u.v`). The status
  the case has is in `u.vin`.
- Loads in a time-domain run read `Ppf` and `Qpf`, or `Req` and `Xeq`, never `p0` and `q0`.
  Their weights are fixed once `TDS.init()` has run.
- `IEEEG1`, `HYGOV`, `HYGOVDB` and `HYGOV4` do not read their `pref0`, and `REGF1`, `REGF2` and
  `REGF3` do not read `Pref` and `Qref`.
- A `Toggle` flips whatever the state is at its time.

Of the files:

- A bus number is 1 to 999997 in a RAW file, where a record that starts with 0 ends its section.
  `engines/file_numbers.py` renumbers a case that has others, and the keys stay.
- PowerSystems checks the type of every RAW field, so the metering code `CM` is an integer.
- An engine that reads a written file names a branch by its place in the file.
  `engines/exchange_names.py` gives the key back.

Of pandapower:

- A transformer's impedance is on the rated voltage of the second winding. The document has it
  on that of the first.
- `tolerance_mva` is compared with a mismatch in per unit.
- `runopp` holds an `ext_grid` at its set-point unless `controllable=True`.
- `net._ppc["internal"]` is that of an older run after any method but Newton's.

Of VeraGrid:

- Some power flow methods answer with a linear estimate when Newton's method fails, and say
  nothing. `newton_options()` turns that off.
- Its MATPOWER reader takes a cost with two coefficients for another curve.
- An EMT run needs a shell at every bus.
- Its state estimation reads the derivative of a measured current without its sign, and its
  decoupled solver works only with as many reactive readings as buses. Neither is offered. Each
  of the other solvers stops by a rule of its own, so `se.py` goes on until an undamped step is
  within the tolerance.

## 10. The studies

`engines/routines.py` holds them as data: `Routine` has the engines, needs, options and the
summary, tables and curves of the answer. The op `run_routine` of every engine takes
`{"routine", "options"}`, checks the options, calls `run(state, options) -> Answer` of
`engines/<engine>/routines/<routine>.py` and holds the answer to the row with `finish`:

    {"routine", "method", "converged", "status", "summary": {name: value},
     "tables": {name: [{column: value}]},
     "curves": {name: {"x": [], "lines": {<key>: []}}}, "notes": [str]}

A value that is not finite, or that the engine does not give, is null. Engines that have the
same study answer the same tables with the same units, so any of them can stand in for
another, and `compare_answers` compares two of them: per quantity the largest and the RMS
difference, the rows only one has, and what the two answer differently. Curves are read on
the first one's axis.

An option a study needs and the case cannot give (zero-sequence ratios, failure rates, a
load profile) is `required`. No engine fills one in.
