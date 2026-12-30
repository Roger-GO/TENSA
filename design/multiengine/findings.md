# Findings from running every analysis end to end

Written while each analysis was run through MCP and by hand in the page. A defect is fixed when it is found and is not listed here. This list is what remains worth planning: what would make TENSA easier, faster or easier to reach. Each entry says where it was seen.

Size: S is a day or less, M a few days, L a week or more.

## Easier to use

| # | Finding | Where | Proposal | Size |
|---|---|---|---|---|
| E1 | A table with one unknown column (the pick-up current of 40 relays) is filled one cell at a time. | Overcurrent protection, order of protection operations | Fill a whole column from its header, and paste from a spreadsheet. | S |
| E2 | Costs, ramp rates, minimum times and ratings can be given to a unit or a branch in the form, in the Generators table and by an agent. A new unit starts without them, so an analysis that needs costs still sends the user to each unit. | Systems built in TENSA | Offer usual costs by kind of unit, for all units at once. | S |
| E3 | Wind and sun are needed by the default conductor model and are not marked as required. | Conductor temperature | Mark an option as required by the value of another. | S |
| E4 | Nothing opens the neutral case file that TENSA itself writes. | Export | Read `tensa-case` files. | M |
| E5 | The network equivalent needs every reference bus among the buses to keep, and says so in a help line and a refusal. | Network equivalent | Have the reference buses picked already. | S |
| E6 | The day in two stages takes 96 values of load. An agent finds that out from a refusal. | Day-ahead and real-time operation | State the number of values in the description of the option. | S |
| E7 | Clearing a cost works in the Inspector and in the edit form, not in the Generators table. | Generators table | An emptied cell takes the value away. | S |

## Faster

| # | Finding | Where | Proposal | Size |
|---|---|---|---|---|
| F1 | The first VeraGrid run of some studies takes 50 to 90 s, the next one 2 s. | Harmonics, sigma, continuation | Compile in the background once the case is open. | M |
| F2 | Choosing an analysis that ANDES lacks preselects Sienna and starts Julia, which takes 2 to 3 GB. | Analysis tab | Preselect the lightest engine that has it, and start Julia only on a run. | S |

## Easier to reach

| # | Finding | Where | Proposal | Size |
|---|---|---|---|---|

## Differences between engines worth explaining

| # | Finding | Where | Proposal | Size |
|---|---|---|---|---|
| D1 | Voltage unbalance differs by 6 % of a value of 0.03 %. The cause is not known. | Three-phase power flow, IEEE 14 | Trace it with a two-bus case. | S |
| D2 | A linear dispatch takes a quadratic cost in straight pieces. With 100 pieces the optimal power flow is within 0.01 $/h of the published value on RTS-24; unit commitment and SDDP use 10 because each piece adds to every step. | DC optimal power flow in VeraGrid, unit commitment in VeraGrid and Sienna | Cut finer around the first solution and solve again. | M |
