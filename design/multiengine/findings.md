# Findings from running every analysis end to end

Written while each analysis was run through MCP and by hand in the page. A defect is fixed when it is found and is not listed here. This list is what remains worth planning: what would make TENSA easier, faster or easier to reach. Each entry says where it was seen.

Size: S is a day or less, M a few days, L a week or more.

## Easier to use

| # | Finding | Where | Proposal | Size |
|---|---|---|---|---|
| E1 | A table with one unknown column (the pick-up current of 40 relays) is filled one cell at a time. | Overcurrent protection, order of protection operations | Fill a whole column from its header, and paste from a spreadsheet. | S |
| E2 | Costs, ramp rates, minimum times and ratings can be given to a unit or a branch in the form, in the Generators table and by an agent. A new unit starts without them, so an analysis that needs costs still sends the user to each unit. | Systems built in TENSA | Offer usual costs by kind of unit, for all units at once. | S |
| E4 | Nothing opens the neutral case file that TENSA itself writes. | Export | Read `tensa-case` files. | M |
| E5 | The network equivalent needs every reference bus among the buses to keep, and says so in a help line and a refusal. | Network equivalent | Have the reference buses picked already. | S |
| E6 | The day in two stages takes 96 values of load. An agent finds that out from a refusal. | Day-ahead and real-time operation | State the number of values in the description of the option. | S |
| E7 | Clearing a cost works in the Inspector and in the edit form, not in the Generators table. | Generators table | An emptied cell takes the value away. | S |
| E8 | The results of an analysis are lost when the page is reloaded, while the case and its edits come back. | Results section | Keep the last results of each analysis with the session. | M |
| E9 | A time-domain run is read with no help on what happened: the user has to see in the curves that a machine lost synchronism. | Time-domain simulation | Say which machines left the others and when, and offer the critical clearing time of the same fault from there. | M |
| E10 | A case with models an engine lacks is refused with their names. The user then sets an option and runs again. | Dynamics in Sienna and VeraGrid | A button "Leave them out and run" in the message. | S |
| E11 | Contingency analysis on a case without ratings runs and finds nothing overloaded. | Contingency analysis | Say that no branch has a rating, before the run. | S |
| E12 | A dispatch that has no solution does not say which limits are in conflict. | Optimal power flow, unit commitment | Solve again with priced slacks and list the limits that had to give. | M |
| E13 | A failed power flow leaves the user with a message. | Power flow | Offer the next thing to try in the message: a flat start, another method, the limits off. | S |
| E14 | An option an engine ignores or rounds is told after the run, in its notes. | Every analysis with several engines | Mark it at the option while the engine is picked. | M |
| E15 | The settings of an analysis are far down the narrow sidebar when it has many. | Analysis tab | Keep Run in view, and fold the options that have their usual value. | S |
| E16 | The notices that slide in cover the tools of the diagram. | Diagram | Another corner, or under the tools. | S |
| E17 | An analysis that is not ready says what is missing and does not say where to find a case that has it. | Analysis tab | Name an example case that has the data. | S |

## Faster

| # | Finding | Where | Proposal | Size |
|---|---|---|---|---|
| F1 | The first VeraGrid run of some studies takes 50 to 90 s, the next one 2 s. | Harmonics, sigma, continuation | Compile in the background once the case is open. | M |
| F2 | Choosing an analysis that ANDES lacks preselects Sienna and starts Julia, which takes 2 to 3 GB. | Analysis tab | Preselect the lightest engine that has it, and start Julia only on a run. | S |
| F3 | The first dynamic run of a Sienna session takes about 2.5 minutes, most of it Julia compiling, and the page says only that it is still running. | Time domain and eigenvalues in Sienna | Ship a compiled system image, or compile when the engine is picked. Say what is being waited for. | L |

## Easier to reach

| # | Finding | Where | Proposal | Size |
|---|---|---|---|---|
| R1 | The results of pandapower and VeraGrid are in the results section only. | Power flow | Put the voltages and flows of any engine on the diagram and in the tables of the elements. | M |
| R2 | The matrices of a network are shown without the notes of the engine that made them. | Network matrices | Show the notes in the dialog too. | S |
| R3 | An agent gets the first 40 rows of a long table. | MCP | A tool that reads the rest, sorted and filtered as asked. | S |

## Differences between engines worth explaining

| # | Finding | Where | Proposal | Size |
|---|---|---|---|---|
| D1 | Voltage unbalance differs by 6 % of a value of 0.03 %. The cause is not known. | Three-phase power flow, IEEE 14 | Trace it with a two-bus case. | S |
| D2 | A linear dispatch takes a quadratic cost in straight pieces. With 100 pieces the optimal power flow is within 0.01 $/h of the published value on RTS-24; unit commitment and SDDP use 10 because each piece adds to every step. | DC optimal power flow in VeraGrid, unit commitment in VeraGrid and Sienna | Cut finer around the first solution and solve again. | M |
| D3 | Unit commitment and the day in two stages leave shunt conductance and phase shifters out in Sienna. | Sienna | Add them to the network of the template, or say so before the run. | M |
| D4 | Sienna has one row for two circuits between the same buses in its PTDF and LODF. | Network matrices | Split the row by the susceptance of each circuit. | S |
| D5 | An IEEEST on anything but the rotor speed runs in ANDES and is refused in Sienna, whose stabiliser does not start from it or measures something else. | Dynamics | Report it to PowerSimulationsDynamics. | S |
