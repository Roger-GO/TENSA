# What has been checked

Written by `scripts/coverage_report.py`; do not edit. The checks are the tests in `server/tests/published`, and the workflows are the lines of `workflows.csv`.

## By analysis and engine

The number of checks against a value from outside TENSA and its engines. `none` marks an engine that has the analysis and was held to no such value, `-` one that does not have it. The last two columns count the workflows driven from end to end.

| Analysis | andes | sienna | pandapower | veragrid | By MCP or HTTP | In the page |
| --- | --- | --- | --- | --- | --- | --- |
| Power flow (`pflow`) | none | none | none | none | none | none |
| DC power flow (`dcpf`) | - | 2 | 2 | 2 | none | none |
| Eigenvalues (`eig`) | none | none | - | none | none | none |
| Time domain (`tds`) | none | none | - | none | none | none |
| Optimal power flow (`opf`) | - | none | none | none | none | none |
| Short circuit (`short_circuit`) | - | - | none | none | none | none |
| Network matrices (`matrices`) | - | none | none | none | none | none |
| Continuation power flow (`cpf`) | none | - | - | none | none | none |
| State estimation (`se`) | none | - | none | none | none | none |
| Contingency analysis (`contingency`) | - | none | none | none | none | none |
| Unbalanced short circuit (`unbalanced_fault`) | - | - | none | none | none | none |
| Three-phase power flow (`pflow_3ph`) | - | - | none | none | none | none |
| Power flow over time (`pflow_series`) | - | none | none | none | none | none |
| Unit commitment (`uc`) | - | none | - | none | none | none |
| Day-ahead and real-time operation (`sim`) | - | none | - | - | none | none |
| Available transfer capacity (`transfer_capacity`) | - | - | - | none | none | none |
| Optimal transfer capacity (`optimal_transfer_capacity`) | - | - | - | none | none | none |
| Probabilistic power flow (`stochastic_pflow`) | - | - | - | none | none | none |
| Reliability (`reliability`) | - | - | - | none | none | none |
| Cascading outages (`cascade`) | - | - | - | none | none | none |
| Hosting capacity (`nodal_capacity`) | - | - | - | none | none | none |
| Sigma analysis (`sigma`) | - | - | - | none | none | none |
| Harmonic power flow (`harmonics`) | - | - | - | none | none | none |
| Electromagnetic transients (`emt`) | - | - | - | none | none | none |
| Small-signal analysis of the EMT model (`emt_eig`) | - | - | - | none | none | none |
| Balance of the case (`inputs_analysis`) | - | - | - | none | none | none |
| Investment evaluation (`investments`) | - | - | - | none | none | none |
| Multi-stage stochastic dispatch (`sddp`) | - | - | - | none | none | none |
| Overcurrent protection (`protection`) | - | - | none | none | none | none |
| Network structure (`topology`) | - | - | none | none | none | none |
| Case diagnosis (`diagnostic`) | - | - | none | - | none | none |
| Network equivalent (`equivalent`) | - | - | none | none | none | none |
| Representative steps (`clustering`) | - | - | - | none | none | none |
| Contingency analysis over time (`contingency_series`) | - | - | none | none | none | none |
| Optimal power flow over time (`opf_series`) | - | none | none | none | none | none |
| Available transfer capacity over time (`transfer_capacity_series`) | - | - | - | none | none | none |
| Optimal transfer capacity over time (`optimal_transfer_capacity_series`) | - | - | - | none | none | none |
| Three-phase power flow over time (`pflow_3ph_series`) | - | - | none | none | none | none |
| Power flow with tap changers (`tap_control`) | - | - | none | none | none | none |
| Power flow with conductor temperature (`line_temperature`) | - | - | none | - | none | none |
| Modes from a simulation (`ring_down`) | - | - | - | none | none | none |
| Order of protection operations (`protection_sequence`) | - | - | - | none | none | none |
| Candidates against overloads (`candidate_investments`) | - | - | - | none | none | none |
| Choice of conductors (`conductor_choice`) | - | - | - | none | none | none |
| Optimal power flow with another aim (`opf_aims`) | - | - | none | - | none | none |
| Optimal transmission switching (`switching`) | - | - | none | - | none | none |
| Transmission expansion (`expansion`) | - | - | none | - | none | none |
| Dispatch with storage (`storage_dispatch`) | - | - | none | - | none | none |

## Checks against values from outside

| Analysis | System | Quantity | Engine | Values | Largest gap | Allowed | Kind | Source |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `dcpf` | Wood and Wollenberg 3-bus | branch flows | pandapower | 3 | 2.7e-15 MW | 0.0001 MW | published | Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, the three-bus DC power flow example |
| `dcpf` | Wood and Wollenberg 3-bus | branch flows | sienna | 3 | 1.4e-14 MW | 0.0001 MW | published | Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, the three-bus DC power flow example |
| `dcpf` | Wood and Wollenberg 3-bus | branch flows | veragrid | 3 | 2.7e-15 MW | 0.0001 MW | published | Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, the three-bus DC power flow example |
| `dcpf` | Wood and Wollenberg 3-bus | bus angles | pandapower | 3 | 1e-17 rad | 1e-06 rad | published | Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, the three-bus DC power flow example |
| `dcpf` | Wood and Wollenberg 3-bus | bus angles | sienna | 3 | 4.2e-17 rad | 1e-06 rad | published | Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, the three-bus DC power flow example |
| `dcpf` | Wood and Wollenberg 3-bus | bus angles | veragrid | 3 | 2.8e-17 rad | 1e-06 rad | published | Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, the three-bus DC power flow example |

## Workflows driven from end to end

| Date | Way | System | Analysis | Engines | What was done | Result |
| --- | --- | --- | --- | --- | --- | --- |
