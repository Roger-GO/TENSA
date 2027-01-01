# The case document is the master of every system

Requirement (2026-12-30): every system, whatever file it was loaded from and also when it was built from nothing, is held in TENSA's own language. No engine owns it. Each engine is built from it, as far as that engine has a use for the data.

This replaces the "how a case reaches an engine" part of section 5 of `spec.md`, where the engine that opened a file kept the system and the document was written from it.

## Where it stands before this work

- The open system is an ANDES `System` (`Wrapper`) or a PowerSystems `System` (`SiennaState`), with a log of edits in that engine's terms.
- The document is written from it at each run or export. pandapower and VeraGrid are built from the document.
- A dynamic record of the document has the name of its model and no parameter. A device that is not a bus, a branch, a generator, a load, a shunt or a controller of a unit has no place at all.

## Rules

1. **Any case.** The language is generated from the full definitions of the engines (every model, every parameter, its unit, its base, its default, what it refers to). It is never a list of what the cases at hand happen to use. The example cases are test data.
2. **Nothing is lost without a word.** What a file holds and the language has no name for is kept verbatim in `ext`, listed in `notes`, and written back when the system is saved. What an engine has no use for stays in the document and is named in the notes of the run.
3. **One way in, one way out.** A reader turns a file into a document. It may use the parser of an engine, whose system is then thrown away. From there on every engine, the one whose parser was used included, is built from the document. There is no shortcut through the original file.
4. **Edits are edits of the document.** Add, change, delete, undo and redo act on the document and are checked by the language, so they do not depend on the engine a session was made with.
5. **References are keys.** A device names another by its key, never by the idx of an engine. An engine's idx is a handle the builder gives and the key book translates.
6. **Values carry their unit and base.** A parameter is held on the base the language states for it. Each engine's map says how to get to what that engine stores.

## A session is TENSA's

There is one kind of session. It holds one system in TENSA's language, and it belongs to no engine. An engine is something a run asks for: the case is mapped to that engine, the engine calculates, and its answer comes back in TENSA's terms.

1. **No session has an engine.** `POST /sessions` takes no engine and `GET /sessions/{id}` tells none. No text of the page, the API, the MCP server or the docs speaks of an "ANDES session", a "Sienna session" or a "home engine", and no list of engines marks one as the session's.
2. **Opening, building, changing and saving need no engine.** A file is read into the document, an element is checked by the language and added to the document, and undo, redo, fill, delete, snapshots and bundles act on the document. A system no engine could run opens and can be edited. What an engine lacks for it is said where an analysis is chosen, never as a refusal to open.
3. **An engine's system is made of the document when a run needs it**, and made again after a change. An edit never goes to an engine first.
4. **Disturbances belong to the system**, in the neutral form. Every engine that runs a simulation gets the same list.
5. **A route that calculates takes an optional `engine`.** Without one it is the first engine, in the order of `ENGINE_NAMES`, that has the operation and is available. The answer names the engine that ran. A route only one engine has (a report, the state matrix, a unit commitment, a day in two stages) works in every session. The 409 `engine_unsupported` is left for a request that names an engine without the operation.
6. **Results are shown the same way whichever engine they came from.** A power flow of any engine goes on the diagram and into the tables of the elements, and a time-domain run of any engine is plotted in the same place. The page says which engine a shown result is from.
7. **Where an engine's code runs is not told.** ANDES is a Python library and may share the process that holds the case; the others have processes of their own. No behaviour may depend on it.
8. **An answer depends on the case and on what the request asks, never on what ran before it.** Every analysis starts from the case, and one that starts from a power flow takes the settings of that power flow in its own request (`pflow`). What a power flow settles, such as the blocks of a switched shunt, is a result: it is in the answer and in a file of the solved state (`.raw`, `.m`), and never in the document an engine is handed. `server/tests/integration/test_answers_in_any_order.py` asks every engine everything it does, on a case nothing has run on and again after all the rest.

Old clients and files keep working: a body of `POST /sessions` that names an engine is accepted and the name is not used, and a snapshot or a bundle that names the engine of its session is read.

## Proof

- For every model of every engine, a generated system that has it, with values other than the defaults: document, engine, document gives the same document.
- For generated networks (random sizes, islands, parallel circuits, phase shifters, text names, bases other than 100 MVA, elements out of service): a result of the engine built from the document equals the one of the engine that read the file itself.
- The same for every case file we have, and for systems built one element at a time.
- The checks against published results pass unchanged.

## Order of work

1. Catalogue of every model and parameter, from the definitions.
2. The document holds every model with its parameters (form 2, with an upgrade from form 1).
3. ANDES built from the document, held to the file it came from.
4. The master and its edit log, free of any engine; the ANDES session on it.
5. Sienna built from the document, its session on the master, dynamic data included.
6. Saving, exports, snapshots, bundles and the edit journal from the master. `native` goes.
7. The four engines and every analysis again.

## The TENSA workbook

Decided by the user on 2026-12-30: the general file is an `.xlsx`.

- Creating a system, or loading a file of any engine, makes a TENSA workbook. The file it came from is left as it is.
- The workbook is the case document written as sheets: one sheet for each kind, one row for each element, TENSA's names in the header with the unit beside each, references as keys, and one sheet with the version of the form, the base, the frequency, the source and the notes. A person can read and edit it in a spreadsheet program, and it is checked when it is opened.
- The workbook and the document hold the same thing. A test holds document, workbook, document to be the same for generated systems and for every case. The open session works on the document in memory, and a save writes the workbook.
- An analysis is offered from what the workbook holds: `needs` of the analysis against the document, never against the engine that happens to be open.
- A run maps the document to each engine chosen, all four in the same way.
- An export maps the document to a format of an engine and says what the format cannot hold.
- Files to read: PSS/E RAW and DYR, MATPOWER, the ANDES workbook and JSON, the pandapower JSON, the VeraGrid file, the PowerSystems JSON, the TENSA workbook and the TENSA case document.
- The ANDES workbook that earlier versions of TENSA saved is told from the TENSA workbook by the version sheet. It stays readable, and it stays a format to export to.

### The sheets

For a person who opens the file with nothing else at hand. Row 1 of a sheet is the header, one element a row from row 2, the header frozen and filtered, columns wide enough to read. A header is the label and the unit, `Active power (MW)`, and carries the meaning of the column as a cell comment. A cell that is empty was not given: it is never written as a zero or as a default. The first column is `Key`.

| Sheet | Holds |
| --- | --- |
| `Read me` | That this is a TENSA system file and not an ANDES workbook, how to edit it, what each sheet is, and what the colours mean |
| `System` | One property a row: `Form` (the version), `Name`, `Base power (MVA)`, `Frequency (Hz)`, the source files |
| `Buses`, `Lines`, `Transformers`, `Generators`, `Loads`, `Shunts` | The network records of the document |
| `Generator costs` | Limits for operation, ramps, minimum times and the cost curve of each generator |
| `<kind>` | One sheet for each other kind the system has (`GENROU`, `TGOV1`, `Motor5`, ...), with the parameters of the catalogue |
| `Load profiles`, `Events` | What changes in time |
| `Analyses` | For each analysis: ready or not, what is missing, and the sheet and column to fill in. Written for the reader, never read back |
| `Notes` | What was kept as it was found, or could not be read |

- Only sheets with something in them are written, apart from `Read me`, `System`, the network sheets and `Analyses`.
- A column an analysis needs and that is empty is filled with a light colour, and the comment names the analysis.
- A sheet or a column TENSA does not know is kept in `ext.workbook`, written back, and named in the notes. A header is matched without regard to case, spaces or the unit; a unit other than the stated one is refused with both units in the message.
- A mistake in the file is answered with the sheet, the row, the column, what is wrong and what would be right, all mistakes at once.
- `Form` is what tells the file from an ANDES workbook.
