# Findings from running every analysis end to end

Written while each analysis was run through MCP and by hand in the page. A defect is fixed when it is found and is not listed here. This list is what remains worth planning: what would make TENSA easier, faster or easier to reach. Each entry says where it was seen.

Size: S is a day or less, M a few days, L a week or more.

## Easier to use

| # | Finding | Where | Proposal | Size |
|---|---|---|---|---|
| E1 | A table with one unknown column (the pick-up current of 40 relays) is filled one cell at a time. | Overcurrent protection, order of protection operations | Fill a whole column from its header, and paste from a spreadsheet. | S |
| E2 | Costs and branch ratings can only come with the file. A case without them cannot run half of the planning and operation analyses. | IEEE 14, 39, WSCC 9 | A place in the page and a tool for agents to give costs and ratings, with usual values offered. | M |
| E3 | Wind and sun are needed by the default conductor model and are not marked as required. | Conductor temperature | Mark an option as required by the value of another. | S |
| E4 | Nothing opens the neutral case file that TENSA itself writes. | Export | Read `tensa-case` files. | M |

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
