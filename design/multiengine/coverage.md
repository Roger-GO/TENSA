# What has been checked

Written by `scripts/coverage_report.py`; do not edit. The checks are the tests in `server/tests/published`, and the workflows are the lines of `workflows.csv`.

## By analysis and engine

The number of checks against a value from outside TENSA and its engines. `none` marks an engine that has the analysis and was held to no such value, `-` one that does not have it. The last two columns count the workflows driven from end to end.

| Analysis | andes | sienna | pandapower | veragrid | By MCP or HTTP | In the page |
| --- | --- | --- | --- | --- | --- | --- |
| Power flow (`pflow`) | 48 | 52 | 52 | 56 | 80 | 4 |
| DC power flow (`dcpf`) | - | 4 | 4 | 4 | 80 | 2 |
| Eigenvalues (`eig`) | 72 | 60 | - | 72 | 44 | 9 |
| Time domain (`tds`) | 27 | 27 | - | 27 | 44 | 5 |
| Optimal power flow (`opf`) | - | 54 | 54 | 54 | 49 | 4 |
| Short circuit (`short_circuit`) | - | - | 8 | 5 | 39 | 3 |
| Network matrices (`matrices`) | - | 10 | 23 | 24 | 46 | 3 |
| Continuation power flow (`cpf`) | 17 | - | - | 17 | 43 | 3 |
| State estimation (`se`) | 8 | - | 12 | 12 | 43 | 3 |
| Contingency analysis (`contingency`) | - | 9 | 9 | 9 | 44 | 4 |
| Unbalanced short circuit (`unbalanced_fault`) | - | - | 34 | 22 | 39 | 2 |
| Three-phase power flow (`pflow_3ph`) | - | - | 9 | 21 | 38 | 3 |
| Power flow over time (`pflow_series`) | - | 28 | 28 | 28 | 46 | 3 |
| Unit commitment (`uc`) | - | 16 | - | 13 | 47 | 6 |
| Day-ahead and real-time operation (`sim`) | - | 12 | - | - | 34 | 3 |
| Available transfer capacity (`transfer_capacity`) | - | - | - | 7 | 37 | 1 |
| Optimal transfer capacity (`optimal_transfer_capacity`) | - | - | - | 3 | 37 | 1 |
| Probabilistic power flow (`stochastic_pflow`) | - | - | - | 34 | 36 | 3 |
| Reliability (`reliability`) | - | - | - | 6 | 36 | 3 |
| Cascading outages (`cascade`) | - | - | - | 4 | 36 | 2 |
| Hosting capacity (`nodal_capacity`) | - | - | - | 8 | 36 | 2 |
| Sigma analysis (`sigma`) | - | - | - | 12 | 36 | 2 |
| Harmonic power flow (`harmonics`) | - | - | - | 18 | 35 | 3 |
| Electromagnetic transients (`emt`) | - | - | - | 6 | 34 | 3 |
| Small-signal analysis of the EMT model (`emt_eig`) | - | - | - | 6 | 34 | 3 |
| Balance of the case (`inputs_analysis`) | - | - | - | 5 | 36 | 3 |
| Investment evaluation (`investments`) | - | - | - | 4 | 36 | 2 |
| Multi-stage stochastic dispatch (`sddp`) | - | - | - | 4 | 37 | 3 |
| Overcurrent protection (`protection`) | - | - | 15 | 15 | 39 | 3 |
| Network structure (`topology`) | - | - | 8 | 8 | 39 | 2 |
| Case diagnosis (`diagnostic`) | - | - | 2 | - | 27 | 2 |
| Network equivalent (`equivalent`) | - | - | 10 | 10 | 39 | 4 |
| Representative steps (`clustering`) | - | - | - | 6 | 36 | 2 |
| Contingency analysis over time (`contingency_series`) | - | - | 6 | 6 | 39 | 3 |
| Optimal power flow over time (`opf_series`) | - | 10 | 10 | 12 | 47 | 4 |
| Available transfer capacity over time (`transfer_capacity_series`) | - | - | - | 2 | 37 | 2 |
| Optimal transfer capacity over time (`optimal_transfer_capacity_series`) | - | - | - | 3 | 37 | 2 |
| Three-phase power flow over time (`pflow_3ph_series`) | - | - | 4 | 4 | 38 | 2 |
| Power flow with tap changers (`tap_control`) | - | - | 12 | 12 | 39 | 2 |
| Power flow with conductor temperature (`line_temperature`) | - | - | 8 | - | 27 | 3 |
| Modes from a simulation (`ring_down`) | - | - | - | 2 | 36 | 2 |
| Order of protection operations (`protection_sequence`) | - | - | - | 20 | 34 | 2 |
| Candidates against overloads (`candidate_investments`) | - | - | - | 4 | 36 | 2 |
| Choice of conductors (`conductor_choice`) | - | - | - | 10 | 36 | 2 |
| Optimal power flow with another aim (`opf_aims`) | - | - | 25 | - | 27 | 2 |
| Optimal transmission switching (`switching`) | - | - | 6 | - | 27 | 3 |
| Transmission expansion (`expansion`) | - | - | 8 | - | 27 | 4 |
| Dispatch with storage (`storage_dispatch`) | - | - | 2 | - | 28 | 3 |

## Checks against values from outside

| Analysis | System | Quantity | Engine | Values | Largest gap | Allowed | Kind | Source |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `candidate_investments` | four buses | cost of every candidate | veragrid | 8 | 0 $ | 0.0001 % | worked by hand | size times the price asked for |
| `candidate_investments` | four buses | loading of every overload | veragrid | 3 | 2.4e-08 % | 0.01 % | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `candidate_investments` | four buses | overloads found | veragrid | 1 | 0 | exact | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `candidate_investments` | four buses | overloads left with every candidate | veragrid | 8 | 0 | exact | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `cascade` | four buses | loading of what trips after branch:2-3-1 | veragrid | 4 | 2.2e-05 % | 0.01 % | another program | AC power flows of the test, solved by scipy after every stage (tests/published/_ac.py) |
| `cascade` | four buses | loading of what trips after branch:3-4-1 | veragrid | 4 | 0.00013 % | 0.01 % | another program | AC power flows of the test, solved by scipy after every stage (tests/published/_ac.py) |
| `cascade` | four buses | stages, load lost and islands after branch:2-3-1 | veragrid | 3 | 1.4e-14 | 1e-06 | another program | AC power flows of the test, solved by scipy after every stage (tests/published/_ac.py) |
| `cascade` | four buses | stages, load lost and islands after branch:3-4-1 | veragrid | 3 | 1.4e-14 | 1e-06 | another program | AC power flows of the test, solved by scipy after every stage (tests/published/_ac.py) |
| `clustering` | Wood and Wollenberg 6-bus | load of 2 steps | veragrid | 2 | 0 MW | 1e-06 MW | worked by hand | the best of all splits of the sorted steps, tried one by one in the test |
| `clustering` | Wood and Wollenberg 6-bus | load of 3 steps | veragrid | 3 | 0 MW | 1e-06 MW | worked by hand | the best of all splits of the sorted steps, tried one by one in the test |
| `clustering` | Wood and Wollenberg 6-bus | load of 4 steps | veragrid | 4 | 0 MW | 1e-06 MW | worked by hand | the best of all splits of the sorted steps, tried one by one in the test |
| `clustering` | Wood and Wollenberg 6-bus | weight of 2 steps | veragrid | 2 | 0 1 | 1e-09 1 | worked by hand | the best of all splits of the sorted steps, tried one by one in the test |
| `clustering` | Wood and Wollenberg 6-bus | weight of 3 steps | veragrid | 3 | 0 1 | 1e-09 1 | worked by hand | the best of all splits of the sorted steps, tried one by one in the test |
| `clustering` | Wood and Wollenberg 6-bus | weight of 4 steps | veragrid | 4 | 0 1 | 1e-09 1 | worked by hand | the best of all splits of the sorted steps, tried one by one in the test |
| `conductor_choice` | four buses | capex_usd of every choice, losses at 0 $/MW | veragrid | 9 | 0 $ | 0.01 $ | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `conductor_choice` | four buses | capex_usd of every choice, losses at 2e+06 $/MW | veragrid | 9 | 0 $ | 0.01 $ | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `conductor_choice` | four buses | loss_mw of every choice, losses at 0 $/MW | veragrid | 9 | 2e-10 MW | 0.0001 MW | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `conductor_choice` | four buses | loss_mw of every choice, losses at 2e+06 $/MW | veragrid | 9 | 2e-10 MW | 0.0001 MW | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `conductor_choice` | four buses | losses before | veragrid | 1 | 7.2e-14 MW | 0.0001 MW | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `conductor_choice` | four buses | losses before | veragrid | 1 | 7.2e-14 MW | 0.0001 MW | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `conductor_choice` | four buses | losses of the best, at 0 $/MW | veragrid | 1 | 1.4e-10 MW | 0.0001 MW | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `conductor_choice` | four buses | losses of the best, at 2e+06 $/MW | veragrid | 1 | 1.4e-10 MW | 0.0001 MW | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `conductor_choice` | four buses | overload_score of every choice, losses at 0 $/MW | veragrid | 9 | 3.6e-09 % | 0.002 % | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `conductor_choice` | four buses | overload_score of every choice, losses at 2e+06 $/MW | veragrid | 9 | 3.6e-09 % | 0.002 % | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `contingency` | 7 buses with a phase shifter | branches over their rating in each outage | pandapower | 7 | 0 | exact | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | 7 buses with a phase shifter | branches over their rating in each outage | sienna | 7 | 0 | exact | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | 7 buses with a phase shifter | branches over their rating in each outage | veragrid | 7 | 0 | exact | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | 7 buses with a phase shifter | highest loading of each outage, AC | pandapower | 7 | 2.1e-06 % | 0.001 % | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | 7 buses with a phase shifter | highest loading of each outage, AC | sienna | 7 | 1.2e-11 % | 0.001 % | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | 7 buses with a phase shifter | highest loading of each outage, AC | veragrid | 7 | 1.8e-12 % | 0.001 % | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | 7 buses with a phase shifter | highest loading of each outage, DC | pandapower | 7 | 8.5e-14 % | 0.001 % | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | 7 buses with a phase shifter | highest loading of each outage, DC | sienna | 7 | 6.6e-07 % | 0.001 % | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | 7 buses with a phase shifter | highest loading of each outage, DC | veragrid | 7 | 1.4e-13 % | 0.001 % | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | 7 buses with a phase shifter | lowest voltage of each outage | pandapower | 7 | 5.4e-09 pu | 1e-05 pu | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | 7 buses with a phase shifter | lowest voltage of each outage | sienna | 7 | 1.4e-13 pu | 1e-05 pu | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | 7 buses with a phase shifter | lowest voltage of each outage | veragrid | 7 | 4.8e-14 pu | 1e-05 pu | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | branches over their rating in each outage | pandapower | 11 | 0 | exact | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | branches over their rating in each outage | sienna | 11 | 0 | exact | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | branches over their rating in each outage | veragrid | 11 | 0 | exact | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | highest loading of each outage, AC | pandapower | 11 | 1.2e-06 % | 0.001 % | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | highest loading of each outage, AC | sienna | 11 | 5.7e-11 % | 0.001 % | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | highest loading of each outage, AC | veragrid | 11 | 3.6e-13 % | 0.001 % | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | highest loading of each outage, DC | pandapower | 11 | 5.7e-14 % | 0.001 % | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | highest loading of each outage, DC | sienna | 11 | 9.1e-07 % | 0.001 % | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | highest loading of each outage, DC | veragrid | 11 | 8.5e-14 % | 0.001 % | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | highest loading with the unit at bus 2 lost | pandapower | 1 | 0 % | 0.001 % | another program | the DC power flow without the unit, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | highest loading with the unit at bus 2 lost | sienna | 1 | 5e-07 % | 0.001 % | another program | the DC power flow without the unit, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | highest loading with the unit at bus 2 lost | veragrid | 1 | 2.8e-14 % | 0.001 % | another program | the DC power flow without the unit, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | lowest voltage of each outage | pandapower | 11 | 8.1e-10 pu | 1e-05 pu | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | lowest voltage of each outage | sienna | 11 | 6.4e-14 pu | 1e-05 pu | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | lowest voltage of each outage | veragrid | 11 | 6.7e-16 pu | 1e-05 pu | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency_series` | Wood and Wollenberg 6-bus | highest loading of each branch, AC | pandapower | 11 | 4.3e-09 % | 0.002 % | another program | the AC power flow of each outage at each step, tests/published/_net.py |
| `contingency_series` | Wood and Wollenberg 6-bus | highest loading of each branch, AC | veragrid | 11 | 4.3e-09 % | 0.002 % | another program | the AC power flow of each outage at each step, tests/published/_net.py |
| `contingency_series` | Wood and Wollenberg 6-bus | highest loading of each branch, DC | pandapower | 11 | 7.1e-14 % | 0.002 % | another program | the DC power flow of each outage at each step, tests/published/_net.py |
| `contingency_series` | Wood and Wollenberg 6-bus | highest loading of each branch, DC | veragrid | 11 | 5.7e-14 % | 0.002 % | another program | the DC power flow of each outage at each step, tests/published/_net.py |
| `contingency_series` | Wood and Wollenberg 6-bus | highest loading of each step, AC | pandapower | 4 | 1.3e-07 % | 0.002 % | another program | the AC power flow of each outage at each step, tests/published/_net.py |
| `contingency_series` | Wood and Wollenberg 6-bus | highest loading of each step, AC | veragrid | 4 | 5.3e-13 % | 0.002 % | another program | the AC power flow of each outage at each step, tests/published/_net.py |
| `contingency_series` | Wood and Wollenberg 6-bus | highest loading of each step, DC | pandapower | 4 | 2.8e-14 % | 0.002 % | another program | the DC power flow of each outage at each step, tests/published/_net.py |
| `contingency_series` | Wood and Wollenberg 6-bus | highest loading of each step, DC | veragrid | 4 | 2.8e-14 % | 0.002 % | another program | the DC power flow of each outage at each step, tests/published/_net.py |
| `contingency_series` | Wood and Wollenberg 6-bus | times over the limit, AC | pandapower | 11 | 0 | exact | another program | the AC power flow of each outage at each step, tests/published/_net.py |
| `contingency_series` | Wood and Wollenberg 6-bus | times over the limit, AC | veragrid | 11 | 0 | exact | another program | the AC power flow of each outage at each step, tests/published/_net.py |
| `contingency_series` | Wood and Wollenberg 6-bus | times over the limit, DC | pandapower | 11 | 0 | exact | another program | the DC power flow of each outage at each step, tests/published/_net.py |
| `contingency_series` | Wood and Wollenberg 6-bus | times over the limit, DC | veragrid | 11 | 0 | exact | another program | the DC power flow of each outage at each step, tests/published/_net.py |
| `cpf` | 2 buses | highest loading | andes | 1 | 9.9e-07 1 | 0.002 1 | worked by hand | the largest load of a lossless line at 1 pu, worked out in the test |
| `cpf` | 2 buses | highest loading | veragrid | 1 | 7.3e-08 1 | 0.002 1 | worked by hand | the largest load of a lossless line at 1 pu, worked out in the test |
| `cpf` | 2 buses | voltage at the nose | andes | 1 | 0.00035 pu | 0.03 pu | worked by hand | the largest load of a lossless line at 1 pu, worked out in the test |
| `cpf` | 2 buses | voltage at the nose | veragrid | 1 | 1.9e-05 pu | 0.03 pu | worked by hand | the largest load of a lossless line at 1 pu, worked out in the test |
| `cpf` | 7 buses with a phase shifter | highest loading, load | andes | 1 | 0.00029 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | highest loading, load | veragrid | 1 | 3.1e-06 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | highest loading, load, reactive limits held | andes | 1 | 0.0003 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | highest loading, load, reactive limits held | veragrid | 1 | 2.6e-06 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | highest loading, load_and_generation | andes | 1 | 0.00043 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | highest loading, load_and_generation | veragrid | 1 | 3e-06 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | highest loading, load_and_generation, reactive limits held | andes | 1 | 0.00076 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | highest loading, load_and_generation, reactive limits held | veragrid | 1 | 2.6e-06 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | load margin, load | andes | 1 | 0.062 MW | 0.43 MW | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | load margin, load | veragrid | 1 | 0.00066 MW | 0.43 MW | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | load margin, load, limits | andes | 1 | 0.064 MW | 0.43 MW | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | load margin, load, limits | veragrid | 1 | 0.00056 MW | 0.43 MW | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | load margin, load_and_generation | andes | 1 | 0.093 MW | 0.43 MW | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | load margin, load_and_generation | veragrid | 1 | 0.00064 MW | 0.43 MW | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | load margin, load_and_generation, limits | andes | 1 | 0.16 MW | 0.43 MW | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | load margin, load_and_generation, limits | veragrid | 1 | 0.00056 MW | 0.43 MW | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | voltages on the way, load | andes | 7 | 4.6e-08 pu | 0.0001 pu | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | voltages on the way, load | veragrid | 7 | 7.7e-08 pu | 0.0001 pu | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | voltages on the way, load, limits | andes | 7 | 3.6e-09 pu | 0.0001 pu | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | voltages on the way, load, limits | veragrid | 7 | 2.2e-09 pu | 0.0001 pu | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | voltages on the way, load_and_generation | andes | 7 | 1.1e-07 pu | 0.0001 pu | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | voltages on the way, load_and_generation | veragrid | 7 | 8.9e-08 pu | 0.0001 pu | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | voltages on the way, load_and_generation, limits | andes | 7 | 5.4e-09 pu | 0.0001 pu | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | voltages on the way, load_and_generation, limits | veragrid | 7 | 8.4e-08 pu | 0.0001 pu | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | IEEE 14-bus | highest loading, loads and units raised | andes | 1 | 1.8e-05 1 | 0.0015 1 | published | MATPOWER 8.1, lib/t/t_cpf.m, https://github.com/MATPOWER/matpower |
| `cpf` | IEEE 14-bus | highest loading, loads and units raised | veragrid | 1 | 1.6e-06 1 | 0.0015 1 | published | MATPOWER 8.1, lib/t/t_cpf.m, https://github.com/MATPOWER/matpower |
| `cpf` | MATPOWER 9-bus of the CPF test | highest loading, loads and units raised | andes | 1 | 1.4e-05 1 | 0.0015 1 | published | MATPOWER 8.1, lib/t/t_cpf.m, https://github.com/MATPOWER/matpower |
| `cpf` | MATPOWER 9-bus of the CPF test | highest loading, loads and units raised | veragrid | 1 | 1.8e-05 1 | 0.0015 1 | published | MATPOWER 8.1, lib/t/t_cpf.m, https://github.com/MATPOWER/matpower |
| `cpf` | MATPOWER 9-bus of the CPF test | highest loading, reactive limits held | andes | 1 | 0.00084 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | MATPOWER 9-bus of the CPF test | highest loading, reactive limits held | veragrid | 1 | 2.1e-07 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `dcpf` | 7 buses with a phase shifter | branch flows | pandapower | 10 | 2.8e-14 MW | 1e-06 MW | worked by hand | flow = (angle from - angle to - shift) / (x ratio), solved in tests/published/_net.py |
| `dcpf` | 7 buses with a phase shifter | branch flows | sienna | 10 | 4.1e-07 MW | 1e-06 MW | worked by hand | flow = (angle from - angle to - shift) / (x ratio), solved in tests/published/_net.py |
| `dcpf` | 7 buses with a phase shifter | branch flows | veragrid | 10 | 1.4e-14 MW | 1e-06 MW | worked by hand | flow = (angle from - angle to - shift) / (x ratio), solved in tests/published/_net.py |
| `dcpf` | 7 buses with a phase shifter | bus angles | pandapower | 7 | 2.8e-17 rad | 1e-08 rad | worked by hand | flow = (angle from - angle to - shift) / (x ratio), solved in tests/published/_net.py |
| `dcpf` | 7 buses with a phase shifter | bus angles | sienna | 7 | 7.8e-09 rad | 1e-08 rad | worked by hand | flow = (angle from - angle to - shift) / (x ratio), solved in tests/published/_net.py |
| `dcpf` | 7 buses with a phase shifter | bus angles | veragrid | 7 | 2.8e-17 rad | 1e-08 rad | worked by hand | flow = (angle from - angle to - shift) / (x ratio), solved in tests/published/_net.py |
| `dcpf` | Wood and Wollenberg 3-bus | branch flows | pandapower | 3 | 2.7e-15 MW | 0.0001 MW | published | Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, the three-bus DC power flow example |
| `dcpf` | Wood and Wollenberg 3-bus | branch flows | sienna | 3 | 1.4e-14 MW | 0.0001 MW | published | Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, the three-bus DC power flow example |
| `dcpf` | Wood and Wollenberg 3-bus | branch flows | veragrid | 3 | 2.7e-15 MW | 0.0001 MW | published | Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, the three-bus DC power flow example |
| `dcpf` | Wood and Wollenberg 3-bus | bus angles | pandapower | 3 | 1e-17 rad | 1e-06 rad | published | Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, the three-bus DC power flow example |
| `dcpf` | Wood and Wollenberg 3-bus | bus angles | sienna | 3 | 4.2e-17 rad | 1e-06 rad | published | Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, the three-bus DC power flow example |
| `dcpf` | Wood and Wollenberg 3-bus | bus angles | veragrid | 3 | 2.8e-17 rad | 1e-06 rad | published | Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, the three-bus DC power flow example |
| `diagnostic` | 6 buses in three parts | buses said to have no reference | pandapower | 6 | 0 | exact | worked by hand | the faults planted in the case, which are listed in its file |
| `diagnostic` | Wood and Wollenberg 6-bus | planted faults in a sound case | pandapower | 1 | 0 | exact | worked by hand | the faults planted in the case, which are listed in its file |
| `dispatch` | angle2 | cost with the angle at its limit, ac | sienna | 1 | 4.5e-05 $/h | 0.01 $/h | worked by hand | the flow of a line without resistance at an angle of 30 degrees, worked out in the test |
| `dispatch` | angle2 | cost with the angle at its limit, dc | sienna | 1 | 2.3e-13 $/h | 0.01 $/h | worked by hand | the flow of a line without resistance at an angle of 30 degrees, worked out in the test |
| `dispatch` | pglib3 | cost, ac | sienna | 1 | 0.043 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md (github.com/power-grid-lib/pglib-opf) |
| `dispatch` | pglib3 | cost, dc | sienna | 1 | 9.1e-13 $/h | 0.0001 % | another program | DC equations of the test, solved by scipy's SLSQP (tests/published/_opf.py) |
| `dispatch` | pglib3 | output of the units, ac | sienna | 3 | 5.6e-06 MW | 0.05 MW | another program | AC equations of the test, solved by scipy's SLSQP from several starts (tests/published/_ac.py) |
| `dispatch` | pglib5 | cost, ac | sienna | 1 | 0.11 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md (github.com/power-grid-lib/pglib-opf) |
| `dispatch` | pglib5 | cost, dc | sienna | 1 | 0.1 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md (github.com/power-grid-lib/pglib-opf) |
| `dispatch` | pglib5 | cost, ptdf | sienna | 1 | 0.1 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md (github.com/power-grid-lib/pglib-opf) |
| `dispatch` | pglib5 | output of the units, ac | sienna | 5 | 4.2e-06 MW | 0.05 MW | another program | AC equations of the test, solved by scipy's SLSQP from several starts (tests/published/_ac.py) |
| `dispatch` | ww_dispatch_a | output of the units, copper_plate | sienna | 3 | 0.03 MW | 0.06 MW | published | A. J. Wood and B. F. Wollenberg, Power Generation, Operation, and Control, chapter 3, example 3A |
| `dispatch` | ww_dispatch_a | output of the units, dc | sienna | 3 | 0.03 MW | 0.06 MW | published | A. J. Wood and B. F. Wollenberg, Power Generation, Operation, and Control, chapter 3, example 3A |
| `dispatch` | ww_dispatch_a | output of the units, ptdf | sienna | 3 | 0.03 MW | 0.06 MW | published | A. J. Wood and B. F. Wollenberg, Power Generation, Operation, and Control, chapter 3, example 3A |
| `dispatch` | ww_dispatch_a | price, copper_plate | sienna | 2 | 0.00026 $/MWh | 0.0006 $/MWh | published | A. J. Wood and B. F. Wollenberg, Power Generation, Operation, and Control, chapter 3, example 3A |
| `dispatch` | ww_dispatch_a | price, dc | sienna | 2 | 0.00026 $/MWh | 0.0006 $/MWh | published | A. J. Wood and B. F. Wollenberg, Power Generation, Operation, and Control, chapter 3, example 3A |
| `dispatch` | ww_dispatch_b | output of the units, copper_plate | sienna | 3 | 0.03 MW | 0.06 MW | published | A. J. Wood and B. F. Wollenberg, Power Generation, Operation, and Control, chapter 3, example 3B |
| `dispatch` | ww_dispatch_b | output of the units, dc | sienna | 3 | 0.03 MW | 0.06 MW | published | A. J. Wood and B. F. Wollenberg, Power Generation, Operation, and Control, chapter 3, example 3B |
| `dispatch` | ww_dispatch_b | output of the units, ptdf | sienna | 3 | 0.03 MW | 0.06 MW | published | A. J. Wood and B. F. Wollenberg, Power Generation, Operation, and Control, chapter 3, example 3B |
| `dispatch` | ww_dispatch_b | price, copper_plate | sienna | 2 | 6.5e-05 $/MWh | 0.0006 $/MWh | published | A. J. Wood and B. F. Wollenberg, Power Generation, Operation, and Control, chapter 3, example 3B |
| `dispatch` | ww_dispatch_b | price, dc | sienna | 2 | 6.5e-05 $/MWh | 0.0006 $/MWh | published | A. J. Wood and B. F. Wollenberg, Power Generation, Operation, and Control, chapter 3, example 3B |
| `eig` | Kundur's Example 13.1 | swing of the machine | andes | 1 | 8.2e-06 rad/s | 0.02 % | worked by hand | sqrt(K_S w0 / 2H), K_S = E' E_B cos(delta) / X |
| `eig` | Kundur's Example 13.1 | swing of the machine | sienna | 1 | 7.4e-06 rad/s | 0.02 % | worked by hand | sqrt(K_S w0 / 2H), K_S = E' E_B cos(delta) / X |
| `eig` | Kundur's Example 13.1 | swing of the machine | veragrid | 1 | 8.1e-06 rad/s | 0.02 % | worked by hand | sqrt(K_S w0 / 2H), K_S = E' E_B cos(delta) / X |
| `eig` | Kundur's two areas | frequencies of the swing modes | andes | 3 | 0.011 Hz | 1.3 % | published | Kundur, Power System Stability and Control, Example 12.6 with manual excitation, as given in table 1 of arXiv 1909.02227 |
| `eig` | Kundur's two areas | frequencies of the swing modes | sienna | 3 | 0.011 Hz | 1.3 % | published | Kundur, Power System Stability and Control, Example 12.6 with manual excitation, as given in table 1 of arXiv 1909.02227 |
| `eig` | Kundur's two areas | frequencies of the swing modes | veragrid | 3 | 0.011 Hz | 1.3 % | published | Kundur, Power System Stability and Control, Example 12.6 with manual excitation, as given in table 1 of arXiv 1909.02227 |
| `eig` | Kundur's two areas | imag parts of the swing modes, impedance loads | andes | 3 | 4.3e-07 rad/s | 0.002 rad/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | imag parts of the swing modes, impedance loads | sienna | 3 | 1.1e-05 rad/s | 0.002 rad/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | imag parts of the swing modes, impedance loads | veragrid | 3 | 1e-07 rad/s | 0.002 rad/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | imag parts of the swing modes, power loads | andes | 3 | 4.5e-07 rad/s | 0.002 rad/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | imag parts of the swing modes, power loads | sienna | 3 | 1.3e-05 rad/s | 0.002 rad/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | imag parts of the swing modes, power loads | veragrid | 3 | 0.00017 rad/s | 0.002 rad/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | real parts of the swing modes, impedance loads | andes | 3 | 4.2e-08 1/s | 0.002 1/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | real parts of the swing modes, impedance loads | sienna | 3 | 2e-06 1/s | 0.002 1/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | real parts of the swing modes, impedance loads | veragrid | 3 | 2.6e-08 1/s | 0.002 1/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | real parts of the swing modes, power loads | andes | 3 | 2.1e-07 1/s | 0.002 1/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | real parts of the swing modes, power loads | sienna | 3 | 9.1e-06 1/s | 0.002 1/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | real parts of the swing modes, power loads | veragrid | 3 | 0.00017 1/s | 0.002 1/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas, built | frequencies of the swing modes, dc | andes | 3 | 0.013 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built | frequencies of the swing modes, dc | veragrid | 3 | 0.013 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built | frequencies of the swing modes, manual | andes | 3 | 0.011 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built | frequencies of the swing modes, manual | sienna | 3 | 0.011 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built | frequencies of the swing modes, manual | veragrid | 3 | 0.011 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built | frequencies of the swing modes, reduction | andes | 3 | 0.0079 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built | frequencies of the swing modes, reduction | sienna | 3 | 0.0079 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built | frequencies of the swing modes, reduction | veragrid | 3 | 0.0079 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built | frequencies of the swing modes, stabiliser | andes | 3 | 0.02 Hz | 0.028 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built | frequencies of the swing modes, stabiliser | sienna | 3 | 0.02 Hz | 0.028 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built | frequencies of the swing modes, stabiliser | veragrid | 3 | 0.02 Hz | 0.028 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built | frequencies of the swing modes, thyristor | andes | 3 | 0.011 Hz | 0.023 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built | frequencies of the swing modes, thyristor | sienna | 3 | 0.011 Hz | 0.023 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built | frequencies of the swing modes, thyristor | veragrid | 3 | 0.011 Hz | 0.023 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built | imag parts of the swing modes, dc | andes | 3 | 4.5e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | imag parts of the swing modes, dc | veragrid | 3 | 8.5e-08 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | imag parts of the swing modes, manual | andes | 3 | 4.3e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | imag parts of the swing modes, manual | sienna | 3 | 2.7e-06 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | imag parts of the swing modes, manual | veragrid | 3 | 1e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | imag parts of the swing modes, reduction | andes | 3 | 4.5e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | imag parts of the swing modes, reduction | sienna | 3 | 5.3e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | imag parts of the swing modes, reduction | veragrid | 3 | 3.6e-08 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | imag parts of the swing modes, stabiliser | andes | 3 | 2.5e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | imag parts of the swing modes, stabiliser | sienna | 3 | 0.00031 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | imag parts of the swing modes, stabiliser | veragrid | 3 | 8.4e-08 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | imag parts of the swing modes, thyristor | andes | 3 | 2.6e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | imag parts of the swing modes, thyristor | sienna | 3 | 8.1e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | imag parts of the swing modes, thyristor | veragrid | 3 | 4.3e-08 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | real parts of the swing modes, dc | andes | 3 | 4.1e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | real parts of the swing modes, dc | veragrid | 3 | 9.9e-09 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | real parts of the swing modes, manual | andes | 3 | 4.2e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | real parts of the swing modes, manual | sienna | 3 | 9.4e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | real parts of the swing modes, manual | veragrid | 3 | 2.6e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | real parts of the swing modes, reduction | andes | 3 | 1.1e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | real parts of the swing modes, reduction | sienna | 3 | 4.6e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | real parts of the swing modes, reduction | veragrid | 3 | 1.6e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | real parts of the swing modes, stabiliser | andes | 3 | 5.9e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | real parts of the swing modes, stabiliser | sienna | 3 | 0.00016 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | real parts of the swing modes, stabiliser | veragrid | 3 | 4.1e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | real parts of the swing modes, thyristor | andes | 3 | 3e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | real parts of the swing modes, thyristor | sienna | 3 | 6.4e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built | real parts of the swing modes, thyristor | veragrid | 3 | 3.2e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | frequencies of the swing modes, dc | andes | 3 | 0.013 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as json | frequencies of the swing modes, dc | veragrid | 3 | 0.013 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as json | frequencies of the swing modes, manual | andes | 3 | 0.011 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as json | frequencies of the swing modes, manual | sienna | 3 | 0.011 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as json | frequencies of the swing modes, manual | veragrid | 3 | 0.011 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as json | frequencies of the swing modes, reduction | andes | 3 | 0.0079 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as json | frequencies of the swing modes, reduction | sienna | 3 | 0.0079 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as json | frequencies of the swing modes, reduction | veragrid | 3 | 0.0079 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as json | frequencies of the swing modes, stabiliser | andes | 3 | 0.02 Hz | 0.028 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as json | frequencies of the swing modes, stabiliser | sienna | 3 | 0.02 Hz | 0.028 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as json | frequencies of the swing modes, stabiliser | veragrid | 3 | 0.02 Hz | 0.028 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as json | frequencies of the swing modes, thyristor | andes | 3 | 0.011 Hz | 0.023 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as json | frequencies of the swing modes, thyristor | sienna | 3 | 0.011 Hz | 0.023 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as json | frequencies of the swing modes, thyristor | veragrid | 3 | 0.011 Hz | 0.023 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as json | imag parts of the swing modes, dc | andes | 3 | 4.5e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | imag parts of the swing modes, dc | veragrid | 3 | 8.5e-08 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | imag parts of the swing modes, manual | andes | 3 | 4.3e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | imag parts of the swing modes, manual | sienna | 3 | 2.7e-06 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | imag parts of the swing modes, manual | veragrid | 3 | 1e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | imag parts of the swing modes, reduction | andes | 3 | 4.5e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | imag parts of the swing modes, reduction | sienna | 3 | 5.3e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | imag parts of the swing modes, reduction | veragrid | 3 | 3.6e-08 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | imag parts of the swing modes, stabiliser | andes | 3 | 2.5e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | imag parts of the swing modes, stabiliser | sienna | 3 | 0.00031 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | imag parts of the swing modes, stabiliser | veragrid | 3 | 8.4e-08 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | imag parts of the swing modes, thyristor | andes | 3 | 2.6e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | imag parts of the swing modes, thyristor | sienna | 3 | 8.1e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | imag parts of the swing modes, thyristor | veragrid | 3 | 4.3e-08 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | real parts of the swing modes, dc | andes | 3 | 4.1e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | real parts of the swing modes, dc | veragrid | 3 | 9.9e-09 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | real parts of the swing modes, manual | andes | 3 | 4.2e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | real parts of the swing modes, manual | sienna | 3 | 9.4e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | real parts of the swing modes, manual | veragrid | 3 | 2.6e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | real parts of the swing modes, reduction | andes | 3 | 1.1e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | real parts of the swing modes, reduction | sienna | 3 | 4.6e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | real parts of the swing modes, reduction | veragrid | 3 | 1.6e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | real parts of the swing modes, stabiliser | andes | 3 | 5.9e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | real parts of the swing modes, stabiliser | sienna | 3 | 0.00016 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | real parts of the swing modes, stabiliser | veragrid | 3 | 4.1e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | real parts of the swing modes, thyristor | andes | 3 | 3e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | real parts of the swing modes, thyristor | sienna | 3 | 6.4e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as json | real parts of the swing modes, thyristor | veragrid | 3 | 3.2e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | frequencies of the swing modes, dc | andes | 3 | 0.013 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as raw | frequencies of the swing modes, dc | veragrid | 3 | 0.013 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as raw | frequencies of the swing modes, manual | andes | 3 | 0.011 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as raw | frequencies of the swing modes, manual | sienna | 3 | 0.011 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as raw | frequencies of the swing modes, manual | veragrid | 3 | 0.011 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as raw | frequencies of the swing modes, reduction | andes | 3 | 0.0079 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as raw | frequencies of the swing modes, reduction | sienna | 3 | 0.0079 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as raw | frequencies of the swing modes, reduction | veragrid | 3 | 0.0079 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as raw | frequencies of the swing modes, stabiliser | andes | 3 | 0.02 Hz | 0.028 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as raw | frequencies of the swing modes, stabiliser | sienna | 3 | 0.02 Hz | 0.028 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as raw | frequencies of the swing modes, stabiliser | veragrid | 3 | 0.02 Hz | 0.028 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as raw | frequencies of the swing modes, thyristor | andes | 3 | 0.011 Hz | 0.023 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as raw | frequencies of the swing modes, thyristor | sienna | 3 | 0.011 Hz | 0.023 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as raw | frequencies of the swing modes, thyristor | veragrid | 3 | 0.011 Hz | 0.023 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as raw | imag parts of the swing modes, dc | andes | 3 | 4.5e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | imag parts of the swing modes, dc | veragrid | 3 | 8.5e-08 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | imag parts of the swing modes, manual | andes | 3 | 4.3e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | imag parts of the swing modes, manual | sienna | 3 | 2.7e-06 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | imag parts of the swing modes, manual | veragrid | 3 | 1e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | imag parts of the swing modes, reduction | andes | 3 | 4.5e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | imag parts of the swing modes, reduction | sienna | 3 | 5.3e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | imag parts of the swing modes, reduction | veragrid | 3 | 3.6e-08 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | imag parts of the swing modes, stabiliser | andes | 3 | 2.5e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | imag parts of the swing modes, stabiliser | sienna | 3 | 0.00031 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | imag parts of the swing modes, stabiliser | veragrid | 3 | 8.4e-08 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | imag parts of the swing modes, thyristor | andes | 3 | 2.6e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | imag parts of the swing modes, thyristor | sienna | 3 | 8.1e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | imag parts of the swing modes, thyristor | veragrid | 3 | 4.3e-08 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | real parts of the swing modes, dc | andes | 3 | 4.1e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | real parts of the swing modes, dc | veragrid | 3 | 9.9e-09 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | real parts of the swing modes, manual | andes | 3 | 4.2e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | real parts of the swing modes, manual | sienna | 3 | 9.4e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | real parts of the swing modes, manual | veragrid | 3 | 2.6e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | real parts of the swing modes, reduction | andes | 3 | 1.1e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | real parts of the swing modes, reduction | sienna | 3 | 4.6e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | real parts of the swing modes, reduction | veragrid | 3 | 1.6e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | real parts of the swing modes, stabiliser | andes | 3 | 5.9e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | real parts of the swing modes, stabiliser | sienna | 3 | 0.00016 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | real parts of the swing modes, stabiliser | veragrid | 3 | 4.1e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | real parts of the swing modes, thyristor | andes | 3 | 3e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | real parts of the swing modes, thyristor | sienna | 3 | 6.4e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as raw | real parts of the swing modes, thyristor | veragrid | 3 | 3.2e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | frequencies of the swing modes, dc | andes | 3 | 0.013 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as xlsx | frequencies of the swing modes, dc | veragrid | 3 | 0.013 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as xlsx | frequencies of the swing modes, manual | andes | 3 | 0.011 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as xlsx | frequencies of the swing modes, manual | sienna | 3 | 0.011 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as xlsx | frequencies of the swing modes, manual | veragrid | 3 | 0.011 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as xlsx | frequencies of the swing modes, reduction | andes | 3 | 0.0079 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as xlsx | frequencies of the swing modes, reduction | sienna | 3 | 0.0079 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as xlsx | frequencies of the swing modes, reduction | veragrid | 3 | 0.0079 Hz | 0.026 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as xlsx | frequencies of the swing modes, stabiliser | andes | 3 | 0.02 Hz | 0.028 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as xlsx | frequencies of the swing modes, stabiliser | sienna | 3 | 0.02 Hz | 0.028 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as xlsx | frequencies of the swing modes, stabiliser | veragrid | 3 | 0.02 Hz | 0.028 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as xlsx | frequencies of the swing modes, thyristor | andes | 3 | 0.011 Hz | 0.023 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as xlsx | frequencies of the swing modes, thyristor | sienna | 3 | 0.011 Hz | 0.023 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as xlsx | frequencies of the swing modes, thyristor | veragrid | 3 | 0.011 Hz | 0.023 Hz | published | Kundur, Power System Stability and Control, Example 12.6, table E12.4, as printed in Persson, Kundur's Two-Area System, STRI AB 2004, https://www.scribd.com/doc/294148488/Kundurs-Two-Area-System |
| `eig` | Kundur's two areas, built and opened as xlsx | imag parts of the swing modes, dc | andes | 3 | 4.5e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | imag parts of the swing modes, dc | veragrid | 3 | 8.5e-08 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | imag parts of the swing modes, manual | andes | 3 | 4.3e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | imag parts of the swing modes, manual | sienna | 3 | 2.7e-06 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | imag parts of the swing modes, manual | veragrid | 3 | 1e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | imag parts of the swing modes, reduction | andes | 3 | 4.5e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | imag parts of the swing modes, reduction | sienna | 3 | 5.3e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | imag parts of the swing modes, reduction | veragrid | 3 | 3.6e-08 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | imag parts of the swing modes, stabiliser | andes | 3 | 2.5e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | imag parts of the swing modes, stabiliser | sienna | 3 | 0.00031 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | imag parts of the swing modes, stabiliser | veragrid | 3 | 8.4e-08 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | imag parts of the swing modes, thyristor | andes | 3 | 2.6e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | imag parts of the swing modes, thyristor | sienna | 3 | 8.1e-07 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | imag parts of the swing modes, thyristor | veragrid | 3 | 4.3e-08 rad/s | 0.002 rad/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | real parts of the swing modes, dc | andes | 3 | 4.1e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | real parts of the swing modes, dc | veragrid | 3 | 9.9e-09 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | real parts of the swing modes, manual | andes | 3 | 4.2e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | real parts of the swing modes, manual | sienna | 3 | 9.4e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | real parts of the swing modes, manual | veragrid | 3 | 2.6e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | real parts of the swing modes, reduction | andes | 3 | 1.1e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | real parts of the swing modes, reduction | sienna | 3 | 4.6e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | real parts of the swing modes, reduction | veragrid | 3 | 1.6e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | real parts of the swing modes, stabiliser | andes | 3 | 5.9e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | real parts of the swing modes, stabiliser | sienna | 3 | 0.00016 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | real parts of the swing modes, stabiliser | veragrid | 3 | 4.1e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | real parts of the swing modes, thyristor | andes | 3 | 3e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | real parts of the swing modes, thyristor | sienna | 3 | 6.4e-07 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | Kundur's two areas, built and opened as xlsx | real parts of the swing modes, thyristor | veragrid | 3 | 3.2e-08 1/s | 0.002 1/s | another program | GENROU with the exciter and the stabiliser linearised in tests/published/_round_rotor.py |
| `eig` | WSCC 9, classical | frequencies of the swing modes | andes | 2 | 4.1e-05 rad/s | 0.002 rad/s | published | NPTEL 108107028 Computer Aided Power System Analysis (IIT Roorkee), module 6, lecture 8, table 6.27, https://archive.nptel.ac.in/content/storage2/courses/108107028/module6/lecture8/lecture8.pdf |
| `eig` | WSCC 9, classical | frequencies of the swing modes | sienna | 2 | 4.1e-05 rad/s | 0.002 rad/s | published | NPTEL 108107028 Computer Aided Power System Analysis (IIT Roorkee), module 6, lecture 8, table 6.27, https://archive.nptel.ac.in/content/storage2/courses/108107028/module6/lecture8/lecture8.pdf |
| `eig` | WSCC 9, classical | frequencies of the swing modes | veragrid | 2 | 4.1e-05 rad/s | 0.002 rad/s | published | NPTEL 108107028 Computer Aided Power System Analysis (IIT Roorkee), module 6, lecture 8, table 6.27, https://archive.nptel.ac.in/content/storage2/courses/108107028/module6/lecture8/lecture8.pdf |
| `eig` | WSCC 9, classical | real parts of the swing modes | andes | 2 | 3.9e-05 1/s | 0.0001 1/s | published | NPTEL 108107028 Computer Aided Power System Analysis (IIT Roorkee), module 6, lecture 8, table 6.27, https://archive.nptel.ac.in/content/storage2/courses/108107028/module6/lecture8/lecture8.pdf |
| `eig` | WSCC 9, classical | real parts of the swing modes | sienna | 2 | 3.9e-05 1/s | 0.0001 1/s | published | NPTEL 108107028 Computer Aided Power System Analysis (IIT Roorkee), module 6, lecture 8, table 6.27, https://archive.nptel.ac.in/content/storage2/courses/108107028/module6/lecture8/lecture8.pdf |
| `eig` | WSCC 9, classical | real parts of the swing modes | veragrid | 2 | 3.9e-05 1/s | 0.0001 1/s | published | NPTEL 108107028 Computer Aided Power System Analysis (IIT Roorkee), module 6, lecture 8, table 6.27, https://archive.nptel.ac.in/content/storage2/courses/108107028/module6/lecture8/lecture8.pdf |
| `eig` | WSCC 9-bus, built | natural frequencies | andes | 2 | 0.04 rad/s | 0.051 rad/s | published | Anderson and Fouad, Power System Control and Stability, example 3.2 (natural frequencies) |
| `eig` | WSCC 9-bus, built | natural frequencies | sienna | 2 | 0.04 rad/s | 0.051 rad/s | published | Anderson and Fouad, Power System Control and Stability, example 3.2 (natural frequencies) |
| `eig` | WSCC 9-bus, built | natural frequencies | veragrid | 2 | 0.04 rad/s | 0.051 rad/s | published | Anderson and Fouad, Power System Control and Stability, example 3.2 (natural frequencies) |
| `eig` | WSCC 9-bus, built and opened as json | natural frequencies | andes | 2 | 0.04 rad/s | 0.051 rad/s | published | Anderson and Fouad, Power System Control and Stability, example 3.2 (natural frequencies) |
| `eig` | WSCC 9-bus, built and opened as json | natural frequencies | sienna | 2 | 0.04 rad/s | 0.051 rad/s | published | Anderson and Fouad, Power System Control and Stability, example 3.2 (natural frequencies) |
| `eig` | WSCC 9-bus, built and opened as json | natural frequencies | veragrid | 2 | 0.04 rad/s | 0.051 rad/s | published | Anderson and Fouad, Power System Control and Stability, example 3.2 (natural frequencies) |
| `eig` | WSCC 9-bus, built and opened as raw and dyr | natural frequencies | andes | 2 | 0.04 rad/s | 0.051 rad/s | published | Anderson and Fouad, Power System Control and Stability, example 3.2 (natural frequencies) |
| `eig` | WSCC 9-bus, built and opened as raw and dyr | natural frequencies | sienna | 2 | 0.04 rad/s | 0.051 rad/s | published | Anderson and Fouad, Power System Control and Stability, example 3.2 (natural frequencies) |
| `eig` | WSCC 9-bus, built and opened as raw and dyr | natural frequencies | veragrid | 2 | 0.04 rad/s | 0.051 rad/s | published | Anderson and Fouad, Power System Control and Stability, example 3.2 (natural frequencies) |
| `eig` | WSCC 9-bus, built and opened as xlsx | natural frequencies | andes | 2 | 0.04 rad/s | 0.051 rad/s | published | Anderson and Fouad, Power System Control and Stability, example 3.2 (natural frequencies) |
| `eig` | WSCC 9-bus, built and opened as xlsx | natural frequencies | sienna | 2 | 0.04 rad/s | 0.051 rad/s | published | Anderson and Fouad, Power System Control and Stability, example 3.2 (natural frequencies) |
| `eig` | WSCC 9-bus, built and opened as xlsx | natural frequencies | veragrid | 2 | 0.04 rad/s | 0.051 rad/s | published | Anderson and Fouad, Power System Control and Stability, example 3.2 (natural frequencies) |
| `emt` | A source and a line, 50 Hz | power-frequency voltage, phase a, from the short circuit | veragrid | 1 | 0.00026 pu | 0.2 % | worked by hand | initial current of the short_circuit study times the impedance of the line |
| `emt` | A source and a line, 50 Hz | power-frequency voltage, phase b, from the short circuit | veragrid | 1 | 0.00036 pu | 0.2 % | worked by hand | initial current of the short_circuit study times the impedance of the line |
| `emt` | A source and a line, 50 Hz | power-frequency voltage, phase c, from the short circuit | veragrid | 1 | 2.5e-05 pu | 0.2 % | worked by hand | initial current of the short_circuit study times the impedance of the line |
| `emt` | A source and a line, 50 Hz | voltage at the head of the faulted line, phase a | veragrid | 8996 | 5e-05 pu | 0.0005 pu | worked by hand | i(t) = Im(I e^jwt) - Im(I e^jwt0) e^(-R/L (t - t0)), v = R i + L di/dt |
| `emt` | A source and a line, 50 Hz | voltage at the head of the faulted line, phase b | veragrid | 8996 | 0.00014 pu | 0.0005 pu | worked by hand | i(t) = Im(I e^jwt) - Im(I e^jwt0) e^(-R/L (t - t0)), v = R i + L di/dt |
| `emt` | A source and a line, 50 Hz | voltage at the head of the faulted line, phase c | veragrid | 8996 | 9.4e-05 pu | 0.0005 pu | worked by hand | i(t) = Im(I e^jwt) - Im(I e^jwt0) e^(-R/L (t - t0)), v = R i + L di/dt |
| `emt_eig` | A source, a line and a capacitor, 50 Hz | damping of the modes, X0/X1 = 1.0 | veragrid | 3 | 1.2e-10 % | 0.01 % | worked by hand | -Re(s) / |s| |
| `emt_eig` | A source, a line and a capacitor, 50 Hz | damping of the modes, X0/X1 = 2.5 | veragrid | 3 | 1.8e-10 % | 0.01 % | worked by hand | -Re(s) / |s| |
| `emt_eig` | A source, a line and a capacitor, 50 Hz | imag parts of the modes, X0/X1 = 1.0 | veragrid | 6 | 2.8e-11 1/s | 0.001 1/s or 0.001 % | worked by hand | s^2 + s R/L + 1/(L C) = 0 |
| `emt_eig` | A source, a line and a capacitor, 50 Hz | imag parts of the modes, X0/X1 = 2.5 | veragrid | 6 | 1.8e-11 1/s | 0.001 1/s or 0.001 % | worked by hand | s^2 + s R/L + 1/(L C) = 0 |
| `emt_eig` | A source, a line and a capacitor, 50 Hz | real parts of the modes, X0/X1 = 1.0 | veragrid | 6 | 9.5e-10 1/s | 0.001 1/s or 0.001 % | worked by hand | s^2 + s R/L + 1/(L C) = 0 |
| `emt_eig` | A source, a line and a capacitor, 50 Hz | real parts of the modes, X0/X1 = 2.5 | veragrid | 6 | 9.5e-10 1/s | 0.001 1/s or 0.001 % | worked by hand | s^2 + s R/L + 1/(L C) = 0 |
| `equivalent` | 7 buses with a phase shifter | added loads, p_mw | pandapower | 4 | 4.9e-07 MW | 0.001 MW | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `equivalent` | 7 buses with a phase shifter | added loads, p_mw | veragrid | 4 | 1.1e-12 MW | 0.001 MW | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `equivalent` | 7 buses with a phase shifter | added loads, q_mvar | pandapower | 4 | 1e-06 MVAr | 0.001 MVAr | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `equivalent` | 7 buses with a phase shifter | added loads, q_mvar | veragrid | 4 | 5.1e-13 MVAr | 0.001 MVAr | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `equivalent` | 7 buses with a phase shifter | r of the branches | pandapower | 1 | 6.9e-18 pu | 1e-07 pu or 0.001 % | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `equivalent` | 7 buses with a phase shifter | r of the branches | veragrid | 1 | 0 pu | 1e-07 pu or 0.001 % | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `equivalent` | 7 buses with a phase shifter | voltages of the smaller network | pandapower | 4 | 9.4e-10 pu | 1e-06 pu | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `equivalent` | 7 buses with a phase shifter | voltages of the smaller network | veragrid | 4 | 2.2e-16 pu | 1e-06 pu | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `equivalent` | 7 buses with a phase shifter | x of the branches | pandapower | 1 | 0 pu | 1e-07 pu or 0.001 % | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `equivalent` | 7 buses with a phase shifter | x of the branches | veragrid | 1 | 2.8e-17 pu | 1e-07 pu or 0.001 % | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `equivalent` | Wood and Wollenberg 6-bus | added loads, p_mw | pandapower | 4 | 5.2e-14 MW | 0.001 MW | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `equivalent` | Wood and Wollenberg 6-bus | added loads, p_mw | veragrid | 4 | 7.4e-09 MW | 0.001 MW | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `equivalent` | Wood and Wollenberg 6-bus | added loads, q_mvar | pandapower | 4 | 5.8e-13 MVAr | 0.001 MVAr | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `equivalent` | Wood and Wollenberg 6-bus | added loads, q_mvar | veragrid | 4 | 9.7e-09 MVAr | 0.001 MVAr | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `equivalent` | Wood and Wollenberg 6-bus | r of the branches | pandapower | 6 | 3.3e-16 pu | 1e-07 pu or 0.001 % | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `equivalent` | Wood and Wollenberg 6-bus | r of the branches | veragrid | 6 | 3.3e-16 pu | 1e-07 pu or 0.001 % | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `equivalent` | Wood and Wollenberg 6-bus | voltages of the smaller network | pandapower | 4 | 4.4e-16 pu | 1e-06 pu | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `equivalent` | Wood and Wollenberg 6-bus | voltages of the smaller network | veragrid | 4 | 1.1e-11 pu | 1e-06 pu | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `equivalent` | Wood and Wollenberg 6-bus | x of the branches | pandapower | 6 | 4.4e-16 pu | 1e-07 pu or 0.001 % | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `equivalent` | Wood and Wollenberg 6-bus | x of the branches | veragrid | 6 | 4.4e-16 pu | 1e-07 pu or 0.001 % | worked by hand | the elimination of the buses from the admittance matrix with numpy, in the test |
| `expansion` | PowerModels case3_tnep | cost of the lines at 30 degrees | pandapower | 1 | 0 | 0.001 | published | PowerModels.jl v0.21.7, test/tnep.jl (github.com/lanl-ansi/PowerModels.jl) |
| `expansion` | PowerModels case3_tnep | cost of the lines at 60 degrees | pandapower | 1 | 0 | 0.001 | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `expansion` | garver6 | cost of the lines | pandapower | 1 | 0 M$ | 0.001 M$ | published | Zhang et al., Transmission expansion planning using an AC model, table VI, the DC model (optimization-online.org/wp-content/uploads/2013/01/3722.pdf) |
| `expansion` | garver6 | cost of the lines, own program | pandapower | 1 | 0 M$ | 0.001 M$ | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `expansion` | garver6 | lines built | pandapower | 1 | 0 | exact | published | Zhang et al., Transmission expansion planning using an AC model, table VI, the DC model (optimization-online.org/wp-content/uploads/2013/01/3722.pdf) |
| `expansion` | garver6_fixed | cost of the lines | pandapower | 1 | 0 M$ | 0.001 M$ | published | arXiv 1412.6961, section 3, Garver's system without redispatch |
| `expansion` | garver6_fixed | cost of the lines, own program | pandapower | 1 | 0 M$ | 0.001 M$ | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `expansion` | garver6_fixed | lines built | pandapower | 1 | 0 | exact | published | arXiv 1412.6961, section 3, Garver's system without redispatch |
| `harmonics` | mesh6 | total distortion, YNd | veragrid | 18 | 6e-05 % | 1e-05 % or 0.001 % | another program | harmonic bus impedances of the sequence of each order, tests/published/_network.py |
| `harmonics` | mesh6 | total distortion, YNyn | veragrid | 18 | 5.9e-08 % | 1e-05 % or 0.001 % | another program | harmonic bus impedances of the sequence of each order, tests/published/_network.py |
| `harmonics` | mesh6 | voltages of order 3, YNd | veragrid | 18 | 1.1e-09 % | 1e-05 % or 0.001 % | another program | harmonic bus impedances of the sequence of each order, tests/published/_network.py |
| `harmonics` | mesh6 | voltages of order 3, YNyn | veragrid | 18 | 5.2e-10 % | 1e-05 % or 0.001 % | another program | harmonic bus impedances of the sequence of each order, tests/published/_network.py |
| `harmonics` | mesh6 | voltages of order 5, YNd | veragrid | 18 | 6e-05 % | 1e-05 % or 0.001 % | another program | harmonic bus impedances of the sequence of each order, tests/published/_network.py |
| `harmonics` | mesh6 | voltages of order 5, YNyn | veragrid | 18 | 5.9e-08 % | 1e-05 % or 0.001 % | another program | harmonic bus impedances of the sequence of each order, tests/published/_network.py |
| `harmonics` | mesh6 | voltages of order 7, YNd | veragrid | 18 | 1.6e-06 % | 1e-05 % or 0.001 % | another program | harmonic bus impedances of the sequence of each order, tests/published/_network.py |
| `harmonics` | mesh6 | voltages of order 7, YNyn | veragrid | 18 | 1.5e-09 % | 1e-05 % or 0.001 % | another program | harmonic bus impedances of the sequence of each order, tests/published/_network.py |
| `harmonics` | wscc9_classical | total distortion, YNd | veragrid | 27 | 6.8e-07 % | 1e-05 % or 0.001 % | another program | harmonic bus impedances of the sequence of each order, tests/published/_network.py |
| `harmonics` | wscc9_classical | total distortion, YNyn | veragrid | 27 | 6.8e-07 % | 1e-05 % or 0.001 % | another program | harmonic bus impedances of the sequence of each order, tests/published/_network.py |
| `harmonics` | wscc9_classical | voltages of order 11, YNd | veragrid | 27 | 2.6e-08 % | 1e-05 % or 0.001 % | another program | harmonic bus impedances of the sequence of each order, tests/published/_network.py |
| `harmonics` | wscc9_classical | voltages of order 11, YNyn | veragrid | 27 | 2.6e-08 % | 1e-05 % or 0.001 % | another program | harmonic bus impedances of the sequence of each order, tests/published/_network.py |
| `harmonics` | wscc9_classical | voltages of order 3, YNd | veragrid | 27 | 1.1e-08 % | 1e-05 % or 0.001 % | another program | harmonic bus impedances of the sequence of each order, tests/published/_network.py |
| `harmonics` | wscc9_classical | voltages of order 3, YNyn | veragrid | 27 | 1.5e-08 % | 1e-05 % or 0.001 % | another program | harmonic bus impedances of the sequence of each order, tests/published/_network.py |
| `harmonics` | wscc9_classical | voltages of order 5, YNd | veragrid | 27 | 9.2e-08 % | 1e-05 % or 0.001 % | another program | harmonic bus impedances of the sequence of each order, tests/published/_network.py |
| `harmonics` | wscc9_classical | voltages of order 5, YNyn | veragrid | 27 | 9.2e-08 % | 1e-05 % or 0.001 % | another program | harmonic bus impedances of the sequence of each order, tests/published/_network.py |
| `harmonics` | wscc9_classical | voltages of order 7, YNd | veragrid | 27 | 6.7e-07 % | 1e-05 % or 0.001 % | another program | harmonic bus impedances of the sequence of each order, tests/published/_network.py |
| `harmonics` | wscc9_classical | voltages of order 7, YNyn | veragrid | 27 | 6.7e-07 % | 1e-05 % or 0.001 % | another program | harmonic bus impedances of the sequence of each order, tests/published/_network.py |
| `inputs_analysis` | 7 buses with a phase shifter | balance_mw | veragrid | 2 | 0 MW | 1e-06 MW | worked by hand | the sums over the tables of the case, in the test |
| `inputs_analysis` | 7 buses with a phase shifter | generation_mw | veragrid | 2 | 0 MW | 1e-06 MW | worked by hand | the sums over the tables of the case, in the test |
| `inputs_analysis` | 7 buses with a phase shifter | load_mw | veragrid | 2 | 0 MW | 1e-06 MW | worked by hand | the sums over the tables of the case, in the test |
| `inputs_analysis` | 7 buses with a phase shifter | p_max_mw | veragrid | 2 | 0 MW | 1e-06 MW | worked by hand | the sums over the tables of the case, in the test |
| `inputs_analysis` | 7 buses with a phase shifter | p_min_mw | veragrid | 2 | 0 MW | 1e-06 MW | worked by hand | the sums over the tables of the case, in the test |
| `investments` | four buses | loss_mw of every combination | veragrid | 8 | 6.2e-10 MW | 0.0001 MW | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `investments` | four buses | overload_score of every combination | veragrid | 8 | 1.3e-08 % | 0.002 % | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `investments` | four buses | total_score of every combination | veragrid | 8 | 1.3e-08 1 | 0.002 1 | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `investments` | four buses | voltage_score of every combination | veragrid | 8 | 7e-12 pu | 0.0001 pu | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `line_temperature` | 7 buses with a phase shifter | losses with the lines warm, rated_rise | pandapower | 1 | 4.5e-12 MW | 0.0001 % | worked by hand | the rise in proportion to the losses, solved in the test |
| `line_temperature` | 7 buses with a phase shifter | losses with the lines warm, weather | pandapower | 1 | 0.00082 MW | 0.2 % | another program | the heat balance of IEEE Std 738-2012, equations 3a, 3b, 4a, 5a, 13a, 14a and 15a as in https://github.com/statnett/linerate, solved in the test |
| `line_temperature` | 7 buses with a phase shifter | temperature of the lines, rated_rise | pandapower | 2 | 1.5e-11 °C | 0.001 °C | worked by hand | the rise in proportion to the losses, solved in the test |
| `line_temperature` | 7 buses with a phase shifter | temperature of the lines, weather | pandapower | 2 | 0.57 °C | 1 °C | another program | the heat balance of IEEE Std 738-2012, equations 3a, 3b, 4a, 5a, 13a, 14a and 15a as in https://github.com/statnett/linerate, solved in the test |
| `line_temperature` | Wood and Wollenberg 6-bus | losses with the lines warm, rated_rise | pandapower | 1 | 2.4e-09 MW | 0.0001 % | worked by hand | the rise in proportion to the losses, solved in the test |
| `line_temperature` | Wood and Wollenberg 6-bus | losses with the lines warm, weather | pandapower | 1 | 0.0022 MW | 0.2 % | another program | the heat balance of IEEE Std 738-2012, equations 3a, 3b, 4a, 5a, 13a, 14a and 15a as in https://github.com/statnett/linerate, solved in the test |
| `line_temperature` | Wood and Wollenberg 6-bus | temperature of the lines, rated_rise | pandapower | 2 | 1.8e-09 °C | 0.001 °C | worked by hand | the rise in proportion to the losses, solved in the test |
| `line_temperature` | Wood and Wollenberg 6-bus | temperature of the lines, weather | pandapower | 2 | 0.5 °C | 1 °C | another program | the heat balance of IEEE Std 738-2012, equations 3a, 3b, 4a, 5a, 13a, 14a and 15a as in https://github.com/statnett/linerate, solved in the test |
| `matrices` | 7 buses with a phase shifter | adjacency | veragrid | 49 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | bbus | pandapower | 49 | 3.6e-15 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | bbus | veragrid | 49 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | bf | pandapower | 70 | 1.8e-15 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | bf | veragrid | 70 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | flows after each outage by the lodf | pandapower | 63 | 5.7e-14 MW | 1e-05 MW | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | flows after each outage by the lodf | veragrid | 63 | 8.5e-14 MW | 1e-05 MW | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | flows after the loss of each pair of buses by the lodf | sienna | 42 | 6.5e-07 MW | 0.001 MW | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | incidence | pandapower | 70 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | incidence | sienna | 56 | 0 pu | 4.8e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | incidence | veragrid | 70 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | ptdf | pandapower | 70 | 1.5e-16 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | ptdf | sienna | 56 | 7.1e-09 pu | 4.8e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | ptdf | veragrid | 70 | 3.3e-16 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | ybus | pandapower | 49 | 8.9e-16 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | ybus | sienna | 49 | 3e-07 pu | 2.2e-05 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | ybus | veragrid | 49 | 8.9e-16 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | ybus, imaginary part | pandapower | 49 | 7.1e-15 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | ybus, imaginary part | sienna | 49 | 1.4e-06 pu | 2.2e-05 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | ybus, imaginary part | veragrid | 49 | 3.6e-15 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | yf | pandapower | 70 | 3.3e-16 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | yf | veragrid | 70 | 2.2e-16 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | yf, imaginary part | pandapower | 70 | 5.3e-15 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | yf, imaginary part | veragrid | 70 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | yt | pandapower | 70 | 8.9e-16 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | yt | veragrid | 70 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | yt, imaginary part | pandapower | 70 | 3.6e-15 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | 7 buses with a phase shifter | yt, imaginary part | veragrid | 70 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | adjacency | veragrid | 36 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | bbus | pandapower | 36 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | bbus | veragrid | 36 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | bf | pandapower | 66 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | bf | veragrid | 66 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | flows after each outage by the lodf | pandapower | 110 | 6.4e-14 MW | 1e-05 MW | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | flows after each outage by the lodf | veragrid | 110 | 7.1e-14 MW | 1e-05 MW | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | flows after the loss of each pair of buses by the lodf | sienna | 110 | 6.1e-07 MW | 0.001 MW | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | incidence | pandapower | 66 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | incidence | sienna | 66 | 0 pu | 4.8e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | incidence | veragrid | 66 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | otdf without branch 2-4 | pandapower | 66 | 6.7e-16 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | ptdf | pandapower | 66 | 1.7e-16 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | ptdf | sienna | 66 | 2.5e-08 pu | 4.8e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | ptdf | veragrid | 66 | 1.1e-16 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | ybus | pandapower | 36 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | ybus | sienna | 36 | 3e-07 pu | 1.2e-05 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | ybus | veragrid | 36 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | ybus, imaginary part | pandapower | 36 | 1.8e-15 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | ybus, imaginary part | sienna | 36 | 1.2e-06 pu | 1.2e-05 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | ybus, imaginary part | veragrid | 36 | 1.8e-15 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | yf | pandapower | 66 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | yf | veragrid | 66 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | yf, imaginary part | pandapower | 66 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | yf, imaginary part | veragrid | 66 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | yt | pandapower | 66 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | yt | veragrid | 66 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | yt, imaginary part | pandapower | 66 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `matrices` | Wood and Wollenberg 6-bus | yt, imaginary part | veragrid | 66 | 0 pu | 1e-07 pu | worked by hand | worked out from the reactances and ratios of the case with numpy, tests/published/_net.py |
| `nodal_capacity` | Overbye 5-bus | generation each bus can take | veragrid | 5 | 1.1e-13 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `nodal_capacity` | Overbye 5-bus | generation the buses can take together | veragrid | 1 | 0 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `nodal_capacity` | Overbye 5-bus | load each bus can take | veragrid | 5 | 5.7e-14 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `nodal_capacity` | Overbye 5-bus | load the buses can take together | veragrid | 1 | 1.1e-13 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `nodal_capacity` | PGLib IEEE RTS 24-bus | generation each bus can take | veragrid | 4 | 2.3e-12 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `nodal_capacity` | PGLib IEEE RTS 24-bus | generation the buses can take together | veragrid | 1 | 1.4e-12 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `nodal_capacity` | PGLib IEEE RTS 24-bus | load each bus can take | veragrid | 4 | 8e-13 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `nodal_capacity` | PGLib IEEE RTS 24-bus | load the buses can take together | veragrid | 1 | 2e-12 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `opf` | 7 buses with a phase shifter | AC dispatch | pandapower | 3 | 0.0019 MW | 0.05 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | AC dispatch | sienna | 3 | 1.2e-05 MW | 0.05 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | AC dispatch | veragrid | 3 | 2.7e-08 MW | 0.05 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | DC dispatch | pandapower | 3 | 6.3e-09 MW | 0.01 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | DC dispatch | sienna | 3 | 3.8e-09 MW | 0.01 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | DC dispatch | veragrid | 3 | 7e-05 MW | 0.01 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | DC flows | pandapower | 10 | 2.7e-09 MW | 0.01 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | DC flows | sienna | 10 | 1.8e-13 MW | 0.01 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | DC flows | veragrid | 10 | 2.8e-13 MW | 0.01 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | DC prices | pandapower | 7 | 1e-09 $/MWh | 0.01 $/MWh | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | DC prices | sienna | 7 | 2.2e-09 $/MWh | 0.01 $/MWh | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | DC prices | veragrid | 7 | 5.8e-05 $/MWh | 0.01 $/MWh | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | cost of the DC dispatch | pandapower | 1 | 1.2e-08 $/h | 0.05 $/h | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | cost of the DC dispatch | sienna | 1 | 4.5e-13 $/h | 0.05 $/h | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | cost of the DC dispatch | veragrid | 1 | 3.9e-10 $/h | 0.05 $/h | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | flows of the AC dispatch | pandapower | 10 | 0.00096 MW | 0.05 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | flows of the AC dispatch | sienna | 10 | 7.4e-06 MW | 0.05 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | flows of the AC dispatch | veragrid | 10 | 1.5e-08 MW | 0.05 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | prices of the AC dispatch | pandapower | 7 | 0.0004 $/MWh | 0.01 $/MWh | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | prices of the AC dispatch | sienna | 7 | 0.00054 $/MWh | 0.01 $/MWh | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | prices of the AC dispatch | veragrid | 7 | 0.00053 $/MWh | 0.01 $/MWh | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | voltages of the AC dispatch | pandapower | 7 | 6e-06 pu | 0.0002 pu | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | voltages of the AC dispatch | sienna | 7 | 9.9e-09 pu | 0.0002 pu | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | voltages of the AC dispatch | veragrid | 7 | 6.6e-11 pu | 0.0002 pu | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | MATPOWER case118 | cost of the AC dispatch | pandapower | 1 | 0.0064 $/h | 0.01 $/h | published | MATPOWER's AC optimal power flow, C. Coffrin and others, arXiv:1411.0359, table 1 |
| `opf` | MATPOWER case118 | cost of the AC dispatch | sienna | 1 | 0.004 $/h | 0.01 $/h | published | MATPOWER's AC optimal power flow, C. Coffrin and others, arXiv:1411.0359, table 1 |
| `opf` | MATPOWER case118 | cost of the AC dispatch | veragrid | 1 | 0.0041 $/h | 0.01 $/h | published | MATPOWER's AC optimal power flow, C. Coffrin and others, arXiv:1411.0359, table 1 |
| `opf` | MATPOWER case14 | cost of the AC dispatch | pandapower | 1 | 0.0049 $/h | 0.01 $/h | published | MATPOWER's AC optimal power flow, C. Coffrin and others, arXiv:1411.0359, table 1 |
| `opf` | MATPOWER case14 | cost of the AC dispatch | sienna | 1 | 0.0053 $/h | 0.01 $/h | published | MATPOWER's AC optimal power flow, C. Coffrin and others, arXiv:1411.0359, table 1 |
| `opf` | MATPOWER case14 | cost of the AC dispatch | veragrid | 1 | 0.0053 $/h | 0.01 $/h | published | MATPOWER's AC optimal power flow, C. Coffrin and others, arXiv:1411.0359, table 1 |
| `opf` | MATPOWER case9 | AC dispatch | pandapower | 3 | 9.4e-05 MW | 0.05 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | MATPOWER case9 | AC dispatch | sienna | 3 | 8.7e-08 MW | 0.05 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | MATPOWER case9 | AC dispatch | veragrid | 3 | 4e-08 MW | 0.05 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | MATPOWER case9 | cost of the AC dispatch | pandapower | 1 | 0.0035 $/h | 0.01 $/h | published | MATPOWER's AC optimal power flow, C. Coffrin and others, arXiv:1411.0359, table 1 |
| `opf` | MATPOWER case9 | cost of the AC dispatch | sienna | 1 | 0.0038 $/h | 0.01 $/h | published | MATPOWER's AC optimal power flow, C. Coffrin and others, arXiv:1411.0359, table 1 |
| `opf` | MATPOWER case9 | cost of the AC dispatch | veragrid | 1 | 0.0038 $/h | 0.01 $/h | published | MATPOWER's AC optimal power flow, C. Coffrin and others, arXiv:1411.0359, table 1 |
| `opf` | MATPOWER case9 | flows of the AC dispatch | pandapower | 9 | 0.00024 MW | 0.05 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | MATPOWER case9 | flows of the AC dispatch | sienna | 9 | 1.5e-07 MW | 0.05 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | MATPOWER case9 | flows of the AC dispatch | veragrid | 9 | 4e-08 MW | 0.05 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | MATPOWER case9 | prices of the AC dispatch | pandapower | 9 | 2.3e-05 $/MWh | 0.01 $/MWh | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | MATPOWER case9 | prices of the AC dispatch | sienna | 9 | 2.9e-06 $/MWh | 0.01 $/MWh | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | MATPOWER case9 | prices of the AC dispatch | veragrid | 9 | 2.9e-06 $/MWh | 0.01 $/MWh | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | MATPOWER case9 | voltages of the AC dispatch | pandapower | 9 | 4.9e-05 pu | 0.0002 pu | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | MATPOWER case9 | voltages of the AC dispatch | sienna | 9 | 2.2e-08 pu | 0.0002 pu | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | MATPOWER case9 | voltages of the AC dispatch | veragrid | 9 | 6e-10 pu | 0.0002 pu | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case14_ieee | cost of the AC dispatch | pandapower | 1 | 0.019 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case14_ieee | cost of the AC dispatch | sienna | 1 | 0.02 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case14_ieee | cost of the AC dispatch | veragrid | 1 | 0.02 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case14_ieee | cost of the DC dispatch | pandapower | 1 | 0.026 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case14_ieee | cost of the DC dispatch | sienna | 1 | 0.026 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case14_ieee | cost of the DC dispatch | veragrid | 1 | 0.026 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case14_ieee | least cost of the DC dispatch | pandapower | 1 | 1.3e-07 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case14_ieee | least cost of the DC dispatch | sienna | 1 | 4.5e-13 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case14_ieee | least cost of the DC dispatch | veragrid | 1 | 1.4e-12 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case24_ieee_rts | cost of the AC dispatch | pandapower | 1 | 0.2 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case24_ieee_rts | cost of the AC dispatch | sienna | 1 | 0.2 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case24_ieee_rts | cost of the AC dispatch | veragrid | 1 | 0.2 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case24_ieee_rts | cost of the DC dispatch | pandapower | 1 | 0.24 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case24_ieee_rts | cost of the DC dispatch | sienna | 1 | 0.24 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case24_ieee_rts | cost of the DC dispatch | veragrid | 1 | 0.24 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case24_ieee_rts | least cost of the DC dispatch | pandapower | 1 | 1.1e-08 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case24_ieee_rts | least cost of the DC dispatch | sienna | 1 | 6.5e-11 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case24_ieee_rts | least cost of the DC dispatch | veragrid | 1 | 3.9e-10 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case30_ieee | cost of the AC dispatch | pandapower | 1 | 0.015 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case30_ieee | cost of the AC dispatch | sienna | 1 | 0.015 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case30_ieee | cost of the AC dispatch | veragrid | 1 | 0.015 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case30_ieee | least cost of the DC dispatch | pandapower | 1 | 1.9e-08 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case30_ieee | least cost of the DC dispatch | sienna | 1 | 2.5e-11 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case30_ieee | least cost of the DC dispatch | veragrid | 1 | 2.1e-11 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case3_lmbd | cost of the AC dispatch | pandapower | 1 | 0.044 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case3_lmbd | cost of the AC dispatch | sienna | 1 | 0.043 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case3_lmbd | cost of the AC dispatch | veragrid | 1 | 0.043 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case3_lmbd | least cost of the DC dispatch | pandapower | 1 | 1.7e-07 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case3_lmbd | least cost of the DC dispatch | sienna | 1 | 9.1e-13 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case3_lmbd | least cost of the DC dispatch | veragrid | 1 | 0 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case57_ieee | cost of the AC dispatch | pandapower | 1 | 0.34 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case57_ieee | cost of the AC dispatch | sienna | 1 | 0.34 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case57_ieee | cost of the AC dispatch | veragrid | 1 | 0.34 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case57_ieee | cost of the DC dispatch | pandapower | 1 | 0.052 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case57_ieee | cost of the DC dispatch | sienna | 1 | 0.052 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case57_ieee | cost of the DC dispatch | veragrid | 1 | 0.052 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case57_ieee | least cost of the DC dispatch | pandapower | 1 | 2.7e-07 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case57_ieee | least cost of the DC dispatch | sienna | 1 | 6.5e-11 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case57_ieee | least cost of the DC dispatch | veragrid | 1 | 7.3e-12 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case5_pjm | DC dispatch | pandapower | 5 | 0.0048 MW | 0.0051 MW | published | the PJM five-bus system, https://prep-next.github.io/PREP-SHOT/en/latest/PJM5.html, from MATPOWER's case5 |
| `opf` | PGLib-OPF case5_pjm | DC dispatch | sienna | 5 | 0.0048 MW | 0.0051 MW | published | the PJM five-bus system, https://prep-next.github.io/PREP-SHOT/en/latest/PJM5.html, from MATPOWER's case5 |
| `opf` | PGLib-OPF case5_pjm | DC dispatch | veragrid | 5 | 0.0048 MW | 0.0051 MW | published | the PJM five-bus system, https://prep-next.github.io/PREP-SHOT/en/latest/PJM5.html, from MATPOWER's case5 |
| `opf` | PGLib-OPF case5_pjm | DC prices | pandapower | 5 | 0.0045 $/MWh | 0.0051 $/MWh | published | the PJM five-bus system, https://prep-next.github.io/PREP-SHOT/en/latest/PJM5.html, from MATPOWER's case5 |
| `opf` | PGLib-OPF case5_pjm | DC prices | sienna | 5 | 0.0045 $/MWh | 0.0051 $/MWh | published | the PJM five-bus system, https://prep-next.github.io/PREP-SHOT/en/latest/PJM5.html, from MATPOWER's case5 |
| `opf` | PGLib-OPF case5_pjm | DC prices | veragrid | 5 | 0.0045 $/MWh | 0.0051 $/MWh | published | the PJM five-bus system, https://prep-next.github.io/PREP-SHOT/en/latest/PJM5.html, from MATPOWER's case5 |
| `opf` | PGLib-OPF case5_pjm | cost of the AC dispatch | pandapower | 1 | 0.11 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case5_pjm | cost of the AC dispatch | sienna | 1 | 0.11 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case5_pjm | cost of the AC dispatch | veragrid | 1 | 0.11 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case5_pjm | cost of the DC dispatch | pandapower | 1 | 0.1 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case5_pjm | cost of the DC dispatch | pandapower | 1 | 0.0069 $/h | 0.01 $/h | published | the PJM five-bus system, https://prep-next.github.io/PREP-SHOT/en/latest/PJM5.html, from MATPOWER's case5 |
| `opf` | PGLib-OPF case5_pjm | cost of the DC dispatch | sienna | 1 | 0.1 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case5_pjm | cost of the DC dispatch | sienna | 1 | 0.0069 $/h | 0.01 $/h | published | the PJM five-bus system, https://prep-next.github.io/PREP-SHOT/en/latest/PJM5.html, from MATPOWER's case5 |
| `opf` | PGLib-OPF case5_pjm | cost of the DC dispatch | veragrid | 1 | 0.1 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case5_pjm | cost of the DC dispatch | veragrid | 1 | 0.0069 $/h | 0.01 $/h | published | the PJM five-bus system, https://prep-next.github.io/PREP-SHOT/en/latest/PJM5.html, from MATPOWER's case5 |
| `opf` | PGLib-OPF case5_pjm | flow on the line at its limit | pandapower | 1 | 7.7e-10 MW | 0.0051 MW | published | the PJM five-bus system, https://prep-next.github.io/PREP-SHOT/en/latest/PJM5.html, from MATPOWER's case5 |
| `opf` | PGLib-OPF case5_pjm | flow on the line at its limit | sienna | 1 | 2.8e-14 MW | 0.0051 MW | published | the PJM five-bus system, https://prep-next.github.io/PREP-SHOT/en/latest/PJM5.html, from MATPOWER's case5 |
| `opf` | PGLib-OPF case5_pjm | flow on the line at its limit | veragrid | 1 | 0 MW | 0.0051 MW | published | the PJM five-bus system, https://prep-next.github.io/PREP-SHOT/en/latest/PJM5.html, from MATPOWER's case5 |
| `opf` | PGLib-OPF case5_pjm | least cost of the DC dispatch | pandapower | 1 | 1.9e-07 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case5_pjm | least cost of the DC dispatch | sienna | 1 | 1.5e-11 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case5_pjm | least cost of the DC dispatch | veragrid | 1 | 1.5e-11 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | Sun and Tesfatsion 5-node | DC dispatch | pandapower | 5 | 0.0042 MW | 0.0051 MW | published | J. Sun and L. Tesfatsion, DC Optimal Power Flow Formulation and Solution Using QuadProgJ, IEEE PES General Meeting 2007, tables III and IV, hour 0 |
| `opf` | Sun and Tesfatsion 5-node | DC dispatch | sienna | 5 | 0.0042 MW | 0.0051 MW | published | J. Sun and L. Tesfatsion, DC Optimal Power Flow Formulation and Solution Using QuadProgJ, IEEE PES General Meeting 2007, tables III and IV, hour 0 |
| `opf` | Sun and Tesfatsion 5-node | DC dispatch | veragrid | 5 | 0.0042 MW | 0.0051 MW | published | J. Sun and L. Tesfatsion, DC Optimal Power Flow Formulation and Solution Using QuadProgJ, IEEE PES General Meeting 2007, tables III and IV, hour 0 |
| `opf` | Sun and Tesfatsion 5-node | DC flows | pandapower | 6 | 0.0043 MW | 0.0051 MW | published | J. Sun and L. Tesfatsion, DC Optimal Power Flow Formulation and Solution Using QuadProgJ, IEEE PES General Meeting 2007, tables III and IV, hour 0 |
| `opf` | Sun and Tesfatsion 5-node | DC flows | sienna | 6 | 0.0043 MW | 0.0051 MW | published | J. Sun and L. Tesfatsion, DC Optimal Power Flow Formulation and Solution Using QuadProgJ, IEEE PES General Meeting 2007, tables III and IV, hour 0 |
| `opf` | Sun and Tesfatsion 5-node | DC flows | veragrid | 6 | 0.0042 MW | 0.0051 MW | published | J. Sun and L. Tesfatsion, DC Optimal Power Flow Formulation and Solution Using QuadProgJ, IEEE PES General Meeting 2007, tables III and IV, hour 0 |
| `opf` | Sun and Tesfatsion 5-node | DC prices | pandapower | 5 | 0.0043 $/MWh | 0.0051 $/MWh | published | J. Sun and L. Tesfatsion, DC Optimal Power Flow Formulation and Solution Using QuadProgJ, IEEE PES General Meeting 2007, tables III and IV, hour 0 |
| `opf` | Sun and Tesfatsion 5-node | DC prices | sienna | 5 | 0.0043 $/MWh | 0.0051 $/MWh | published | J. Sun and L. Tesfatsion, DC Optimal Power Flow Formulation and Solution Using QuadProgJ, IEEE PES General Meeting 2007, tables III and IV, hour 0 |
| `opf` | Sun and Tesfatsion 5-node | DC prices | veragrid | 5 | 0.0043 $/MWh | 0.0051 $/MWh | published | J. Sun and L. Tesfatsion, DC Optimal Power Flow Formulation and Solution Using QuadProgJ, IEEE PES General Meeting 2007, tables III and IV, hour 0 |
| `opf` | Sun and Tesfatsion 5-node | cost of the DC dispatch | pandapower | 1 | 8.6e-08 $/h | 0.01 $/h | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | Sun and Tesfatsion 5-node | cost of the DC dispatch | sienna | 1 | 0 $/h | 0.01 $/h | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | Sun and Tesfatsion 5-node | cost of the DC dispatch | veragrid | 1 | 1.5e-10 $/h | 0.01 $/h | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | WSCC 9-bus, built | least cost, AC | pandapower | 1 | 0.0035 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built | least cost, AC | sienna | 1 | 0.0038 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built | least cost, AC | veragrid | 1 | 0.0038 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built | least cost, DC | pandapower | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built | least cost, DC | sienna | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built | least cost, DC | veragrid | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as json | least cost, AC | pandapower | 1 | 0.0035 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as json | least cost, AC | sienna | 1 | 0.0038 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as json | least cost, AC | veragrid | 1 | 0.0038 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as json | least cost, DC | pandapower | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as json | least cost, DC | sienna | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as json | least cost, DC | veragrid | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as m | least cost, AC | pandapower | 1 | 0.0035 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as m | least cost, AC | sienna | 1 | 0.0038 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as m | least cost, AC | veragrid | 1 | 0.0038 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as m | least cost, DC | pandapower | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as m | least cost, DC | sienna | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as m | least cost, DC | veragrid | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as xlsx | least cost, AC | pandapower | 1 | 0.0035 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as xlsx | least cost, AC | sienna | 1 | 0.0038 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as xlsx | least cost, AC | veragrid | 1 | 0.0038 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as xlsx | least cost, DC | pandapower | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as xlsx | least cost, DC | sienna | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as xlsx | least cost, DC | veragrid | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | Wood and Wollenberg 6-bus | AC dispatch | pandapower | 3 | 7.6e-05 MW | 0.05 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | Wood and Wollenberg 6-bus | AC dispatch | sienna | 3 | 6.2e-06 MW | 0.05 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | Wood and Wollenberg 6-bus | AC dispatch | veragrid | 3 | 4e-08 MW | 0.05 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | Wood and Wollenberg 6-bus | cost of the AC dispatch | pandapower | 1 | 0.0046 $/h | 0.01 $/h | published | MATPOWER's AC optimal power flow, C. Coffrin and others, arXiv:1411.0359, table 1 |
| `opf` | Wood and Wollenberg 6-bus | cost of the AC dispatch | sienna | 1 | 0.0045 $/h | 0.01 $/h | published | MATPOWER's AC optimal power flow, C. Coffrin and others, arXiv:1411.0359, table 1 |
| `opf` | Wood and Wollenberg 6-bus | cost of the AC dispatch | veragrid | 1 | 0.0045 $/h | 0.01 $/h | published | MATPOWER's AC optimal power flow, C. Coffrin and others, arXiv:1411.0359, table 1 |
| `opf` | Wood and Wollenberg 6-bus | flows of the AC dispatch | pandapower | 11 | 3.3e-05 MW | 0.05 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | Wood and Wollenberg 6-bus | flows of the AC dispatch | sienna | 11 | 2.7e-06 MW | 0.05 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | Wood and Wollenberg 6-bus | flows of the AC dispatch | veragrid | 11 | 1.7e-08 MW | 0.05 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | Wood and Wollenberg 6-bus | prices of the AC dispatch | pandapower | 6 | 0.00061 $/MWh | 0.01 $/MWh | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | Wood and Wollenberg 6-bus | prices of the AC dispatch | sienna | 6 | 0.00064 $/MWh | 0.01 $/MWh | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | Wood and Wollenberg 6-bus | prices of the AC dispatch | veragrid | 6 | 0.00063 $/MWh | 0.01 $/MWh | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | Wood and Wollenberg 6-bus | voltages of the AC dispatch | pandapower | 6 | 3.2e-09 pu | 0.0002 pu | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | Wood and Wollenberg 6-bus | voltages of the AC dispatch | sienna | 6 | 2.6e-10 pu | 0.0002 pu | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | Wood and Wollenberg 6-bus | voltages of the AC dispatch | veragrid | 6 | 1.2e-12 pu | 0.0002 pu | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | two buses 7 pu apart, ratio 0 | cost with 7 rad across the branch | pandapower | 1 | 2.8e-07 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf` | two buses 7 pu apart, ratio 0 | cost with 7 rad across the branch | sienna | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf` | two buses 7 pu apart, ratio 0 | cost with 7 rad across the branch | veragrid | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf` | two buses 7 pu apart, ratio 0.98 | cost with 7 rad across the branch | pandapower | 1 | 2.8e-07 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf` | two buses 7 pu apart, ratio 0.98 | cost with 7 rad across the branch | sienna | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf` | two buses 7 pu apart, ratio 0.98 | cost with 7 rad across the branch | veragrid | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_aims` | PowerModels case6, two islands | least cost, ac_polar | pandapower | 1 | 0.014 $/h | 1 $/h | published | PowerModels.jl v0.21.7, test/opf.jl (github.com/lanl-ansi/PowerModels.jl) |
| `opf_aims` | PowerModels case6, two islands | least cost, lpac | pandapower | 1 | 0.017 $/h | 1 $/h | published | PowerModels.jl v0.21.7, test/opf.jl (github.com/lanl-ansi/PowerModels.jl) |
| `opf_aims` | PowerModels case6, two islands | least cost, soc | pandapower | 1 | 0.047 $/h | 1 $/h | published | PowerModels.jl v0.21.7, test/opf.jl (github.com/lanl-ansi/PowerModels.jl) |
| `opf_aims` | pglib3 | least cost, ac_polar | pandapower | 1 | 0.043 $/h | 0.05 $/h | published | PGLib-OPF v23.07, BASELINE.md (github.com/power-grid-lib/pglib-opf) |
| `opf_aims` | pglib3 | least cost, ac_polar | pandapower | 1 | 3.9e-05 $/h | 1e-06 $/h or 0.001 % | another program | AC equations of the test, solved by scipy's SLSQP from several starts (tests/published/_ac.py) |
| `opf_aims` | pglib3 | least cost, ac_rectangular | pandapower | 1 | 0.043 $/h | 0.05 $/h | published | PGLib-OPF v23.07, BASELINE.md (github.com/power-grid-lib/pglib-opf) |
| `opf_aims` | pglib3 | least cost, dc | pandapower | 1 | 1.6e-05 $/h | 0.01 $/h | worked by hand | energy balance and the rating of the line from bus 3 to bus 2 at its limit |
| `opf_aims` | pglib3 | least cost, qc | pandapower | 1 | 0.39 $/h | 0.6 $/h | published | PGLib-OPF v23.07, BASELINE.md (github.com/power-grid-lib/pglib-opf) |
| `opf_aims` | pglib3 | least cost, soc | pandapower | 1 | 0.3 $/h | 0.6 $/h | published | PGLib-OPF v23.07, BASELINE.md (github.com/power-grid-lib/pglib-opf) |
| `opf_aims` | pglib3 | least loading, ac_polar | pandapower | 1 | 3.8e-06 % | 1e-06 % or 0.001 % | another program | AC equations of the test, solved by scipy's SLSQP from several starts (tests/published/_ac.py) |
| `opf_aims` | pglib3 | least losses, ac_polar | pandapower | 1 | 4e-07 MW | 1e-06 MW or 0.001 % | another program | AC equations of the test, solved by scipy's SLSQP from several starts (tests/published/_ac.py) |
| `opf_aims` | pglib3 | least redispatch, ac_polar | pandapower | 1 | 0.00025 MW^2 | 1e-06 MW^2 or 0.001 % | another program | AC equations of the test, solved by scipy's SLSQP from several starts (tests/published/_ac.py) |
| `opf_aims` | pglib3 | least voltage_error, ac_polar | pandapower | 1 | 1.9e-15 pu^2 | 1e-06 pu^2 or 0.001 % | another program | AC equations of the test, solved by scipy's SLSQP from several starts (tests/published/_ac.py) |
| `opf_aims` | pglib5 | least cost, ac_polar | pandapower | 1 | 0.11 $/h | 0.5 $/h | published | PGLib-OPF v23.07, BASELINE.md (github.com/power-grid-lib/pglib-opf) |
| `opf_aims` | pglib5 | least cost, ac_polar | pandapower | 1 | 8.2e-05 $/h | 1e-06 $/h or 0.001 % | another program | AC equations of the test, solved by scipy's SLSQP from several starts (tests/published/_ac.py) |
| `opf_aims` | pglib5 | least cost, ac_rectangular | pandapower | 1 | 0.11 $/h | 0.5 $/h | published | PGLib-OPF v23.07, BASELINE.md (github.com/power-grid-lib/pglib-opf) |
| `opf_aims` | pglib5 | least cost, dc | pandapower | 1 | 0.1 $/h | 0.5 $/h | published | PGLib-OPF v23.07, BASELINE.md (github.com/power-grid-lib/pglib-opf) |
| `opf_aims` | pglib5 | least cost, qc | pandapower | 1 | 1.5 $/h | 1.8 $/h | published | PGLib-OPF v23.07, BASELINE.md (github.com/power-grid-lib/pglib-opf) |
| `opf_aims` | pglib5 | least cost, soc | pandapower | 1 | 1.5 $/h | 1.8 $/h | published | PGLib-OPF v23.07, BASELINE.md (github.com/power-grid-lib/pglib-opf) |
| `opf_aims` | pglib5 | least loading, ac_polar | pandapower | 1 | 2.5e-06 % | 1e-06 % or 0.001 % | another program | AC equations of the test, solved by scipy's SLSQP from several starts (tests/published/_ac.py) |
| `opf_aims` | pglib5 | least losses, ac_polar | pandapower | 1 | 9.5e-07 MW | 1e-06 MW or 0.001 % | another program | AC equations of the test, solved by scipy's SLSQP from several starts (tests/published/_ac.py) |
| `opf_aims` | pglib5 | least redispatch, ac_polar | pandapower | 1 | 2.5e-05 MW^2 | 1e-06 MW^2 or 0.001 % | another program | AC equations of the test, solved by scipy's SLSQP from several starts (tests/published/_ac.py) |
| `opf_aims` | pglib5 | least voltage_error, ac_polar | pandapower | 1 | 9.5e-09 pu^2 | 1e-06 pu^2 or 0.001 % | another program | AC equations of the test, solved by scipy's SLSQP from several starts (tests/published/_ac.py) |
| `opf_aims` | two buses with an angle limit | least cost at the angle limit, ac_polar | pandapower | 1 | 4.5e-05 $/h | 0.01 $/h | worked by hand | a line without resistance at an angle of 30 degrees, worked out in the test |
| `opf_aims` | two buses with an angle limit | least cost at the angle limit, dc | pandapower | 1 | 0 $/h | 0.01 $/h | worked by hand | a line without resistance at an angle of 30 degrees, worked out in the test |
| `opf_series` | pglib_opf_case5_pjm | DC cost of each step | pandapower | 2 | 0.1 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md (github.com/power-grid-lib/pglib-opf) |
| `opf_series` | pglib_opf_case5_pjm | DC cost of each step | sienna | 2 | 0.1 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md (github.com/power-grid-lib/pglib-opf) |
| `opf_series` | pglib_opf_case5_pjm | DC cost of each step | veragrid | 2 | 0.1 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md (github.com/power-grid-lib/pglib-opf) |
| `opf_series` | three buses | cost of the horizon | pandapower | 1 | 6.9e-07 $ | 0.001 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `opf_series` | three buses | cost of the horizon | sienna | 1 | 0 $ | 0.001 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `opf_series` | three buses | cost of the horizon | veragrid | 1 | 0 $ | 0.001 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `opf_series` | three buses | cost of the horizon with ramps | veragrid | 1 | 3.6e-12 $ | 0.001 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `opf_series` | three buses | output of the units | pandapower | 18 | 5.3e-08 MW | 0.01 MW | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `opf_series` | three buses | output of the units | sienna | 18 | 5e-14 MW | 0.01 MW | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `opf_series` | three buses | output of the units | veragrid | 18 | 2.8e-14 MW | 0.01 MW | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `opf_series` | three buses | output of the units with ramps | veragrid | 18 | 4.6e-14 MW | 0.01 MW | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `opf_series` | two buses 7 pu apart, ratio 0 | cost with 7 rad across the branch | pandapower | 1 | 2.8e-07 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses 7 pu apart, ratio 0 | cost with 7 rad across the branch | sienna | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses 7 pu apart, ratio 0 | cost with 7 rad across the branch | veragrid | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses 7 pu apart, ratio 0.98 | cost with 7 rad across the branch | pandapower | 1 | 2.8e-07 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses 7 pu apart, ratio 0.98 | cost with 7 rad across the branch | sienna | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses 7 pu apart, ratio 0.98 | cost with 7 rad across the branch | veragrid | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses with an angle limit | cost with the angle limit | sienna | 1 | 2.3e-13 $ | 0.01 $ | worked by hand | the flow of a line without resistance at an angle of 30 degrees, worked out in the test |
| `opf_series` | two buses with an angle limit | cost with the angle limit | veragrid | 1 | 2.3e-13 $ | 0.01 $ | worked by hand | the flow of a line without resistance at an angle of 30 degrees, worked out in the test |
| `opf_series` | two buses with an angle limit | cost without the angle limit, as the note says | pandapower | 1 | 2.8e-07 $ | 0.01 $ | worked by hand | the flow of a line without resistance at an angle of 30 degrees, worked out in the test |
| `opf_series` | two buses with an angle limit across a transformer | cost without the angle limit across a transformer | pandapower | 1 | 2.8e-07 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses with an angle limit across a transformer | cost without the angle limit across a transformer | sienna | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses with an angle limit across a transformer | cost without the angle limit across a transformer | veragrid | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses with an angle limit across a transformer | cost without the angle limit, as the note says | pandapower | 1 | 2.8e-07 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses with an angle limit across a transformer | cost without the angle limit, as the note says | sienna | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses with an angle limit across a transformer | cost without the angle limit, as the note says | veragrid | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses with an angle limit across two circuits | cost with the angle limit across two circuits | sienna | 1 | 2.3e-13 $ | 0.01 $ | worked by hand | the flow of a line without resistance at an angle of 30 degrees, worked out in the test |
| `opf_series` | two buses with an angle limit across two circuits | cost with the angle limit across two circuits | veragrid | 1 | 2.3e-13 $ | 0.01 $ | worked by hand | the flow of a line without resistance at an angle of 30 degrees, worked out in the test |
| `opf_series` | two buses with an angle limit across two circuits | cost without the angle limit across two circuits | pandapower | 1 | 3.7e-08 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses with an angle limit across two circuits | cost without the angle limit, as the note says | pandapower | 1 | 3.7e-08 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses with an angle limit across two circuits | cost without the angle limit, as the note says | sienna | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses with an angle limit across two circuits | cost without the angle limit, as the note says | veragrid | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `optimal_transfer_capacity` | Overbye 5-bus | highest exchange | veragrid | 1 | 0 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `optimal_transfer_capacity` | PGLib IEEE RTS 24-bus | highest exchange | veragrid | 1 | 2.2e-12 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `optimal_transfer_capacity` | PGLib IEEE RTS 24-bus | highest exchange that every outage leaves in the ratings | veragrid | 1 | 7.4e-13 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `optimal_transfer_capacity_series` | Overbye 5-bus | highest exchange by step | veragrid | 3 | 1.1e-13 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `optimal_transfer_capacity_series` | PGLib IEEE RTS 24-bus | highest exchange by step | veragrid | 3 | 2.2e-12 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `optimal_transfer_capacity_series` | PGLib IEEE RTS 24-bus | highest exchange that every outage leaves in the ratings by step | veragrid | 3 | 0.015 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `pflow` | 7 buses with a phase shifter | branch p_from_mw | andes | 10 | 1.2e-13 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_from_mw | pandapower | 10 | 2.9e-12 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_from_mw | sienna | 10 | 2.4e-12 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_from_mw | veragrid | 10 | 1.1e-12 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_from_mw, with reactive limits | andes | 10 | 1.3e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_from_mw, with reactive limits | pandapower | 10 | 1.4e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_from_mw, with reactive limits | sienna | 10 | 1.2e-11 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_from_mw, with reactive limits | veragrid | 10 | 1.3e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_to_mw | andes | 10 | 1.1e-13 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_to_mw | pandapower | 10 | 2.9e-12 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_to_mw | sienna | 10 | 2.2e-12 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_to_mw | veragrid | 10 | 1.1e-12 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_to_mw, with reactive limits | andes | 10 | 1.3e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_to_mw, with reactive limits | pandapower | 10 | 1.4e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_to_mw, with reactive limits | sienna | 10 | 1.2e-11 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_to_mw, with reactive limits | veragrid | 10 | 1.3e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_from_mvar | andes | 10 | 1e-12 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_from_mvar | pandapower | 10 | 2.2e-12 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_from_mvar | sienna | 10 | 1.2e-11 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_from_mvar | veragrid | 10 | 5.2e-13 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_from_mvar, with reactive limits | andes | 10 | 4.5e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_from_mvar, with reactive limits | pandapower | 10 | 4.4e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_from_mvar, with reactive limits | sienna | 10 | 3.5e-11 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_from_mvar, with reactive limits | veragrid | 10 | 4.5e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_to_mvar | andes | 10 | 1.1e-12 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_to_mvar | pandapower | 10 | 2.1e-12 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_to_mvar | sienna | 10 | 1.1e-11 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_to_mvar | veragrid | 10 | 4.8e-13 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_to_mvar, with reactive limits | andes | 10 | 4.3e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_to_mvar, with reactive limits | pandapower | 10 | 4.3e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_to_mvar, with reactive limits | sienna | 10 | 3.4e-11 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_to_mvar, with reactive limits | veragrid | 10 | 4.3e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus angles | andes | 7 | 2.8e-14 deg | 0.0001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus angles | pandapower | 7 | 5.5e-13 deg | 0.0001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus angles | sienna | 7 | 1.3e-13 deg | 0.0001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus angles | veragrid | 7 | 2.2e-13 deg | 0.0001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus angles, with reactive limits | andes | 7 | 1.5e-10 deg | 0.0001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus angles, with reactive limits | pandapower | 7 | 1.4e-10 deg | 0.0001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus angles, with reactive limits | sienna | 7 | 1.5e-12 deg | 0.0001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus angles, with reactive limits | veragrid | 7 | 9.5e-11 deg | 0.0001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages | andes | 7 | 2.6e-15 pu | 1e-06 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages | pandapower | 7 | 7.8e-15 pu | 1e-06 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages | sienna | 7 | 2.4e-14 pu | 1e-06 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages | veragrid | 7 | 2.1e-15 pu | 1e-06 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by dishonest_newton | andes | 7 | 6.8e-08 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by fast_decoupled | veragrid | 7 | 6.5e-08 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by fast_decoupled_bx | pandapower | 7 | 3.6e-09 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by fast_decoupled_xb | pandapower | 7 | 2.9e-09 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by gauss_seidel | pandapower | 7 | 1.3e-09 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by gauss_seidel | veragrid | 7 | 2.2e-07 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by gradient_descent | sienna | 7 | 2.8e-10 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by holomorphic_embedding | veragrid | 7 | 2.7e-09 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by iwamoto | pandapower | 7 | 6.8e-11 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by iwamoto | veragrid | 7 | 5.3e-08 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by levenberg_marquardt | sienna | 7 | 5.6e-14 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by levenberg_marquardt | veragrid | 7 | 9.1e-09 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by newton | andes | 7 | 6.8e-08 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by newton | pandapower | 7 | 3.2e-09 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by newton | sienna | 7 | 2.4e-14 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by newton | veragrid | 7 | 5.3e-08 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by newton_krylov | andes | 7 | 6.8e-08 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by powell_dog_leg | veragrid | 7 | 5.3e-08 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by robust_homotopy | sienna | 7 | 5.3e-14 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by trust_region | sienna | 7 | 2.4e-14 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages, with reactive limits | andes | 7 | 3.8e-12 pu | 1e-06 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages, with reactive limits | pandapower | 7 | 3.4e-12 pu | 1e-06 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages, with reactive limits | sienna | 7 | 4.1e-14 pu | 1e-06 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages, with reactive limits | veragrid | 7 | 3.4e-12 pu | 1e-06 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus angles | andes | 5 | 0.00042 deg | 0.0006 deg | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | bus angles | pandapower | 5 | 0.00042 deg | 0.0006 deg | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | bus angles | sienna | 5 | 0.00042 deg | 0.0006 deg | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | bus angles | veragrid | 5 | 0.00042 deg | 0.0006 deg | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | bus voltages | andes | 5 | 0.0003 pu | 0.0005 pu | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | bus voltages | pandapower | 5 | 0.0003 pu | 0.0005 pu | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | bus voltages | sienna | 5 | 0.0003 pu | 0.0005 pu | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | bus voltages | veragrid | 5 | 0.0003 pu | 0.0005 pu | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | bus voltages by dishonest_newton | andes | 5 | 1.1e-08 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by fast_decoupled | veragrid | 5 | 4.5e-08 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by fast_decoupled_bx | pandapower | 5 | 4.3e-10 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by fast_decoupled_xb | pandapower | 5 | 4.1e-10 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by gauss_seidel | pandapower | 5 | 5.8e-11 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by gauss_seidel | veragrid | 5 | 8.4e-09 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by gradient_descent | sienna | 5 | 8.9e-11 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by holomorphic_embedding | veragrid | 5 | 1.1e-08 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by iwamoto | pandapower | 5 | 6.7e-11 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by iwamoto | veragrid | 5 | 1.4e-11 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by levenberg_marquardt | sienna | 5 | 6.4e-14 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by levenberg_marquardt | veragrid | 5 | 6.1e-09 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by newton | andes | 5 | 1.4e-11 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by newton | pandapower | 5 | 6.7e-16 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by newton | sienna | 5 | 2.3e-14 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by newton | veragrid | 5 | 1.4e-11 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by newton_krylov | andes | 5 | 5.9e-11 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by powell_dog_leg | veragrid | 5 | 1.4e-11 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by robust_homotopy | sienna | 5 | 1.7e-11 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by trust_region | sienna | 5 | 2.3e-14 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | slack output, and reactive output at bus 3 | andes | 3 | 0.48 MW or MVAr | 0.5 MW or MVAr | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | slack output, and reactive output at bus 3 | pandapower | 3 | 0.48 MW or MVAr | 0.5 MW or MVAr | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | slack output, and reactive output at bus 3 | sienna | 3 | 0.48 MW or MVAr | 0.5 MW or MVAr | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | slack output, and reactive output at bus 3 | veragrid | 3 | 0.48 MW or MVAr | 0.5 MW or MVAr | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | IEEE 14-bus | bus angles | andes | 14 | 2.6e-10 deg | 0.001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | IEEE 14-bus | bus angles | pandapower | 14 | 3.9e-10 deg | 0.001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | IEEE 14-bus | bus angles | sienna | 14 | 2.7e-13 deg | 0.001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | IEEE 14-bus | bus angles | veragrid | 14 | 5.1e-07 deg | 0.001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | IEEE 14-bus | bus angles of the archive | andes | 14 | 0.017 deg | 0.018 deg | published | IEEE 14-bus test case of the University of Washington archive (ieee14cdf.txt), its final voltages and angles, as MATPOWER's case14.m carries them |
| `pflow` | IEEE 14-bus | bus angles of the archive | pandapower | 14 | 0.017 deg | 0.018 deg | published | IEEE 14-bus test case of the University of Washington archive (ieee14cdf.txt), its final voltages and angles, as MATPOWER's case14.m carries them |
| `pflow` | IEEE 14-bus | bus angles of the archive | sienna | 14 | 0.017 deg | 0.018 deg | published | IEEE 14-bus test case of the University of Washington archive (ieee14cdf.txt), its final voltages and angles, as MATPOWER's case14.m carries them |
| `pflow` | IEEE 14-bus | bus angles of the archive | veragrid | 14 | 0.017 deg | 0.018 deg | published | IEEE 14-bus test case of the University of Washington archive (ieee14cdf.txt), its final voltages and angles, as MATPOWER's case14.m carries them |
| `pflow` | IEEE 14-bus | bus voltages | andes | 14 | 5.6e-12 pu | 1e-05 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | IEEE 14-bus | bus voltages | pandapower | 14 | 6.2e-12 pu | 1e-05 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | IEEE 14-bus | bus voltages | sienna | 14 | 9.3e-15 pu | 1e-05 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | IEEE 14-bus | bus voltages | veragrid | 14 | 5.7e-09 pu | 1e-05 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | IEEE 14-bus | bus voltages of the archive | andes | 14 | 0.0013 pu | 0.0013 pu | published | IEEE 14-bus test case of the University of Washington archive (ieee14cdf.txt), its final voltages and angles, as MATPOWER's case14.m carries them |
| `pflow` | IEEE 14-bus | bus voltages of the archive | pandapower | 14 | 0.0013 pu | 0.0013 pu | published | IEEE 14-bus test case of the University of Washington archive (ieee14cdf.txt), its final voltages and angles, as MATPOWER's case14.m carries them |
| `pflow` | IEEE 14-bus | bus voltages of the archive | sienna | 14 | 0.0013 pu | 0.0013 pu | published | IEEE 14-bus test case of the University of Washington archive (ieee14cdf.txt), its final voltages and angles, as MATPOWER's case14.m carries them |
| `pflow` | IEEE 14-bus | bus voltages of the archive | veragrid | 14 | 0.0013 pu | 0.0013 pu | published | IEEE 14-bus test case of the University of Washington archive (ieee14cdf.txt), its final voltages and angles, as MATPOWER's case14.m carries them |
| `pflow` | Kundur's two areas, built | angles of the generators | andes | 3 | 0.07 deg | 0.1 deg | published | Kundur, Power System Stability and Control, Example 12.6 (operating condition) |
| `pflow` | Kundur's two areas, built | angles of the generators | pandapower | 3 | 0.07 deg | 0.1 deg | published | Kundur, Power System Stability and Control, Example 12.6 (operating condition) |
| `pflow` | Kundur's two areas, built | angles of the generators | sienna | 3 | 0.07 deg | 0.1 deg | published | Kundur, Power System Stability and Control, Example 12.6 (operating condition) |
| `pflow` | Kundur's two areas, built | angles of the generators | veragrid | 3 | 0.07 deg | 0.1 deg | published | Kundur, Power System Stability and Control, Example 12.6 (operating condition) |
| `pflow` | Kundur's two areas, built | output at bus 3 | andes | 1 | 0.092 MW | 0.6 MW | published | Kundur, Power System Stability and Control, Example 12.6 (operating condition) |
| `pflow` | Kundur's two areas, built | output at bus 3 | pandapower | 1 | 0.092 MW | 0.6 MW | published | Kundur, Power System Stability and Control, Example 12.6 (operating condition) |
| `pflow` | Kundur's two areas, built | output at bus 3 | sienna | 1 | 0.092 MW | 0.6 MW | published | Kundur, Power System Stability and Control, Example 12.6 (operating condition) |
| `pflow` | Kundur's two areas, built | output at bus 3 | veragrid | 1 | 0.092 MW | 0.6 MW | published | Kundur, Power System Stability and Control, Example 12.6 (operating condition) |
| `pflow` | Kundur's two areas, built | reactive outputs | andes | 4 | 0.41 Mvar | 1 Mvar | published | Kundur, Power System Stability and Control, Example 12.6 (operating condition) |
| `pflow` | Kundur's two areas, built | reactive outputs | pandapower | 4 | 0.41 Mvar | 1 Mvar | published | Kundur, Power System Stability and Control, Example 12.6 (operating condition) |
| `pflow` | Kundur's two areas, built | reactive outputs | sienna | 4 | 0.41 Mvar | 1 Mvar | published | Kundur, Power System Stability and Control, Example 12.6 (operating condition) |
| `pflow` | Kundur's two areas, built | reactive outputs | veragrid | 4 | 0.41 Mvar | 1 Mvar | published | Kundur, Power System Stability and Control, Example 12.6 (operating condition) |
| `pflow` | RTS-GMLC | bus angles with reactive limits | andes | 73 | 0.0053 deg | 0.01 deg | published | PSS/E 33 load flow report RTSOP_PSSE_Hooman.txt of https://github.com/GridMod/RTS-GMLC |
| `pflow` | RTS-GMLC | bus angles with reactive limits | pandapower | 73 | 0.005 deg | 0.01 deg | published | PSS/E 33 load flow report RTSOP_PSSE_Hooman.txt of https://github.com/GridMod/RTS-GMLC |
| `pflow` | RTS-GMLC | bus angles with reactive limits | sienna | 73 | 0.005 deg | 0.01 deg | published | PSS/E 33 load flow report RTSOP_PSSE_Hooman.txt of https://github.com/GridMod/RTS-GMLC |
| `pflow` | RTS-GMLC | bus angles with reactive limits | veragrid | 73 | 0.005 deg | 0.01 deg | published | PSS/E 33 load flow report RTSOP_PSSE_Hooman.txt of https://github.com/GridMod/RTS-GMLC |
| `pflow` | RTS-GMLC | bus voltages with reactive limits | andes | 73 | 5.8e-05 pu | 0.0001 pu | published | PSS/E 33 load flow report RTSOP_PSSE_Hooman.txt of https://github.com/GridMod/RTS-GMLC |
| `pflow` | RTS-GMLC | bus voltages with reactive limits | pandapower | 73 | 4.9e-05 pu | 0.0001 pu | published | PSS/E 33 load flow report RTSOP_PSSE_Hooman.txt of https://github.com/GridMod/RTS-GMLC |
| `pflow` | RTS-GMLC | bus voltages with reactive limits | sienna | 73 | 4.9e-05 pu | 0.0001 pu | published | PSS/E 33 load flow report RTSOP_PSSE_Hooman.txt of https://github.com/GridMod/RTS-GMLC |
| `pflow` | RTS-GMLC | bus voltages with reactive limits | veragrid | 73 | 4.9e-05 pu | 0.0001 pu | published | PSS/E 33 load flow report RTSOP_PSSE_Hooman.txt of https://github.com/GridMod/RTS-GMLC |
| `pflow` | WSCC 9-bus | bus voltages | andes | 9 | 0.00037 pu | 0.0006 pu | published | Anderson and Fouad, Power System Control and Stability, 2nd ed., chapter 2, the nine-bus power flow solution (page 38), as quoted in table 1 of ETAP's validation case TCS-LF-008 |
| `pflow` | WSCC 9-bus | bus voltages | pandapower | 9 | 0.00037 pu | 0.0006 pu | published | Anderson and Fouad, Power System Control and Stability, 2nd ed., chapter 2, the nine-bus power flow solution (page 38), as quoted in table 1 of ETAP's validation case TCS-LF-008 |
| `pflow` | WSCC 9-bus | bus voltages | sienna | 9 | 0.00037 pu | 0.0006 pu | published | Anderson and Fouad, Power System Control and Stability, 2nd ed., chapter 2, the nine-bus power flow solution (page 38), as quoted in table 1 of ETAP's validation case TCS-LF-008 |
| `pflow` | WSCC 9-bus | bus voltages | veragrid | 9 | 0.00037 pu | 0.0006 pu | published | Anderson and Fouad, Power System Control and Stability, 2nd ed., chapter 2, the nine-bus power flow solution (page 38), as quoted in table 1 of ETAP's validation case TCS-LF-008 |
| `pflow` | WSCC 9-bus | machine bus angles | andes | 2 | 0.035 deg | 0.06 deg | published | Anderson and Fouad, Power System Control and Stability, 2nd ed., chapter 2, the nine-bus power flow solution (page 38), as quoted in table 1 of ETAP's validation case TCS-LF-008 |
| `pflow` | WSCC 9-bus | machine bus angles | pandapower | 2 | 0.035 deg | 0.06 deg | published | Anderson and Fouad, Power System Control and Stability, 2nd ed., chapter 2, the nine-bus power flow solution (page 38), as quoted in table 1 of ETAP's validation case TCS-LF-008 |
| `pflow` | WSCC 9-bus | machine bus angles | sienna | 2 | 0.035 deg | 0.06 deg | published | Anderson and Fouad, Power System Control and Stability, 2nd ed., chapter 2, the nine-bus power flow solution (page 38), as quoted in table 1 of ETAP's validation case TCS-LF-008 |
| `pflow` | WSCC 9-bus | machine bus angles | veragrid | 2 | 0.035 deg | 0.06 deg | published | Anderson and Fouad, Power System Control and Stability, 2nd ed., chapter 2, the nine-bus power flow solution (page 38), as quoted in table 1 of ETAP's validation case TCS-LF-008 |
| `pflow` | WSCC 9-bus | slack output | andes | 1 | 0.041 MW | 0.1 MW | published | Anderson and Fouad, Power System Control and Stability, 2nd ed., chapter 2, the nine-bus power flow solution (page 38), as quoted in table 1 of ETAP's validation case TCS-LF-008 |
| `pflow` | WSCC 9-bus | slack output | pandapower | 1 | 0.041 MW | 0.1 MW | published | Anderson and Fouad, Power System Control and Stability, 2nd ed., chapter 2, the nine-bus power flow solution (page 38), as quoted in table 1 of ETAP's validation case TCS-LF-008 |
| `pflow` | WSCC 9-bus | slack output | sienna | 1 | 0.041 MW | 0.1 MW | published | Anderson and Fouad, Power System Control and Stability, 2nd ed., chapter 2, the nine-bus power flow solution (page 38), as quoted in table 1 of ETAP's validation case TCS-LF-008 |
| `pflow` | WSCC 9-bus | slack output | veragrid | 1 | 0.041 MW | 0.1 MW | published | Anderson and Fouad, Power System Control and Stability, 2nd ed., chapter 2, the nine-bus power flow solution (page 38), as quoted in table 1 of ETAP's validation case TCS-LF-008 |
| `pflow` | WSCC 9-bus, built | bus angles | andes | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built | bus angles | pandapower | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built | bus angles | sienna | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built | bus angles | veragrid | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built | bus voltages | andes | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built | bus voltages | pandapower | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built | bus voltages | sienna | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built | bus voltages | veragrid | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built | output at bus 1 | andes | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built | output at bus 1 | pandapower | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built | output at bus 1 | sienna | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built | output at bus 1 | veragrid | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as json | bus angles | andes | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as json | bus angles | pandapower | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as json | bus angles | sienna | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as json | bus angles | veragrid | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as json | bus voltages | andes | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as json | bus voltages | pandapower | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as json | bus voltages | sienna | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as json | bus voltages | veragrid | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as json | output at bus 1 | andes | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as json | output at bus 1 | pandapower | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as json | output at bus 1 | sienna | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as json | output at bus 1 | veragrid | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as m | bus angles | andes | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as m | bus angles | pandapower | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as m | bus angles | sienna | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as m | bus angles | veragrid | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as m | bus voltages | andes | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as m | bus voltages | pandapower | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as m | bus voltages | sienna | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as m | bus voltages | veragrid | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as m | output at bus 1 | andes | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as m | output at bus 1 | pandapower | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as m | output at bus 1 | sienna | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as m | output at bus 1 | veragrid | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as raw and dyr | bus angles | andes | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as raw and dyr | bus angles | pandapower | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as raw and dyr | bus angles | sienna | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as raw and dyr | bus angles | veragrid | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as raw and dyr | bus voltages | andes | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as raw and dyr | bus voltages | pandapower | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as raw and dyr | bus voltages | sienna | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as raw and dyr | bus voltages | veragrid | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as raw and dyr | output at bus 1 | andes | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as raw and dyr | output at bus 1 | pandapower | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as raw and dyr | output at bus 1 | sienna | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as raw and dyr | output at bus 1 | veragrid | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as xlsx | bus angles | andes | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as xlsx | bus angles | pandapower | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as xlsx | bus angles | sienna | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as xlsx | bus angles | veragrid | 9 | 0.035 deg | 0.051 deg | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as xlsx | bus voltages | andes | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as xlsx | bus voltages | pandapower | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as xlsx | bus voltages | sienna | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as xlsx | bus voltages | veragrid | 9 | 0.00037 pu | 0.00051 pu | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as xlsx | output at bus 1 | andes | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as xlsx | output at bus 1 | pandapower | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as xlsx | output at bus 1 | sienna | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow` | WSCC 9-bus, built and opened as xlsx | output at bus 1 | veragrid | 2 | 0.046 MW, Mvar | 0.051 MW, Mvar | published | Anderson and Fouad, Power System Control and Stability, figure 2.19 (load flow) |
| `pflow_3ph` | mesh6 | phase flows at the from end, YNd | veragrid | 48 | 2.7e-11 MW | 0.002 MW | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | mesh6 | phase flows at the from end, YNyn | pandapower | 48 | 2e-07 MW | 0.002 MW | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | mesh6 | phase flows at the from end, YNyn | veragrid | 48 | 7.2e-13 MW | 0.002 MW | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | mesh6 | phase voltages, YNd | veragrid | 18 | 2e-12 pu | 1e-06 pu | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | mesh6 | phase voltages, YNyn | pandapower | 18 | 5.8e-10 pu | 1e-06 pu | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | mesh6 | phase voltages, YNyn | veragrid | 18 | 3.3e-15 pu | 1e-06 pu | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | mesh6 | voltage unbalance, YNd | veragrid | 6 | 3e-12 % | 1e-06 % | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | mesh6 | voltage unbalance, YNyn | pandapower | 6 | 5.7e-09 % | 1e-06 % | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | mesh6 | voltage unbalance, YNyn | veragrid | 6 | 8.1e-14 % | 1e-06 % | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | phase flows at the from end, Dyn | veragrid | 54 | 7.7e-12 MW | 0.002 MW | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | phase flows at the from end, YNd | veragrid | 54 | 1.6e-12 MW | 0.002 MW | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | phase flows at the from end, YNyn | pandapower | 54 | 1.6e-08 MW | 0.002 MW | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | phase flows at the from end, YNyn | pandapower | 54 | 1.6e-08 MW | 0.002 MW | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | phase flows at the from end, YNyn | veragrid | 54 | 2.1e-12 MW | 0.002 MW | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | phase flows at the from end, YNyn | veragrid | 54 | 4e-13 MW | 0.002 MW | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | phase flows at the from end, Yy | veragrid | 54 | 7.7e-12 MW | 0.002 MW | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | phase voltages, Dyn | veragrid | 27 | 2.5e-13 pu | 1e-06 pu | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | phase voltages, YNd | veragrid | 27 | 1.2e-14 pu | 1e-06 pu | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | phase voltages, YNyn | pandapower | 27 | 1.8e-10 pu | 1e-06 pu | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | phase voltages, YNyn | pandapower | 27 | 1.1e-10 pu | 1e-06 pu | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | phase voltages, YNyn | veragrid | 27 | 1.5e-14 pu | 1e-06 pu | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | phase voltages, YNyn | veragrid | 27 | 1.4e-15 pu | 1e-06 pu | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | phase voltages, Yy | veragrid | 27 | 2.4e-13 pu | 1e-06 pu | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | voltage unbalance, Dyn | veragrid | 9 | 6.2e-12 % | 1e-06 % | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | voltage unbalance, YNd | veragrid | 9 | 1.9e-13 % | 1e-06 % | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | voltage unbalance, YNyn | pandapower | 9 | 4.5e-09 % | 1e-06 % | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | voltage unbalance, YNyn | pandapower | 9 | 4.6e-09 % | 1e-06 % | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | voltage unbalance, YNyn | veragrid | 9 | 4.2e-13 % | 1e-06 % | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | voltage unbalance, YNyn | veragrid | 9 | 1.7e-14 % | 1e-06 % | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph` | wscc9_classical | voltage unbalance, Yy | veragrid | 9 | 6.2e-12 % | 1e-06 % | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph_series` | mesh6 | energy lost | pandapower | 1 | 1.6e-09 MWh | 0.002 MWh | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph_series` | mesh6 | energy lost | veragrid | 1 | 3.7e-11 MWh | 0.002 MWh | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph_series` | mesh6 | loss_mw at each step | pandapower | 3 | 2.8e-09 MW | 0.002 MW | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph_series` | mesh6 | loss_mw at each step | veragrid | 3 | 7.5e-11 MW | 0.002 MW | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph_series` | mesh6 | max_unbalance_pct at each step | pandapower | 3 | 3.2e-09 % | 0.0001 % | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph_series` | mesh6 | max_unbalance_pct at each step | veragrid | 3 | 2.3e-09 % | 0.0001 % | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph_series` | mesh6 | v_min_pu at each step | pandapower | 3 | 5.8e-10 pu | 1e-06 pu | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_3ph_series` | mesh6 | v_min_pu at each step | veragrid | 3 | 2.5e-11 pu | 1e-06 pu | another program | sequence voltages solved by scipy's fsolve, tests/published/_network.py |
| `pflow_series` | 7 buses with a phase shifter | energy lost | pandapower | 1 | 2.6e-09 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | energy lost | pandapower | 1 | 3.1e-09 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | energy lost | sienna | 1 | 4.1e-12 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | energy lost | sienna | 1 | 4.1e-12 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | energy lost | veragrid | 1 | 1.3e-12 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | energy lost | veragrid | 1 | 1.2e-12 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | flow curves | pandapower | 36 | 2e-07 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | flow curves | pandapower | 36 | 2.3e-07 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | flow curves | sienna | 36 | 7e-11 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | flow curves | sienna | 36 | 6.8e-11 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | flow curves | veragrid | 36 | 2.3e-11 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | flow curves | veragrid | 36 | 2e-11 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | highest loading of each step | pandapower | 4 | 4.7e-07 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | highest loading of each step | pandapower | 4 | 5.3e-07 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | highest loading of each step | sienna | 4 | 1.3e-10 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | highest loading of each step | sienna | 4 | 1.2e-10 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | highest loading of each step | veragrid | 4 | 4.1e-11 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | highest loading of each step | veragrid | 4 | 3.6e-11 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | load of each step | pandapower | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | load of each step | pandapower | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | load of each step | sienna | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | load of each step | sienna | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | load of each step | veragrid | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | load of each step | veragrid | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | losses of each step | pandapower | 4 | 5.2e-09 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | losses of each step | pandapower | 4 | 6.2e-09 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | losses of each step | sienna | 4 | 7.9e-12 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | losses of each step | sienna | 4 | 7.8e-12 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | losses of each step | veragrid | 4 | 2.4e-12 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | losses of each step | veragrid | 4 | 2.2e-12 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | lowest voltage of each step | pandapower | 4 | 8.8e-10 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | lowest voltage of each step | pandapower | 4 | 1e-09 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | lowest voltage of each step | sienna | 4 | 2.5e-13 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | lowest voltage of each step | sienna | 4 | 2.4e-13 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | lowest voltage of each step | veragrid | 4 | 6.8e-14 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | lowest voltage of each step | veragrid | 4 | 6.1e-14 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | voltage curves | pandapower | 28 | 8.8e-10 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | voltage curves | pandapower | 28 | 1e-09 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | voltage curves | sienna | 28 | 2.5e-13 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | voltage curves | sienna | 28 | 2.4e-13 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | voltage curves | veragrid | 28 | 6.8e-14 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | voltage curves | veragrid | 28 | 6.1e-14 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | energy lost | pandapower | 1 | 1.9e-08 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | energy lost | pandapower | 1 | 3.7e-08 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | energy lost | sienna | 1 | 3.5e-13 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | energy lost | sienna | 1 | 4e-13 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | energy lost | veragrid | 1 | 2.9e-10 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | energy lost | veragrid | 1 | 9.8e-11 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | flow curves | pandapower | 44 | 1e-07 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | flow curves | pandapower | 44 | 2e-07 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | flow curves | sienna | 44 | 1e-12 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | flow curves | sienna | 44 | 1.3e-12 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | flow curves | veragrid | 44 | 2.4e-09 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | flow curves | veragrid | 44 | 2.3e-09 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | highest loading of each step | pandapower | 4 | 1.3e-07 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | highest loading of each step | pandapower | 4 | 4.4e-07 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | highest loading of each step | sienna | 4 | 7.2e-13 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | highest loading of each step | sienna | 4 | 1.6e-12 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | highest loading of each step | veragrid | 4 | 3.6e-09 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | highest loading of each step | veragrid | 4 | 7.3e-10 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | load of each step | pandapower | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | load of each step | pandapower | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | load of each step | sienna | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | load of each step | sienna | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | load of each step | veragrid | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | load of each step | veragrid | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | losses of each step | pandapower | 4 | 3.5e-08 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | losses of each step | pandapower | 4 | 7e-08 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | losses of each step | sienna | 4 | 3.2e-13 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | losses of each step | sienna | 4 | 3.3e-13 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | losses of each step | veragrid | 4 | 3.1e-10 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | losses of each step | veragrid | 4 | 1e-10 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | lowest voltage of each step | pandapower | 4 | 1.7e-10 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | lowest voltage of each step | pandapower | 4 | 3.1e-10 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | lowest voltage of each step | sienna | 4 | 4.4e-16 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | lowest voltage of each step | sienna | 4 | 4.4e-16 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | lowest voltage of each step | veragrid | 4 | 2e-12 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | lowest voltage of each step | veragrid | 4 | 8.7e-13 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | voltage curves | pandapower | 24 | 1.7e-10 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | voltage curves | pandapower | 24 | 3.1e-10 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | voltage curves | sienna | 24 | 4.4e-16 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | voltage curves | sienna | 24 | 5.6e-16 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | voltage curves | veragrid | 24 | 4.5e-12 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | voltage curves | veragrid | 24 | 5.2e-12 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `protection` | Five buses (NPTEL) | current at each branch end | pandapower | 8 | 8.9e-15 kA | 0.0001 % | worked by hand | Zbus of the network by superposition, with the factors of IEC 60909-0 |
| `protection` | Five buses (NPTEL) | current at each branch end | veragrid | 8 | 2e-07 kA | 0.0001 % | worked by hand | Zbus of the network by superposition |
| `protection` | Five buses (NPTEL) | extremely inverse at 10 times the pick-up | pandapower | 8 | 2.3e-15 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 80.0, 2.0 |
| `protection` | Five buses (NPTEL) | extremely inverse at 10 times the pick-up | veragrid | 8 | 3.9e-08 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 80.0, 2.0 |
| `protection` | Five buses (NPTEL) | extremely inverse at 2 times the pick-up | pandapower | 8 | 1.1e-13 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 80.0, 2.0 |
| `protection` | Five buses (NPTEL) | extremely inverse at 2 times the pick-up | veragrid | 8 | 1.7e-06 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 80.0, 2.0 |
| `protection` | Five buses (NPTEL) | extremely inverse at 5 times the pick-up | pandapower | 8 | 1e-14 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 80.0, 2.0 |
| `protection` | Five buses (NPTEL) | extremely inverse at 5 times the pick-up | veragrid | 8 | 1.7e-07 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 80.0, 2.0 |
| `protection` | Five buses (NPTEL) | extremely inverse, printed time | pandapower | 8 | 0.0033 s | 0.0051 s | published | Schneider Electric ADVC3 Operations Manual, appendix D, IEC 255 inverse time tables, M = 2.0 |
| `protection` | Five buses (NPTEL) | extremely inverse, printed time | veragrid | 8 | 0.0033 s | 0.0051 s | published | Schneider Electric ADVC3 Operations Manual, appendix D, IEC 255 inverse time tables, M = 2.0 |
| `protection` | Five buses (NPTEL) | standard inverse at 10 times the pick-up | pandapower | 8 | 0 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 0.14, 0.02 |
| `protection` | Five buses (NPTEL) | standard inverse at 10 times the pick-up | veragrid | 8 | 3.1e-08 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 0.14, 0.02 |
| `protection` | Five buses (NPTEL) | standard inverse at 2 times the pick-up | pandapower | 8 | 0 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 0.14, 0.02 |
| `protection` | Five buses (NPTEL) | standard inverse at 2 times the pick-up | veragrid | 8 | 3.5e-07 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 0.14, 0.02 |
| `protection` | Five buses (NPTEL) | standard inverse at 5 times the pick-up | pandapower | 8 | 0 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 0.14, 0.02 |
| `protection` | Five buses (NPTEL) | standard inverse at 5 times the pick-up | veragrid | 8 | 6.4e-08 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 0.14, 0.02 |
| `protection` | Five buses (NPTEL) | standard inverse, printed time | pandapower | 8 | 0.00028 s | 0.0051 s | published | Schneider Electric ADVC3 Operations Manual, appendix D, IEC 255 inverse time tables, M = 5.0 |
| `protection` | Five buses (NPTEL) | standard inverse, printed time | veragrid | 8 | 0.00028 s | 0.0051 s | published | Schneider Electric ADVC3 Operations Manual, appendix D, IEC 255 inverse time tables, M = 5.0 |
| `protection` | Five buses (NPTEL) | very inverse at 10 times the pick-up | pandapower | 8 | 2.4e-15 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 13.5, 1.0 |
| `protection` | Five buses (NPTEL) | very inverse at 10 times the pick-up | veragrid | 8 | 4e-08 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 13.5, 1.0 |
| `protection` | Five buses (NPTEL) | very inverse at 2 times the pick-up | pandapower | 8 | 4.3e-14 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 13.5, 1.0 |
| `protection` | Five buses (NPTEL) | very inverse at 2 times the pick-up | veragrid | 8 | 6.4e-07 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 13.5, 1.0 |
| `protection` | Five buses (NPTEL) | very inverse at 5 times the pick-up | pandapower | 8 | 5.8e-15 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 13.5, 1.0 |
| `protection` | Five buses (NPTEL) | very inverse at 5 times the pick-up | veragrid | 8 | 1e-07 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 13.5, 1.0 |
| `protection` | Five buses (NPTEL) | very inverse, printed time | pandapower | 8 | 2.4e-15 s | 0.0051 s | published | Schneider Electric ADVC3 Operations Manual, appendix D, IEC 255 inverse time tables, M = 10.0 |
| `protection` | Five buses (NPTEL) | very inverse, printed time | veragrid | 8 | 4e-08 s | 0.0051 s | published | Schneider Electric ADVC3 Operations Manual, appendix D, IEC 255 inverse time tables, M = 10.0 |
| `protection` | Six buses with taps, a shifter and parallel circuits | current at each branch end | pandapower | 16 | 1.4e-14 kA | 0.001 % | another program | superposition on Zbus, tests/published/_network.py |
| `protection` | Six buses with taps, a shifter and parallel circuits | current at each branch end | veragrid | 16 | 8.6e-07 kA | 0.001 % | another program | superposition on Zbus, tests/published/_network.py |
| `protection` | Six buses with taps, a shifter and parallel circuits | very inverse at 4 times the pick-up, multiplier 0.3 | pandapower | 8 | 1e-14 s | 0.01 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 13.5, 1 |
| `protection` | Six buses with taps, a shifter and parallel circuits | very inverse at 4 times the pick-up, multiplier 0.3 | veragrid | 8 | 1.7e-07 s | 0.01 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 13.5, 1 |
| `protection_sequence` | Five buses (NPTEL) | IEC extremely inverse at twice the pick-up | veragrid | 1 | 1.9e-06 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 80.0, 2.0 |
| `protection_sequence` | Five buses (NPTEL) | IEC extremely inverse, printed time | veragrid | 1 | 0.0033 s | 0.0051 s | published | Schneider Electric ADVC3 Operations Manual, appendix D, IEC 255 inverse time tables, M = 2 |
| `protection_sequence` | Five buses (NPTEL) | IEC long-time inverse at twice the pick-up | veragrid | 1 | 6.3e-06 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 120.0, 1.0 |
| `protection_sequence` | Five buses (NPTEL) | IEC short-time inverse at twice the pick-up | veragrid | 1 | 6.9e-08 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 0.05, 0.04 |
| `protection_sequence` | Five buses (NPTEL) | IEC standard inverse at twice the pick-up | veragrid | 1 | 3.8e-07 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 0.14, 0.02 |
| `protection_sequence` | Five buses (NPTEL) | IEC standard inverse, printed time | veragrid | 1 | 0.00097 s | 0.0051 s | published | Schneider Electric ADVC3 Operations Manual, appendix D, IEC 255 inverse time tables, M = 2 |
| `protection_sequence` | Five buses (NPTEL) | IEC very inverse at twice the pick-up | veragrid | 1 | 7.1e-07 s | 0.001 % | worked by hand | IEC 60255-151, annex A: t = TMS k / (M^alpha - 1); k, alpha = 13.5, 1.0 |
| `protection_sequence` | Five buses (NPTEL) | IEC very inverse, printed time | veragrid | 1 | 7.1e-07 s | 0.0051 s | published | Schneider Electric ADVC3 Operations Manual, appendix D, IEC 255 inverse time tables, M = 2 |
| `protection_sequence` | Five buses (NPTEL) | IEEE extremely inverse at twice the pick-up | veragrid | 1 | 6.6e-07 s | 0.001 % | worked by hand | IEEE C37.112: t = TD (A / (M^p - 1) + B); A, B, p = 28.2, 0.1217, 2.0 |
| `protection_sequence` | Five buses (NPTEL) | IEEE extremely inverse, printed time | veragrid | 1 | 0.0003 s | 0.0006 s | published | GE B30 instruction manual, IEEE curve trip times, TDM = 1, M = 2; constants of IEEE C37.112 |
| `protection_sequence` | Five buses (NPTEL) | IEEE moderately inverse at twice the pick-up | veragrid | 1 | 1.4e-07 s | 0.001 % | worked by hand | IEEE C37.112: t = TD (A / (M^p - 1) + B); A, B, p = 0.0515, 0.114, 0.02 |
| `protection_sequence` | Five buses (NPTEL) | IEEE moderately inverse, printed time | veragrid | 1 | 0.00025 s | 0.0006 s | published | GE B30 instruction manual, IEEE curve trip times, TDM = 1, M = 2; constants of IEEE C37.112 |
| `protection_sequence` | Five buses (NPTEL) | IEEE very inverse at twice the pick-up | veragrid | 1 | 4.6e-07 s | 0.001 % | worked by hand | IEEE C37.112: t = TD (A / (M^p - 1) + B); A, B, p = 19.61, 0.491, 2.0 |
| `protection_sequence` | Five buses (NPTEL) | IEEE very inverse, printed time | veragrid | 1 | 0.00033 s | 0.0006 s | published | GE B30 instruction manual, IEEE curve trip times, TDM = 1, M = 2; constants of IEEE C37.112 |
| `protection_sequence` | Five buses (NPTEL) | breaker closes | veragrid | 1 | 0 s | 1e-09 s | worked by hand | sum of the delay, the breaker time and the dead time given |
| `protection_sequence` | Five buses (NPTEL) | breaker opens | veragrid | 2 | 0 s | 1e-09 s | worked by hand | sum of the delay, the breaker time and the dead time given |
| `protection_sequence` | Five buses (NPTEL) | fault current after each breaker | veragrid | 2 | 3e-08 kA | 1e-09 kA or 0.0001 % | worked by hand | Zbus of the network without the open lines |
| `protection_sequence` | Five buses (NPTEL) | relay trips | veragrid | 2 | 0 s | 1e-09 s | worked by hand | sum of the delay, the breaker time and the dead time given |
| `protection_sequence` | Five buses (NPTEL) | time the fault is cleared | veragrid | 1 | 6.7e-09 s | 0.001 % | worked by hand | the second trip and its breaker time |
| `protection_sequence` | Five buses (NPTEL) | trip times of the two relays | veragrid | 2 | 1.5e-08 s | 0.001 % | worked by hand | travel of an inverse-time disc by sum of dt / t(I), IEC 60255-151 standard inverse |
| `reliability` | three units and two circuits | ens_mwh of a year, generation_adequacy | veragrid | 1 | 0.59 MWh | 2.8 MWh | worked by hand | expectation and standard error of the two-state chain of each element in whole hours, worked out in the test over all the states |
| `reliability` | three units and two circuits | ens_mwh of a year, grid | veragrid | 1 | 0.098 MWh | 3.3 MWh | worked by hand | expectation and standard error of the two-state chain of each element in whole hours, worked out in the test over all the states |
| `reliability` | three units and two circuits | lole_h of a year, generation_adequacy | veragrid | 1 | 0.36 h | 2.3 h | worked by hand | expectation and standard error of the two-state chain of each element in whole hours, worked out in the test over all the states |
| `reliability` | three units and two circuits | lole_h of a year, grid | veragrid | 1 | 0.014 h | 0.48 h | worked by hand | expectation and standard error of the two-state chain of each element in whole hours, worked out in the test over all the states |
| `reliability` | three units and two circuits | lolf of a year, generation_adequacy | veragrid | 1 | 0.011 1/a | 0.084 1/a | worked by hand | expectation and standard error of the two-state chain of each element in whole hours, worked out in the test over all the states |
| `reliability` | three units and two circuits | lolf of a year, grid | veragrid | 1 | 0.0093 1/a | 0.034 1/a | worked by hand | expectation and standard error of the two-state chain of each element in whole hours, worked out in the test over all the states |
| `ring_down` | WSCC 9, classical | frequencies of the swing modes | veragrid | 2 | 0.002 rad/s | 0.1 % | published | NPTEL 108107028 Computer Aided Power System Analysis (IIT Roorkee), module 6, lecture 8, table 6.27, https://archive.nptel.ac.in/content/storage2/courses/108107028/module6/lecture8/lecture8.pdf |
| `ring_down` | WSCC 9, classical | real parts of the swing modes | veragrid | 2 | 3.9e-05 1/s | 0.002 1/s | published | NPTEL 108107028 Computer Aided Power System Analysis (IIT Roorkee), module 6, lecture 8, table 6.27, https://archive.nptel.ac.in/content/storage2/courses/108107028/module6/lecture8/lecture8.pdf |
| `sddp` | three buses | cost, dc | veragrid | 1 | 3.6e-12 $ | 0.01 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sddp` | three buses | cost, no_limits | veragrid | 1 | 3.6e-12 $ | 0.01 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sddp` | three buses | lower_bound, dc | veragrid | 1 | 3.6e-12 $ | 0.01 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sddp` | three buses | lower_bound, no_limits | veragrid | 1 | 3.6e-12 $ | 0.01 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `se` | 7 buses with a phase shifter | chi-square limit | andes | 1 | 0 1 | 0.0001 % | worked by hand | the 95 % quantile of the chi-square distribution, scipy.stats |
| `se` | 7 buses with a phase shifter | chi-square limit | pandapower | 1 | 0 1 | 0.0001 % | worked by hand | the 95 % quantile of the chi-square distribution, scipy.stats |
| `se` | 7 buses with a phase shifter | chi-square limit | pandapower | 1 | 0 1 | 0.0001 % | worked by hand | the 95 % quantile of the chi-square distribution, scipy.stats |
| `se` | 7 buses with a phase shifter | chi-square limit | veragrid | 1 | 0 1 | 0.0001 % | worked by hand | the 95 % quantile of the chi-square distribution, scipy.stats |
| `se` | 7 buses with a phase shifter | chi-square limit | veragrid | 1 | 0 1 | 0.0001 % | worked by hand | the 95 % quantile of the chi-square distribution, scipy.stats |
| `se` | 7 buses with a phase shifter | estimated angles | andes | 7 | 5e-07 deg | 0.0001 deg | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | estimated angles | pandapower | 7 | 1.8e-08 deg | 0.0001 deg | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | estimated angles | pandapower | 7 | 6.2e-09 deg | 0.0001 deg | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | estimated angles | veragrid | 7 | 1.8e-08 deg | 0.0001 deg | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | estimated angles | veragrid | 7 | 6.3e-09 deg | 0.0001 deg | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | estimated voltages | andes | 7 | 1.6e-08 pu | 1e-06 pu | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | estimated voltages | pandapower | 7 | 4.3e-10 pu | 1e-06 pu | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | estimated voltages | pandapower | 7 | 4.4e-10 pu | 1e-06 pu | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | estimated voltages | veragrid | 7 | 4.3e-10 pu | 1e-06 pu | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | estimated voltages | veragrid | 7 | 4.4e-10 pu | 1e-06 pu | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | voltages with the bad measurement taken out | andes | 7 | 1.5e-08 pu | 1e-06 pu | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | voltages with the bad measurement taken out | pandapower | 7 | 5e-10 pu | 1e-06 pu | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | voltages with the bad measurement taken out | veragrid | 7 | 5e-10 pu | 1e-06 pu | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | weighted sum of squares | andes | 1 | 3.2e-05 1 | 0.001 % | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | weighted sum of squares | pandapower | 1 | 7.8e-13 1 | 0.001 % | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | weighted sum of squares | pandapower | 1 | 5.8e-13 1 | 0.001 % | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | weighted sum of squares | veragrid | 1 | 1.5e-12 1 | 0.001 % | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | weighted sum of squares | veragrid | 1 | 2.9e-13 1 | 0.001 % | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | weighted sum of squares without it | andes | 1 | 2e-05 1 | 0.001 % | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | weighted sum of squares without it | pandapower | 1 | 3e-12 1 | 0.001 % | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | weighted sum of squares without it | veragrid | 1 | 4.8e-12 1 | 0.001 % | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | Abur and Exposito 3-bus | estimated angles | andes | 3 | 4.7e-05 deg | 5.1e-05 deg | published | A. Abur and A. Gomez Exposito, Power System State Estimation (Marcel Dekker, 2004), the 3-bus example, as pandapower's tutorial state_estimation.ipynb (v2.7.0) quotes its result |
| `se` | Abur and Exposito 3-bus | estimated angles | pandapower | 3 | 4.7e-05 deg | 5.1e-05 deg | published | A. Abur and A. Gomez Exposito, Power System State Estimation (Marcel Dekker, 2004), the 3-bus example, as pandapower's tutorial state_estimation.ipynb (v2.7.0) quotes its result |
| `se` | Abur and Exposito 3-bus | estimated angles | veragrid | 3 | 4.7e-05 deg | 5.1e-05 deg | published | A. Abur and A. Gomez Exposito, Power System State Estimation (Marcel Dekker, 2004), the 3-bus example, as pandapower's tutorial state_estimation.ipynb (v2.7.0) quotes its result |
| `se` | Abur and Exposito 3-bus | estimated voltages | andes | 3 | 4.4e-05 pu | 5.1e-05 pu | published | A. Abur and A. Gomez Exposito, Power System State Estimation (Marcel Dekker, 2004), the 3-bus example, as pandapower's tutorial state_estimation.ipynb (v2.7.0) quotes its result |
| `se` | Abur and Exposito 3-bus | estimated voltages | pandapower | 3 | 4.4e-05 pu | 5.1e-05 pu | published | A. Abur and A. Gomez Exposito, Power System State Estimation (Marcel Dekker, 2004), the 3-bus example, as pandapower's tutorial state_estimation.ipynb (v2.7.0) quotes its result |
| `se` | Abur and Exposito 3-bus | estimated voltages | veragrid | 3 | 4.4e-05 pu | 5.1e-05 pu | published | A. Abur and A. Gomez Exposito, Power System State Estimation (Marcel Dekker, 2004), the 3-bus example, as pandapower's tutorial state_estimation.ipynb (v2.7.0) quotes its result |
| `short_circuit` | Five buses (NPTEL) | three-phase fault at bus 5 | veragrid | 1 | 1.4e-05 pu | 5e-05 pu | published | NPTEL 108107028 Computer Aided Power System Analysis (IIT Roorkee), module 4, lecture 10, Z(1) at bus 5 = j0.175, https://archive.nptel.ac.in/content/storage2/courses/108107028/module4/ |
| `short_circuit` | Six buses with taps, a shifter and parallel circuits | current of the fault, impedance (0.01+0.02j) | veragrid | 6 | 7.9e-07 pu | 0.001 % | another program | the fault on the power flow by superposition, Zbus and power flow of tests/published/_network.py |
| `short_circuit` | Six buses with taps, a shifter and parallel circuits | current of the fault, impedance 0.0 | veragrid | 6 | 4.3e-07 pu | 0.001 % | another program | the fault on the power flow by superposition, Zbus and power flow of tests/published/_network.py |
| `short_circuit` | Six buses with taps, a shifter and parallel circuits | initial current, cos(phi) = 0.85, fault impedance (0.01+0.02j) | pandapower | 6 | 8.9e-15 pu | 0.0001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `short_circuit` | Six buses with taps, a shifter and parallel circuits | initial current, cos(phi) = 0.85, fault impedance 0.0 | pandapower | 6 | 1.2e-14 pu | 0.0001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `short_circuit` | Six buses with taps, a shifter and parallel circuits | initial current, cos(phi) = 1.0, fault impedance (0.01+0.02j) | pandapower | 6 | 1.6e-14 pu | 0.0001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `short_circuit` | Six buses with taps, a shifter and parallel circuits | initial current, cos(phi) = 1.0, fault impedance 0.0 | pandapower | 6 | 2e-14 pu | 0.0001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `short_circuit` | WSCC 9, classical | current of the fault, impedance (0.01+0.02j) | veragrid | 9 | 7.9e-07 pu | 0.001 % | another program | the fault on the power flow by superposition, Zbus and power flow of tests/published/_network.py |
| `short_circuit` | WSCC 9, classical | current of the fault, impedance 0.0 | veragrid | 9 | 2.6e-06 pu | 0.001 % | another program | the fault on the power flow by superposition, Zbus and power flow of tests/published/_network.py |
| `short_circuit` | WSCC 9, classical | initial current, cos(phi) = 0.85, fault impedance (0.01+0.02j) | pandapower | 9 | 8.9e-15 pu | 0.0001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `short_circuit` | WSCC 9, classical | initial current, cos(phi) = 0.85, fault impedance 0.0 | pandapower | 9 | 8.9e-15 pu | 0.0001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `short_circuit` | WSCC 9, classical | initial current, cos(phi) = 1.0, fault impedance (0.01+0.02j) | pandapower | 9 | 5.3e-15 pu | 0.0001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `short_circuit` | WSCC 9, classical | initial current, cos(phi) = 1.0, fault impedance 0.0 | pandapower | 9 | 8.9e-15 pu | 0.0001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `sigma` | 2 buses | distance, classical | veragrid | 1 | 8.3e-17 1 | 1e-05 1 | worked by hand | the definition of sigma on the solved voltages, tests/published/_net.py |
| `sigma` | 2 buses | distance, dpr | veragrid | 1 | 8.3e-17 1 | 1e-05 1 | worked by hand | the definition of sigma on the solved voltages, tests/published/_net.py |
| `sigma` | 2 buses | sigma_im, classical | veragrid | 1 | 2.8e-17 1 | 1e-05 1 | worked by hand | the definition of sigma on the solved voltages, tests/published/_net.py |
| `sigma` | 2 buses | sigma_im, dpr | veragrid | 1 | 2.8e-17 1 | 1e-05 1 | worked by hand | the definition of sigma on the solved voltages, tests/published/_net.py |
| `sigma` | 2 buses | sigma_re, classical | veragrid | 1 | 9.7e-17 1 | 1e-05 1 | worked by hand | the definition of sigma on the solved voltages, tests/published/_net.py |
| `sigma` | 2 buses | sigma_re, dpr | veragrid | 1 | 9.7e-17 1 | 1e-05 1 | worked by hand | the definition of sigma on the solved voltages, tests/published/_net.py |
| `sigma` | 7 buses with a phase shifter | distance, classical | veragrid | 6 | 1.8e-15 1 | 1e-05 1 | another program | the definition of sigma on the solved voltages, tests/published/_net.py |
| `sigma` | 7 buses with a phase shifter | distance, dpr | veragrid | 6 | 1.8e-15 1 | 1e-05 1 | another program | the definition of sigma on the solved voltages, tests/published/_net.py |
| `sigma` | 7 buses with a phase shifter | sigma_im, classical | veragrid | 6 | 3e-15 1 | 1e-05 1 | another program | the definition of sigma on the solved voltages, tests/published/_net.py |
| `sigma` | 7 buses with a phase shifter | sigma_im, dpr | veragrid | 6 | 3e-15 1 | 1e-05 1 | another program | the definition of sigma on the solved voltages, tests/published/_net.py |
| `sigma` | 7 buses with a phase shifter | sigma_re, classical | veragrid | 6 | 6.7e-16 1 | 1e-05 1 | another program | the definition of sigma on the solved voltages, tests/published/_net.py |
| `sigma` | 7 buses with a phase shifter | sigma_re, dpr | veragrid | 6 | 6.7e-16 1 | 1e-05 1 | another program | the definition of sigma on the solved voltages, tests/published/_net.py |
| `sim` | three buses | cost of the day ahead, copper_plate, all_off | sienna | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | cost of the day ahead, copper_plate, as_in_case | sienna | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | cost of the day ahead, dc, all_off | sienna | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | cost of the day ahead, dc, as_in_case | sienna | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | energy cost of the real time, copper_plate, all_off | sienna | 1 | 0 $ | 0.001 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | energy cost of the real time, copper_plate, as_in_case | sienna | 1 | 0 $ | 0.001 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | energy cost of the real time, dc, all_off | sienna | 1 | 2.9e-11 $ | 0.001 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | energy cost of the real time, dc, as_in_case | sienna | 1 | 4.4e-11 $ | 0.001 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | output in real time, copper_plate, all_off | sienna | 288 | 5.7e-14 MW | 0.01 MW | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | output in real time, copper_plate, as_in_case | sienna | 288 | 4.3e-14 MW | 0.01 MW | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | output in real time, dc, all_off | sienna | 288 | 7.8e-14 MW | 0.01 MW | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | output in real time, dc, as_in_case | sienna | 288 | 7.8e-14 MW | 0.01 MW | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `stochastic_pflow` | 7 buses with a phase shifter | chance of overload, latin_hypercube | veragrid | 9 | 9.3e-17 1 | 0.032 1 | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | chance of overload, monte_carlo | veragrid | 9 | 9.3e-17 1 | 0.032 1 | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | deviations of the branches, latin_hypercube | veragrid | 9 | 0.005 mw | 5.5 % | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | deviations of the branches, monte_carlo | veragrid | 9 | 0.017 mw | 5.5 % | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | deviations of the buses, latin_hypercube | veragrid | 5 | 2.8e-06 pu | 5.5 % | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | deviations of the buses, monte_carlo | veragrid | 5 | 7.3e-06 pu | 5.5 % | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at branch:1-2-1, latin_hypercube | veragrid | 1 | 0.00034 mw | 0.054 mw | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at branch:1-2-1, monte_carlo | veragrid | 1 | 0.0091 mw | 0.054 mw | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at branch:1-2-2, latin_hypercube | veragrid | 1 | 0.00024 mw | 0.032 mw | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at branch:1-2-2, monte_carlo | veragrid | 1 | 0.0055 mw | 0.032 mw | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at branch:1-3-1, latin_hypercube | veragrid | 1 | 0.00042 mw | 0.049 mw | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at branch:1-3-1, monte_carlo | veragrid | 1 | 0.013 mw | 0.049 mw | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at branch:2-3-1, latin_hypercube | veragrid | 1 | 1.7e-05 mw | 0.015 mw | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at branch:2-3-1, monte_carlo | veragrid | 1 | 0.0041 mw | 0.015 mw | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at branch:2-5-1, latin_hypercube | veragrid | 1 | 0.00043 mw | 0.072 mw | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at branch:2-5-1, monte_carlo | veragrid | 1 | 0.014 mw | 0.072 mw | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at branch:3-4-1, latin_hypercube | veragrid | 1 | 0.00034 mw | 0.068 mw | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at branch:3-4-1, monte_carlo | veragrid | 1 | 0.017 mw | 0.068 mw | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at branch:4-5-1, latin_hypercube | veragrid | 1 | 0.00031 mw | 0.041 mw | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at branch:4-5-1, monte_carlo | veragrid | 1 | 0.0042 mw | 0.041 mw | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at branch:5-6-1, latin_hypercube | veragrid | 1 | 0.00044 mw | 0.063 mw | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at branch:5-6-1, monte_carlo | veragrid | 1 | 0.011 mw | 0.063 mw | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at branch:6-7-1, latin_hypercube | veragrid | 1 | 4.7e-05 mw | 0.021 mw | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at branch:6-7-1, monte_carlo | veragrid | 1 | 0.007 mw | 0.021 mw | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at bus:2, latin_hypercube | veragrid | 1 | 9.1e-07 pu | 0.00012 pu | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at bus:2, monte_carlo | veragrid | 1 | 2.7e-06 pu | 0.00012 pu | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at bus:4, latin_hypercube | veragrid | 1 | 1.3e-06 pu | 0.00013 pu | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at bus:4, monte_carlo | veragrid | 1 | 9.2e-06 pu | 0.00013 pu | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at bus:5, latin_hypercube | veragrid | 1 | 2.9e-06 pu | 0.00014 pu | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at bus:5, monte_carlo | veragrid | 1 | 9.6e-06 pu | 0.00014 pu | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at bus:6, latin_hypercube | veragrid | 1 | 5e-06 pu | 0.00018 pu | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at bus:6, monte_carlo | veragrid | 1 | 2.1e-05 pu | 0.00018 pu | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at bus:7, latin_hypercube | veragrid | 1 | 5.5e-06 pu | 0.00019 pu | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `stochastic_pflow` | 7 buses with a phase shifter | mean at bus:7, monte_carlo | veragrid | 1 | 2.9e-05 pu | 0.00019 pu | another program | the slopes of the power flow by each load, tests/published/_net.py, added as squares |
| `storage_dispatch` | three buses | cost | pandapower | 1 | 0 $ | 0.01 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `storage_dispatch` | three buses | cost_without | pandapower | 1 | 0 $ | 0.01 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `switching` | PowerModels case5 | branches closed | pandapower | 1 | 0 | exact | published | PowerModels.jl v0.21.7, test/ots.jl (github.com/lanl-ansi/PowerModels.jl) |
| `switching` | PowerModels case5 | cost with none open | pandapower | 1 | 1.1e-11 $/h | 0.01 $/h | another program | DC dispatch of the test for every set of open branches, scipy's HiGHS (tests/published/_dispatch.py) |
| `switching` | PowerModels case5 | least cost | pandapower | 1 | 0.05 $/h | 0.06 $/h | published | PowerModels.jl v0.21.7, test/ots.jl (github.com/lanl-ansi/PowerModels.jl) |
| `switching` | pglib5 | least cost of every set of open branches | pandapower | 1 | 0 $/h | 0.0001 % | another program | DC dispatch of the test for every set of open branches, scipy's HiGHS (tests/published/_dispatch.py) |
| `switching` | powermodels5 | least cost of every set of open branches | pandapower | 1 | 3.6e-12 $/h | 0.0001 % | another program | DC dispatch of the test for every set of open branches, scipy's HiGHS (tests/published/_dispatch.py) |
| `switching` | two buses with an angle limit | least cost at the angle limit | pandapower | 1 | 2.3e-13 $/h | 0.01 $/h | worked by hand | a line without resistance at an angle of 30 degrees, worked out in the test |
| `tap_control` | 7 buses with a phase shifter | position, set to 0.96, from -10 | pandapower | 1 | 0 1 | exact | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | position, set to 0.96, from -10 | veragrid | 1 | 0 1 | exact | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | position, set to 1.03, from -1 | pandapower | 1 | 0 1 | exact | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | position, set to 1.03, from -1 | veragrid | 1 | 0 1 | exact | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | position, set to 1.03, from -10 | pandapower | 1 | 0 1 | exact | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | position, set to 1.03, from -10 | veragrid | 1 | 0 1 | exact | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | ratio, set to 0.96, from -10 | pandapower | 1 | 0 1 | 1e-09 1 | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | ratio, set to 0.96, from -10 | veragrid | 1 | 0 1 | 1e-09 1 | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | ratio, set to 1.03, from -1 | pandapower | 1 | 0 1 | 1e-09 1 | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | ratio, set to 1.03, from -1 | veragrid | 1 | 0 1 | 1e-09 1 | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | ratio, set to 1.03, from -10 | pandapower | 1 | 0 1 | 1e-09 1 | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | ratio, set to 1.03, from -10 | veragrid | 1 | 0 1 | 1e-09 1 | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | v_before_pu, set to 0.96, from -10 | pandapower | 1 | 9.4e-10 pu | 1e-05 pu | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | v_before_pu, set to 0.96, from -10 | veragrid | 1 | 0 pu | 1e-05 pu | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | v_before_pu, set to 1.03, from -1 | pandapower | 1 | 9.4e-10 pu | 1e-05 pu | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | v_before_pu, set to 1.03, from -1 | veragrid | 1 | 0 pu | 1e-05 pu | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | v_before_pu, set to 1.03, from -10 | pandapower | 1 | 9.4e-10 pu | 1e-05 pu | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | v_before_pu, set to 1.03, from -10 | veragrid | 1 | 0 pu | 1e-05 pu | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | v_pu, set to 0.96, from -10 | pandapower | 1 | 9.6e-14 pu | 1e-05 pu | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | v_pu, set to 0.96, from -10 | veragrid | 1 | 2.4e-14 pu | 1e-05 pu | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | v_pu, set to 1.03, from -1 | pandapower | 1 | 9.5e-14 pu | 1e-05 pu | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | v_pu, set to 1.03, from -1 | veragrid | 1 | 4.4e-16 pu | 1e-05 pu | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | v_pu, set to 1.03, from -10 | pandapower | 1 | 8.9e-16 pu | 1e-05 pu | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tap_control` | 7 buses with a phase shifter | v_pu, set to 1.03, from -10 | veragrid | 1 | 6.7e-16 pu | 1e-05 pu | another program | a power flow at each position by Newton's method, tests/published/_net.py |
| `tds` | Kundur's Example 13.1 | critical clearing time 0.0868 s within half a millisecond | andes | 4 | 0 | exact | worked by hand | equal-area criterion, t = sqrt(4 H (d_c - d_0) / (w0 P_m)) |
| `tds` | Kundur's Example 13.1 | critical clearing time 0.0868 s within half a millisecond | sienna | 4 | 0 | exact | worked by hand | equal-area criterion, t = sqrt(4 H (d_c - d_0) / (w0 P_m)) |
| `tds` | Kundur's Example 13.1 | critical clearing time 0.0868 s within half a millisecond | veragrid | 4 | 0 | exact | worked by hand | equal-area criterion, t = sqrt(4 H (d_c - d_0) / (w0 P_m)) |
| `tds` | Kundur's Example 13.1 | keeps in step when cleared at 0.08 s, and not at 0.09 s | andes | 2 | 0 | exact | published | Kundur, Power System Stability and Control, Example 13.1, as worked in EE549 (IIT Patna), slides 18-23, https://www.iitp.ac.in/~siva/2022/ee549/Transient_Stability.pdf |
| `tds` | Kundur's Example 13.1 | keeps in step when cleared at 0.08 s, and not at 0.09 s | sienna | 2 | 0 | exact | published | Kundur, Power System Stability and Control, Example 13.1, as worked in EE549 (IIT Patna), slides 18-23, https://www.iitp.ac.in/~siva/2022/ee549/Transient_Stability.pdf |
| `tds` | Kundur's Example 13.1 | keeps in step when cleared at 0.08 s, and not at 0.09 s | veragrid | 2 | 0 | exact | published | Kundur, Power System Stability and Control, Example 13.1, as worked in EE549 (IIT Patna), slides 18-23, https://www.iitp.ac.in/~siva/2022/ee549/Transient_Stability.pdf |
| `tds` | Kundur's Example 13.1 | largest rotor angle | andes | 1 | 0.00055 deg | 0.3 deg | worked by hand | equal-area criterion |
| `tds` | Kundur's Example 13.1 | largest rotor angle | sienna | 1 | 0.0024 deg | 0.3 deg | worked by hand | equal-area criterion |
| `tds` | Kundur's Example 13.1 | largest rotor angle | veragrid | 1 | 0.01 deg | 0.3 deg | worked by hand | equal-area criterion |
| `tds` | Kundur's Example 13.1 | rotor angle before the fault | andes | 1 | 0.0023 deg | 0.01 deg | published | Kundur, Power System Stability and Control, Example 13.1, as worked in EE549 (IIT Patna), slides 18-23, https://www.iitp.ac.in/~siva/2022/ee549/Transient_Stability.pdf |
| `tds` | Kundur's Example 13.1 | rotor angle before the fault | sienna | 1 | 0.0023 deg | 0.01 deg | published | Kundur, Power System Stability and Control, Example 13.1, as worked in EE549 (IIT Patna), slides 18-23, https://www.iitp.ac.in/~siva/2022/ee549/Transient_Stability.pdf |
| `tds` | Kundur's Example 13.1 | rotor angle before the fault | veragrid | 1 | 0.0023 deg | 0.01 deg | published | Kundur, Power System Stability and Control, Example 13.1, as worked in EE549 (IIT Patna), slides 18-23, https://www.iitp.ac.in/~siva/2022/ee549/Transient_Stability.pdf |
| `tds` | Kundur's two areas | angle of machine 2 against machine 1 | andes | 1928 | 0.00055 deg | 0.043 deg | another program | GENROU by DOP853, tests/published/_round_rotor.py |
| `tds` | Kundur's two areas | angle of machine 2 against machine 1 | sienna | 1937 | 0.0012 deg | 0.043 deg | another program | GENROU by DOP853, tests/published/_round_rotor.py |
| `tds` | Kundur's two areas | angle of machine 2 against machine 1 | veragrid | 1921 | 0.00019 deg | 0.043 deg | another program | GENROU by DOP853, tests/published/_round_rotor.py |
| `tds` | Kundur's two areas | angle of machine 3 against machine 1 | andes | 1928 | 0.0022 deg | 0.3 deg | another program | GENROU by DOP853, tests/published/_round_rotor.py |
| `tds` | Kundur's two areas | angle of machine 3 against machine 1 | sienna | 1937 | 0.0014 deg | 0.3 deg | another program | GENROU by DOP853, tests/published/_round_rotor.py |
| `tds` | Kundur's two areas | angle of machine 3 against machine 1 | veragrid | 1921 | 0.0016 deg | 0.3 deg | another program | GENROU by DOP853, tests/published/_round_rotor.py |
| `tds` | Kundur's two areas | angle of machine 4 against machine 1 | andes | 1928 | 0.0021 deg | 0.28 deg | another program | GENROU by DOP853, tests/published/_round_rotor.py |
| `tds` | Kundur's two areas | angle of machine 4 against machine 1 | sienna | 1937 | 0.0014 deg | 0.28 deg | another program | GENROU by DOP853, tests/published/_round_rotor.py |
| `tds` | Kundur's two areas | angle of machine 4 against machine 1 | veragrid | 1921 | 0.0016 deg | 0.28 deg | another program | GENROU by DOP853, tests/published/_round_rotor.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, fault | andes | 968 | 0.014 deg | 0.78 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, fault | sienna | 976 | 0.077 deg | 0.78 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, fault | veragrid | 961 | 0.0087 deg | 0.78 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, line trip | andes | 963 | 0.0022 deg | 0.073 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, line trip | sienna | 967 | 0.00072 deg | 0.073 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, line trip | veragrid | 961 | 0.0011 deg | 0.073 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, load step | andes | 963 | 0.00044 deg | 0.033 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, load step | sienna | 967 | 0.00072 deg | 0.033 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, load step | veragrid | 961 | 0.00023 deg | 0.033 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, unit trip | andes | 963 | 0.0038 deg | 0.12 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, unit trip | sienna | 967 | 0.018 deg | 0.12 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, unit trip | veragrid | 961 | 0.002 deg | 0.12 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 3 against machine 1, fault | andes | 968 | 0.011 deg | 0.54 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 3 against machine 1, fault | sienna | 976 | 0.065 deg | 0.54 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 3 against machine 1, fault | veragrid | 961 | 0.0079 deg | 0.54 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 3 against machine 1, line trip | andes | 963 | 0.0026 deg | 0.088 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 3 against machine 1, line trip | sienna | 967 | 0.0013 deg | 0.088 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 3 against machine 1, line trip | veragrid | 961 | 0.0013 deg | 0.088 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 3 against machine 1, load step | andes | 963 | 0.0006 deg | 0.032 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 3 against machine 1, load step | sienna | 967 | 0.00078 deg | 0.032 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 3 against machine 1, load step | veragrid | 961 | 0.00034 deg | 0.032 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 1, fault | andes | 968 | 1.3e-06 pu | 0.00019 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 1, fault | sienna | 976 | 3.1e-05 pu | 0.00019 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 1, fault | veragrid | 961 | 1.3e-06 pu | 0.00019 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 1, line trip | andes | 963 | 2.2e-07 pu | 6.2e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 1, line trip | sienna | 967 | 1.9e-06 pu | 6.2e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 1, line trip | veragrid | 961 | 5.5e-08 pu | 6.2e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 1, load step | andes | 963 | 2.2e-07 pu | 9.5e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 1, load step | sienna | 967 | 4.9e-06 pu | 9.5e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 1, load step | veragrid | 961 | 3e-08 pu | 9.5e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 1, unit trip | andes | 963 | 9.2e-07 pu | 0.00034 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 1, unit trip | sienna | 967 | 6.6e-05 pu | 0.00034 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 1, unit trip | veragrid | 961 | 2.1e-07 pu | 0.00034 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, fault | andes | 968 | 6.4e-06 pu | 0.00024 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, fault | sienna | 976 | 2e-05 pu | 0.00024 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, fault | veragrid | 961 | 1.7e-06 pu | 0.00024 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, line trip | andes | 963 | 6.1e-07 pu | 5.8e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, line trip | sienna | 967 | 1.6e-06 pu | 5.8e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, line trip | veragrid | 961 | 3.9e-07 pu | 5.8e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, load step | andes | 963 | 3.2e-07 pu | 9.4e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, load step | sienna | 967 | 4.7e-06 pu | 9.4e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, load step | veragrid | 961 | 1e-07 pu | 9.4e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, unit trip | andes | 963 | 1.7e-06 pu | 0.00032 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, unit trip | sienna | 967 | 5.8e-05 pu | 0.00032 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, unit trip | veragrid | 961 | 6.4e-07 pu | 0.00032 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, the example case | angle of machine 2 against machine 1, 10 s | andes | 1206 | 0.44 deg | 0.84 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, the example case | angle of machine 2 against machine 1, 10 s | sienna | 1219 | 0.081 deg | 0.84 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, the example case | angle of machine 2 against machine 1, 10 s | veragrid | 1201 | 0.47 deg | 0.84 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, the example case | angle of machine 3 against machine 1, 10 s | andes | 1206 | 0.43 deg | 0.6 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, the example case | angle of machine 3 against machine 1, 10 s | sienna | 1219 | 0.061 deg | 0.6 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, the example case | angle of machine 3 against machine 1, 10 s | veragrid | 1201 | 0.45 deg | 0.6 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, the example case | speed of machine 1, 10 s | andes | 1206 | 3.6e-05 pu | 0.00077 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, the example case | speed of machine 1, 10 s | sienna | 1219 | 1.3e-05 pu | 0.00077 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, the example case | speed of machine 1, 10 s | veragrid | 1201 | 4.2e-05 pu | 0.00077 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, the example case | speed of machine 2, 10 s | andes | 1206 | 0.00012 pu | 0.00088 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, the example case | speed of machine 2, 10 s | sienna | 1219 | 1.6e-05 pu | 0.00088 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, the example case | speed of machine 2, 10 s | veragrid | 1201 | 0.00012 pu | 0.00088 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, the example case | speed of machine 3, 10 s | andes | 1206 | 0.0001 pu | 0.00084 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, the example case | speed of machine 3, 10 s | sienna | 1219 | 1.9e-05 pu | 0.00084 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, the example case | speed of machine 3, 10 s | veragrid | 1201 | 0.00011 pu | 0.00084 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `topology` | 6 buses in three parts | branches at each bus | pandapower | 6 | 0 | exact | worked by hand | a breadth-first search over the branches in service, in the test |
| `topology` | 6 buses in three parts | branches at each bus | veragrid | 6 | 0 | exact | worked by hand | a breadth-first search over the branches in service, in the test |
| `topology` | 6 buses in three parts | buses each bridge cuts off | pandapower | 2 | 0 | exact | worked by hand | a breadth-first search over the branches in service, in the test |
| `topology` | 6 buses in three parts | buses each bridge cuts off | veragrid | 2 | 0 | exact | worked by hand | a breadth-first search over the branches in service, in the test |
| `topology` | 6 buses in three parts | distance to the reference | pandapower | 3 | 0 | exact | worked by hand | a breadth-first search over the branches in service, in the test |
| `topology` | 6 buses in three parts | distance to the reference | veragrid | 3 | 0 | exact | worked by hand | a breadth-first search over the branches in service, in the test |
| `topology` | 6 buses in three parts | number of parts | pandapower | 1 | 0 | exact | worked by hand | a breadth-first search over the branches in service, in the test |
| `topology` | 6 buses in three parts | number of parts | veragrid | 1 | 0 | exact | worked by hand | a breadth-first search over the branches in service, in the test |
| `topology` | 7 buses with a phase shifter | branches at each bus | pandapower | 7 | 0 | exact | worked by hand | a breadth-first search over the branches in service, in the test |
| `topology` | 7 buses with a phase shifter | branches at each bus | veragrid | 7 | 0 | exact | worked by hand | a breadth-first search over the branches in service, in the test |
| `topology` | 7 buses with a phase shifter | buses each bridge cuts off | pandapower | 2 | 0 | exact | worked by hand | a breadth-first search over the branches in service, in the test |
| `topology` | 7 buses with a phase shifter | buses each bridge cuts off | veragrid | 2 | 0 | exact | worked by hand | a breadth-first search over the branches in service, in the test |
| `topology` | 7 buses with a phase shifter | distance to the reference | pandapower | 7 | 0 | exact | worked by hand | a breadth-first search over the branches in service, in the test |
| `topology` | 7 buses with a phase shifter | distance to the reference | veragrid | 7 | 0 | exact | worked by hand | a breadth-first search over the branches in service, in the test |
| `topology` | 7 buses with a phase shifter | number of parts | pandapower | 1 | 0 | exact | worked by hand | a breadth-first search over the branches in service, in the test |
| `topology` | 7 buses with a phase shifter | number of parts | veragrid | 1 | 0 | exact | worked by hand | a breadth-first search over the branches in service, in the test |
| `transfer_capacity` | Overbye 5-bus | MW left by line and outage | veragrid | 10 | 4.8e-12 MW | 0.0001 MW or 0.0001 % | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `transfer_capacity` | Overbye 5-bus | capacity after any outage | veragrid | 1 | 2e-14 MW | 0.0001 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `transfer_capacity` | Overbye 5-bus | capacity from bus 2 to bus 3 | veragrid | 1 | 0.75 MW | 1 MW | published | T. J. Overbye, ECEN 615, Texas A&M University, fall 2020, lecture 13, the five-bus example (overbye.engr.tamu.edu, ECEN615_Fall2020_Lect13.pdf) |
| `transfer_capacity` | Overbye 5-bus | capacity from bus 2 to bus 3, DC | veragrid | 1 | 1.4e-14 MW | 1e-06 MW | worked by hand | flow factors 6/11, -2/11 and -1/11 of line 2-3 for buses 2, 3 and 5 |
| `transfer_capacity` | Overbye 5-bus | share of the transfer on each line | veragrid | 5 | 8.2e-05 1 | 0.0001 1 | published | T. J. Overbye, ECEN 615, Texas A&M University, fall 2020, lecture 13, the five-bus example (overbye.engr.tamu.edu, ECEN615_Fall2020_Lect13.pdf) |
| `transfer_capacity` | PGLib IEEE RTS 24-bus | MW left by line and outage | veragrid | 64 | 8.7e-10 MW | 0.0001 MW or 0.0001 % | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `transfer_capacity` | PGLib IEEE RTS 24-bus | capacity after any outage | veragrid | 1 | 6.5e-13 MW | 0.0001 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `transfer_capacity_series` | Overbye 5-bus | capacity by step | veragrid | 3 | 7.8e-14 MW | 0.0001 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `transfer_capacity_series` | PGLib IEEE RTS 24-bus | capacity by step | veragrid | 3 | 1.2e-12 MW | 0.0001 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `uc` | Wood and Wollenberg, four units | cost of the horizon | sienna | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | Wood and Wollenberg, four units | cost of the horizon | veragrid | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | Wood and Wollenberg, four units | production cost of hours 1, 2, 4, 5 and 8 | sienna | 5 | 0.36 $ | 0.6 $ | published | A. J. Wood and B. F. Wollenberg, Power Generation, Operation, and Control, 2nd ed., the four-unit example of chapter 5, as printed in scirp.org/html/58014_58014.htm |
| `uc` | Wood and Wollenberg, four units | production cost of hours 1, 2, 4, 5 and 8 | veragrid | 5 | 0.36 $ | 0.6 $ | published | A. J. Wood and B. F. Wollenberg, Power Generation, Operation, and Control, 2nd ed., the four-unit example of chapter 5, as printed in scirp.org/html/58014_58014.htm |
| `uc` | three buses | cost of the horizon, copper_plate, all_off | sienna | 1 | 2.2e-11 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | cost of the horizon, copper_plate, all_off | veragrid | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | cost of the horizon, copper_plate, as_in_case | sienna | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | cost of the horizon, copper_plate, as_in_case | veragrid | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | cost of the horizon, dc, all_off | sienna | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | cost of the horizon, dc, all_off | veragrid | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | cost of the horizon, dc, as_in_case | sienna | 1 | 3.6e-12 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | cost of the horizon, dc, as_in_case | veragrid | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | cost with a first step at its ramp | sienna | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | cost with a first step at its ramp | veragrid | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | output of the units, copper_plate, all_off | sienna | 18 | 7.6e-13 MW | 0.01 MW | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | output of the units, copper_plate, all_off | veragrid | 18 | 1.4e-14 MW | 0.01 MW | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | output of the units, copper_plate, as_in_case | sienna | 18 | 2.8e-14 MW | 0.01 MW | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | output of the units, copper_plate, as_in_case | veragrid | 18 | 2.8e-14 MW | 0.01 MW | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | output of the units, dc, all_off | sienna | 18 | 1.2e-13 MW | 0.01 MW | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | output of the units, dc, all_off | veragrid | 18 | 5e-14 MW | 0.01 MW | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | output of the units, dc, as_in_case | sienna | 18 | 2.3e-13 MW | 0.01 MW | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | output of the units, dc, as_in_case | veragrid | 18 | 9.2e-14 MW | 0.01 MW | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | two buses 7 pu apart, ratio 0 | cost with 7 rad across the branch | sienna | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `uc` | two buses 7 pu apart, ratio 0 | cost with 7 rad across the branch | veragrid | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `uc` | two buses 7 pu apart, ratio 0.98 | cost with 7 rad across the branch | sienna | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `uc` | two buses 7 pu apart, ratio 0.98 | cost with 7 rad across the branch | veragrid | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `uc` | ww_commitment | cost with minimum times, copper_plate | sienna | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | ww_commitment | cost with minimum times, dc | sienna | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | ww_commitment | cost with minimum times, ptdf | sienna | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `unbalanced_fault` | Five buses (NPTEL) | line-to-line current through j0.1 | pandapower | 1 | 1.8e-06 pu | 0.0005 pu | published | NPTEL 108107028 Computer Aided Power System Analysis (IIT Roorkee), module 4, lecture 11, line-to-line fault at bus 5, https://archive.nptel.ac.in/content/storage2/courses/108107028/module4/ |
| `unbalanced_fault` | Five buses (NPTEL) | line-to-line current through j0.1 | veragrid | 1 | 1.9e-06 pu | 0.0005 pu | published | NPTEL 108107028 Computer Aided Power System Analysis (IIT Roorkee), module 4, lecture 11, line-to-line fault at bus 5, https://archive.nptel.ac.in/content/storage2/courses/108107028/module4/ |
| `unbalanced_fault` | Six buses with taps, a shifter and parallel circuits | IEC double_line_to_ground, cos(phi) = 0.85 | pandapower | 6 | 5.5e-08 pu | 0.001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `unbalanced_fault` | Six buses with taps, a shifter and parallel circuits | IEC double_line_to_ground, cos(phi) = 1.0 | pandapower | 6 | 5.6e-08 pu | 0.001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `unbalanced_fault` | Six buses with taps, a shifter and parallel circuits | IEC line_to_ground, cos(phi) = 0.85 | pandapower | 6 | 9.5e-08 pu | 0.001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `unbalanced_fault` | Six buses with taps, a shifter and parallel circuits | IEC line_to_ground, cos(phi) = 1.0 | pandapower | 6 | 9.5e-08 pu | 0.001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `unbalanced_fault` | Six buses with taps, a shifter and parallel circuits | IEC line_to_line, cos(phi) = 0.85 | pandapower | 6 | 3.6e-15 pu | 0.001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `unbalanced_fault` | Six buses with taps, a shifter and parallel circuits | IEC line_to_line, cos(phi) = 1.0 | pandapower | 6 | 1.8e-14 pu | 0.001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `unbalanced_fault` | Six buses with taps, a shifter and parallel circuits | double_line_to_ground on the power flow | pandapower | 6 | 6.4e-08 pu | 0.001 % | another program | the fault on the power flow by superposition, Zbus and power flow of tests/published/_network.py |
| `unbalanced_fault` | Six buses with taps, a shifter and parallel circuits | double_line_to_ground on the power flow | veragrid | 6 | 1.2e-06 pu | 0.001 % | another program | the fault on the power flow by superposition, Zbus and power flow of tests/published/_network.py |
| `unbalanced_fault` | Six buses with taps, a shifter and parallel circuits | line_to_ground on the power flow | pandapower | 6 | 8.1e-08 pu | 0.001 % | another program | the fault on the power flow by superposition, Zbus and power flow of tests/published/_network.py |
| `unbalanced_fault` | Six buses with taps, a shifter and parallel circuits | line_to_ground on the power flow | veragrid | 6 | 5.1e-07 pu | 0.001 % | another program | the fault on the power flow by superposition, Zbus and power flow of tests/published/_network.py |
| `unbalanced_fault` | Six buses with taps, a shifter and parallel circuits | line_to_line on the power flow | pandapower | 6 | 1.1e-12 pu | 0.001 % | another program | the fault on the power flow by superposition, Zbus and power flow of tests/published/_network.py |
| `unbalanced_fault` | Six buses with taps, a shifter and parallel circuits | line_to_line on the power flow | veragrid | 6 | 6.5e-07 pu | 0.001 % | another program | the fault on the power flow by superposition, Zbus and power flow of tests/published/_network.py |
| `unbalanced_fault` | Two machines, one line (SRM) | double_line_to_ground current | pandapower | 1 | 0.0016 pu | 0.04 % | published | SRM Institute, EE0308 Power System Analysis, chapter 4, example 8 (network of problem 9), https://webstor.srmist.edu.in/web_assets/srm_mainsite/files/files/Chapter4.pdf |
| `unbalanced_fault` | Two machines, one line (SRM) | double_line_to_ground current | veragrid | 1 | 0.0016 pu | 0.04 % | published | SRM Institute, EE0308 Power System Analysis, chapter 4, example 8 (network of problem 9), https://webstor.srmist.edu.in/web_assets/srm_mainsite/files/files/Chapter4.pdf |
| `unbalanced_fault` | Two machines, one line (SRM) | double_line_to_ground through an impedance, Dyn | pandapower | 4 | 2.2e-13 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | double_line_to_ground through an impedance, Dyn | veragrid | 4 | 2.2e-07 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | double_line_to_ground through an impedance, YNd | pandapower | 4 | 1.6e-12 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | double_line_to_ground through an impedance, YNd | veragrid | 4 | 5.2e-07 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | double_line_to_ground through an impedance, YNyn | pandapower | 4 | 1.6e-08 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | double_line_to_ground through an impedance, YNyn | veragrid | 4 | 1.7e-07 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | double_line_to_ground through an impedance, Yy | pandapower | 4 | 1.6e-12 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | double_line_to_ground through an impedance, Yy | veragrid | 4 | 2.2e-07 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_ground current | pandapower | 1 | 0.00046 pu | 0.04 % | published | SRM Institute, EE0308 Power System Analysis, chapter 4, example 6 (network of problem 9), https://webstor.srmist.edu.in/web_assets/srm_mainsite/files/files/Chapter4.pdf |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_ground current | veragrid | 1 | 0.00046 pu | 0.04 % | published | SRM Institute, EE0308 Power System Analysis, chapter 4, example 6 (network of problem 9), https://webstor.srmist.edu.in/web_assets/srm_mainsite/files/files/Chapter4.pdf |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_ground through an impedance, Dyn | pandapower | 4 | 2.1e-14 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_ground through an impedance, Dyn | veragrid | 4 | 2.2e-07 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_ground through an impedance, YNd | pandapower | 4 | 6e-12 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_ground through an impedance, YNd | veragrid | 4 | 1.7e-07 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_ground through an impedance, YNyn | pandapower | 4 | 2.3e-08 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_ground through an impedance, YNyn | veragrid | 4 | 4.5e-07 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_ground through an impedance, Yy | pandapower | 4 | 6e-12 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_ground through an impedance, Yy | veragrid | 4 | 2.2e-07 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_line current | pandapower | 1 | 0.00086 pu | 0.04 % | published | SRM Institute, EE0308 Power System Analysis, chapter 4, example 7 (network of problem 9), https://webstor.srmist.edu.in/web_assets/srm_mainsite/files/files/Chapter4.pdf |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_line current | veragrid | 1 | 0.00086 pu | 0.04 % | published | SRM Institute, EE0308 Power System Analysis, chapter 4, example 7 (network of problem 9), https://webstor.srmist.edu.in/web_assets/srm_mainsite/files/files/Chapter4.pdf |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_line through an impedance, Dyn | pandapower | 4 | 8.9e-16 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_line through an impedance, Dyn | veragrid | 4 | 1.8e-07 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_line through an impedance, YNd | pandapower | 4 | 8.9e-16 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_line through an impedance, YNd | veragrid | 4 | 1.8e-07 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_line through an impedance, YNyn | pandapower | 4 | 8.9e-16 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_line through an impedance, YNyn | veragrid | 4 | 1.8e-07 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_line through an impedance, Yy | pandapower | 4 | 8.9e-16 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | Two machines, one line (SRM) | line_to_line through an impedance, Yy | veragrid | 4 | 1.8e-07 pu | 1e-06 pu or 0.001 % | worked by hand | sequence networks joined at the fault, Zbus in the test |
| `unbalanced_fault` | WSCC 9, classical | IEC double_line_to_ground, cos(phi) = 0.85 | pandapower | 9 | 3e-08 pu | 0.001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `unbalanced_fault` | WSCC 9, classical | IEC double_line_to_ground, cos(phi) = 1.0 | pandapower | 9 | 3e-08 pu | 0.001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `unbalanced_fault` | WSCC 9, classical | IEC line_to_ground, cos(phi) = 0.85 | pandapower | 9 | 4.9e-08 pu | 0.001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `unbalanced_fault` | WSCC 9, classical | IEC line_to_ground, cos(phi) = 1.0 | pandapower | 9 | 5.1e-08 pu | 0.001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `unbalanced_fault` | WSCC 9, classical | IEC line_to_line, cos(phi) = 0.85 | pandapower | 9 | 5.3e-15 pu | 0.001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `unbalanced_fault` | WSCC 9, classical | IEC line_to_line, cos(phi) = 1.0 | pandapower | 9 | 1.1e-14 pu | 0.001 % | worked by hand | IEC 60909-0: c = 1.1, K_G = c / (1 + x''d sin(phi)), K_T = 0.95 c / (1 + 0.6 x_T), Zbus in the test |
| `unbalanced_fault` | WSCC 9, classical | double_line_to_ground on the power flow | pandapower | 9 | 3e-08 pu | 0.001 % | another program | the fault on the power flow by superposition, Zbus and power flow of tests/published/_network.py |
| `unbalanced_fault` | WSCC 9, classical | double_line_to_ground on the power flow | veragrid | 9 | 8.1e-07 pu | 0.001 % | another program | the fault on the power flow by superposition, Zbus and power flow of tests/published/_network.py |
| `unbalanced_fault` | WSCC 9, classical | line_to_ground on the power flow | pandapower | 9 | 4.3e-08 pu | 0.001 % | another program | the fault on the power flow by superposition, Zbus and power flow of tests/published/_network.py |
| `unbalanced_fault` | WSCC 9, classical | line_to_ground on the power flow | veragrid | 9 | 1.3e-06 pu | 0.001 % | another program | the fault on the power flow by superposition, Zbus and power flow of tests/published/_network.py |
| `unbalanced_fault` | WSCC 9, classical | line_to_line on the power flow | pandapower | 9 | 5.4e-11 pu | 0.001 % | another program | the fault on the power flow by superposition, Zbus and power flow of tests/published/_network.py |
| `unbalanced_fault` | WSCC 9, classical | line_to_line on the power flow | veragrid | 9 | 8.1e-07 pu | 0.001 % | another program | the fault on the power flow by superposition, Zbus and power flow of tests/published/_network.py |

## Workflows driven from end to end

| Date | Way | System | Analysis | Engines | What was done | Result |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-12-30 | mcp | WSCC 9 (opened) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=1.373277; veragrid: nose reached |
| 2026-12-30 | mcp | WSCC 9 (opened) | `dcpf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-30 | mcp | WSCC 9 (opened) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-30 | mcp | WSCC 9 (opened) | `eig` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-30 | mcp | WSCC 9 (opened) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 (opened) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 (opened) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 (opened) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 (opened) | `line_temperature` | pandapower | no | pandapower: refused, the weather model needs wind_m_s, wind_angle_deg, sun_w_m2 |
| 2026-12-30 | mcp | WSCC 9 (opened) | `matrices` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-30 | mcp | WSCC 9 (opened) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-30 | mcp | WSCC 9 (opened) | `pflow` | andes pandapower veragrid | yes | andes: completed; pandapower: completed; veragrid: completed |
| 2026-12-30 | mcp | WSCC 9 (opened) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 (opened) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 (opened) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 (opened) | `short_circuit` | veragrid pandapower | partly | veragrid: completed; pandapower: refused, the rated power factor is unknown for machines gen:1-1, gen:2-1, gen:3-1; rated_power_factor sets it for every |
| 2026-12-30 | mcp | WSCC 9 (opened) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 (opened) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 (opened) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 (opened) | `tds` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-30 | mcp | WSCC 9 (opened) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 (opened) | `unbalanced_fault` | veragrid pandapower | partly | veragrid: solved; pandapower: refused, the rated power factor is unknown for machines gen:1-1, gen:2-1, gen:3-1; rated_power_factor sets it for every |
| 2026-12-30 | mcp | WSCC 9 (opened) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 (opened) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 (opened) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 (opened) | `pflow_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 (opened) | `protection` | veragrid pandapower | partly | veragrid: solved; pandapower: refused, the rated power factor is unknown for machines gen:1-1, gen:2-1, gen:3-1; rated_power_factor sets it for every |
| 2026-12-30 | mcp | WSCC 9 (opened) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 (opened) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `candidate_investments` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=0.474855; veragrid: nose reached |
| 2026-12-30 | mcp | RTS-24 (opened) | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-30 | mcp | RTS-24 (opened) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-30 | mcp | RTS-24 (opened) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `line_temperature` | pandapower | no | pandapower: refused, the weather model needs wind_m_s, wind_angle_deg, sun_w_m2 |
| 2026-12-30 | mcp | RTS-24 (opened) | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-30 | mcp | RTS-24 (opened) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-30 | mcp | RTS-24 (opened) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `pflow` | andes sienna pandapower veragrid | yes | andes: completed; sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-30 | mcp | RTS-24 (opened) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `tap_control` | pandapower veragrid | yes | pandapower: 5 of 5 taps are at their last position; veragrid: 5 of 5 taps are at their last position |
| 2026-12-30 | mcp | RTS-24 (opened) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `cascade` | veragrid | yes | veragrid: the power flow after stage 1 has no solution, so the cascade |
| 2026-12-30 | mcp | RTS-24 (opened) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `equivalent` | pandapower veragrid | no | pandapower: refused, every reference bus must be kept for a Ward equivalent; missing bus:13; veragrid: refused, every reference bus must be kept for an equivalent; missing bus:13 |
| 2026-12-30 | mcp | RTS-24 (opened) | `opf_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `pflow_series` | pandapower veragrid sienna | partly | pandapower: solved; veragrid: solved; sienna: refused, TypeError: float() argument must be a string or a real number, not 'method' |
| 2026-12-30 | mcp | RTS-24 (opened) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-30 | mcp | RTS-24 (opened) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `uc` | veragrid sienna | partly | veragrid: solved; sienna: refused, the solver of this study, HiGHS, starts and stops units on straight cost curves only; these have a quadratic o |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `contingency` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=1.373277; veragrid: nose reached |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `dcpf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `eig` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `matrices` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `opf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `opf_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `pflow` | andes pandapower veragrid | yes | andes: completed; pandapower: completed; veragrid: completed |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `pflow_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `protection` | veragrid pandapower | partly | veragrid: solved; pandapower: refused, the rated power factor is unknown for machines gen:1-1, gen:2-1, gen:3-1; rated_power_factor sets it for every |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `sddp` | veragrid | yes | veragrid: 1: Different control voltage set points; 2: Different contro |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `short_circuit` | veragrid pandapower | partly | veragrid: completed; pandapower: refused, the rated power factor is unknown for machines gen:1-1, gen:2-1, gen:3-1; rated_power_factor sets it for every |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `tds` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `uc` | veragrid | yes | veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 with costs, ratings and areas (built) | `unbalanced_fault` | veragrid pandapower | partly | veragrid: solved; pandapower: refused, the rated power factor is unknown for machines gen:1-1, gen:2-1, gen:3-1; rated_power_factor sets it for every |
| 2026-12-30 | mcp | RTS-24 (opened) | `opf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-30 | mcp | RTS-24 (opened) | `sim` | sienna | yes | sienna: solved |
| 2026-12-30 | mcp | RTS-24 (opened) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 (built from nothing) | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-30 | mcp | WSCC 9 (built from nothing) | `opf_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 (built from nothing) | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-30 | mcp | WSCC 9 (built from nothing) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-30 | mcp | WSCC 9 (built from nothing) | `sim` | sienna | yes | sienna: solved |
| 2026-12-30 | mcp | WSCC 9 (built from nothing) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-30 | page | harbour town (built) | `pflow` | andes sienna pandapower veragrid | yes | every engine agrees within 1e-6 pu |
| 2026-12-30 | page | harbour town (built) | `eig` | andes sienna | yes | the modes both have agree |
| 2026-12-30 | page | harbour town (built) | `tds` | andes sienna | yes | fault at Market 33 within 4.8 % RMS |
| 2026-12-30 | page | harbour town (built) | `opf` | sienna pandapower veragrid | yes | wind 11 MW and hydro 22.5 MW at their most; voltages within 1.55e-4 pu |
| 2026-12-30 | page | harbour town (built) | `contingency` | sienna pandapower veragrid | yes | AC agrees; one DC outage of Sienna was wrong and is corrected |
| 2026-12-30 | page | harbour town (built) | `short_circuit` | pandapower veragrid | yes | 11 % apart by the voltage factor of IEC 60909 |
| 2026-12-30 | page | harbour town (built) | `cpf` | andes veragrid | yes | margin within 0.02 % |
| 2026-12-30 | page | harbour town (built) | `se` | andes pandapower veragrid | yes | within 0.00061 % |
| 2026-12-30 | page | harbour town (built) | `opf_series` | sienna pandapower veragrid | yes | 13317.63 $ in pandapower and VeraGrid; Sienna solved no step and is corrected |
| 2026-12-30 | page | harbour town (built) | `export` | matpower pandapower veragrid tensa | yes | opened in pandapower and VeraGrid themselves: same dispatch; cost rows corrected |
| 2026-12-30 | page | IEEE RTS-24 (opened) | `atc` | veragrid | yes | -152.6649 MW: same as a calculation by hand |
| 2026-12-30 | page | IEEE RTS-24 (opened) | `ntc` | veragrid | yes | 385.4522 MW: same as a linear program by hand |
| 2026-12-30 | page | IEEE RTS-24 (opened) | `cascade` | veragrid | yes | the same branches trip in pandapower stage by stage |
| 2026-12-30 | page | IEEE RTS-24 (opened) | `equivalent` | pandapower veragrid | yes | agree within 7e-10; voltages of the kept buses unchanged |
| 2026-12-30 | page | IEEE RTS-24 (opened) | `uc` | sienna veragrid | yes | costs within 0.0026 %; identical units swapped |
| 2026-12-30 | page | IEEE RTS-24 with ratings at 55 % (built) | `ots` | pandapower | yes | 69884.78 to 61163.44 $/h with seven branches open: same as a mixed-integer program by hand |
| 2026-12-30 | page | IEEE RTS-24 (opened) | `reliability` | veragrid | yes | 238.7 h and 30793 MWh a year over eight seeds: exact values are 238.6 and 30773 |
| 2026-12-30 | page | ieee14_full | `emt` | veragrid | yes | fault at bus:9 cleared at 60 ms: 278 s on a busy PC; each phase opens at its own current zero; faulted bus not among the lines drawn first; picked lines forgotten when the results are made larger |
| 2026-12-30 | page | ieee14_full | `unbalanced_fault` | pandapower+veragrid | yes | line to ground at every bus: 11 % apart by the IEC voltage factor as the page says |
| 2026-12-30 | page | ieee14_full | `pflow_3ph` | pandapower+veragrid | yes | one load split 50/30/20 %: agree to 1.3e-6 % |
| 2026-12-30 | page | ieee14_full | `tap_control` | pandapower+veragrid | yes | four taps hold their voltages: identical |
| 2026-12-30 | page | ieee14_full | `sigma` | veragrid | yes | weakest bus 14 |
| 2026-12-30 | page | ieee14_full | `stochastic_pflow` | veragrid | yes | 500 samples of 5 % load spread |
| 2026-12-30 | page | ieee14_full | `line_temperature` | pandapower | yes | hottest line 63.3 C; resistance rises 0.40 % per degree as it should |
| 2026-12-30 | page | ieee14_full | `emt_eig` | veragrid | yes | 215 states and no unstable mode; 26 zero modes counted and explained |
| 2026-12-30 | page | ieee14_full | `harmonics` | veragrid | yes | 20 % fifth harmonic in every load: equal to my own network calculation in every digit |
| 2026-12-30 | page | ieee14_full | `balance` | all | yes | generation less losses equals the load |
| 2026-12-30 | page | ieee14_full | `structure` | pandapower+veragrid | yes | same islands and bridges in both |
| 2026-12-30 | page | ieee14_full | `ringdown` | veragrid | yes | 0.949 Hz at 24.49 % from the simulation; eigenvalues give 0.9487 Hz at 24.46 % |
| 2026-12-30 | page | ieee14_full | `eig` | andes+veragrid | yes | equal to 1e-6; Sienna refuses with the name of the exciter it lacks (ESST3A) and the option to leave it out |
| 2026-12-30 | mcp | whole0 whole1 whole7 whole10 whole11 | `all` | andes+pandapower+veragrid | yes | cpf within 0.0008 pu; relay currents and unbalanced faults differ by the IEC factor and the load current before the fault |
| 2026-12-30 | page | harbour town (built) | `eig` | andes+sienna+veragrid | yes | 1.8436 Hz 14.2 % and 1.8432 Hz 14.8 %; the comparison listed the mode as in one engine only: fixed; VeraGrid refuses the plant control by name after 23 s |
| 2026-12-30 | page | harbour town (built) | `diagnostic` | pandapower | yes | nothing found; the page shows an empty table where it should say so |
| 2026-12-30 | page | harbour town (built) | `pflow_series` | sienna+pandapower+veragrid | yes | 24 steps equal to 1e-7 % |
| 2026-12-30 | page | harbour town (built) | `nodal_capacity` | veragrid | yes | 33 MW at five buses (load less the least of the Dam unit) and 19 MW at bus 6 (rating 12 + load 7): equal to my sums |
| 2026-12-30 | page | harbour town (built) | `investments` | veragrid | yes | none is worth building; losses fall as they should with each line |
| 2026-12-30 | page | harbour town (built) | `candidate_investments` | veragrid | yes | no overload with any branch out |
| 2026-12-30 | page | harbour town (built) | `conductor_choice` | veragrid | yes | 16 choices; the light conductor everywhere is the cheapest |
| 2026-12-30 | page | harbour town (built) | `expansion` | pandapower | yes | nothing to build; flows balance at every bus |
| 2026-12-30 | page | harbour town (built) | `clustering` | veragrid | yes | 4 steps whose weighted mean is the mean of the profile |
| 2026-12-30 | page | harbour town (built) | `protection_sequence` | veragrid | yes | 0.4156 s of relay 3-5 equal to the IEC curve by hand |
| 2026-12-30 | page | harbour town (built) | `equivalent` | pandapower+veragrid | yes | same values in both; voltages of the kept buses unchanged |
| 2026-12-30 | page | harbour town (built) | `contingency_series` | pandapower+veragrid | yes | equal to 1e-14 |
| 2026-12-31 | page | harbour town (built) | `pflow_3ph_series` | pandapower+veragrid | yes | equal to 6e-6 %; the even split gave 0.02 % false unbalance: fixed |
| 2026-12-31 | page | harbour town (built) | `matrices (LODF)` | pandapower+veragrid | yes | same factors; Sienna was still starting when I went on |
| 2026-12-31 | page | harbour town (built) | `opf_aims` | pandapower | yes | five aims; generation = load + losses in each; redispatch took the grid unit's missing plan for 0 MW: fixed |
| 2026-12-31 | mcp | whole8 (synthetic) | `tds with a fault at three buses` | andes+sienna+veragrid | yes | bus angles within 0.011 rad; VeraGrid started a machine that shares its bus from another reactive power: fixed |
| 2026-12-31 | page | harbour town (built) | `opf` | sienna+pandapower+veragrid | yes | costs 55/5/0 typed in; 305 $/h = 3.5*55+22.5*5 by hand in every engine |
| 2026-12-31 | page | harbour town (built) | `uc` | sienna+veragrid | yes | 3116.6 $ in both (difference 5e-12) |
| 2026-12-31 | page | harbour town (built) | `storage_dispatch` | pandapower | yes | 2241.56 $ with six batteries; 3116.6 $ without them = unit commitment |
| 2026-12-31 | page | harbour town (built) | `switching` | pandapower | yes | no branch opened; 305 $/h = OPF |
| 2026-12-31 | page | harbour town (built) | `sddp` | veragrid | yes | 1092 $ with lower bound equal; the energy of the batteries at the start is used up |
| 2026-12-31 | page | harbour town (built) | `atc` | veragrid | yes | 2 MW left on branch:2-4-1 with branch:1-3-1 out: 30 MVA rating less 28 MW by hand |
| 2026-12-31 | page | harbour town (built) | `otc` | veragrid | yes | 37 MW ends at the unit limits (all of the load) |
| 2026-12-31 | page | harbour town (built) | `atc_series and otc_series` | veragrid | yes | lowest capacity 2 MW at the peak step |
| 2026-12-31 | page | harbour town (built) | `emt with a fault` | veragrid | yes | 85 s for 0.1 s of waveforms |
| 2026-12-31 | page | harbour town (built) | `tds with a fault` | andes+sienna | yes | 4.8 % RMS of the swing apart; VeraGrid refuses the REECB1 values (being changed); 1.3e-5 pu to ANDES without the plant |
| 2026-12-31 | page | harbour town (built) | `protection` | pandapower+veragrid | yes | IEC 60909 against the power flow's voltages: currents within 9 %; relay 2-4 trips in one and not in the other; said beside the result |
| 2026-12-31 | page | harbour town (built) | `matrices` | sienna+pandapower+veragrid | yes | equal in all three |
| 2026-12-31 | mcp | whole3 whole4 whole5 (synthetic) | `every analysis` | sienna+veragrid | yes | all complete; largest difference 0.0067 of 33.4 % loading in opf_series |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `pflow` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `dcpf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `eig` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `tds` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `opf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `short_circuit` | veragrid | yes | veragrid: completed |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `matrices` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `cpf` | veragrid | yes | veragrid: nose reached |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `se` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `contingency` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `unbalanced_fault` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `pflow_3ph` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `pflow_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `protection` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `topology` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `equivalent` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `contingency_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `opf_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `pflow_3ph_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `tap_control` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | varied system 0 (12 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `pflow` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `dcpf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `eig` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `tds` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `opf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `short_circuit` | veragrid | yes | veragrid: completed |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `matrices` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `cpf` | veragrid | yes | veragrid: nose reached |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `se` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `contingency` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `unbalanced_fault` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `pflow_3ph` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `pflow_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `protection` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `topology` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `equivalent` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `contingency_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `opf_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `pflow_3ph_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `tap_control` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | varied system 1 (11 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `pflow` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `dcpf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `eig` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `tds` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `opf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `short_circuit` | veragrid | yes | veragrid: completed |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `matrices` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `cpf` | veragrid | yes | veragrid: nose reached |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `se` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `contingency` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `unbalanced_fault` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `pflow_3ph` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `pflow_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `protection` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `topology` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `equivalent` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `contingency_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `opf_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: 3 of 4 steps solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `pflow_3ph_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `tap_control` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `pflow` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `dcpf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `eig` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `tds` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `opf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `short_circuit` | veragrid | yes | veragrid: completed |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `matrices` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `cpf` | veragrid | yes | veragrid: nose reached |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `se` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `contingency` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `unbalanced_fault` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `pflow_3ph` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `pflow_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `protection` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `topology` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `equivalent` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `contingency_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `opf_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `pflow_3ph_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `tap_control` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | varied system 3 (12 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `pflow` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `dcpf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `eig` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `tds` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `opf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `short_circuit` | veragrid | yes | veragrid: completed |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `matrices` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `cpf` | veragrid | yes | veragrid: nose reached |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `se` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `contingency` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `unbalanced_fault` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `pflow_3ph` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `pflow_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `protection` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `topology` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `equivalent` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `contingency_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `opf_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: 3 of 4 steps solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `pflow_3ph_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `tap_control` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `pflow` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `dcpf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `eig` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `tds` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `opf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `short_circuit` | veragrid | yes | veragrid: completed |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `matrices` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `cpf` | veragrid | yes | veragrid: nose reached |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `se` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `contingency` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `unbalanced_fault` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `pflow_3ph` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `pflow_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `protection` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `topology` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `equivalent` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `contingency_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `opf_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: 3 of 4 steps solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `pflow_3ph_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `tap_control` | veragrid | yes | veragrid: 1 of 6 taps are at their last position |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | varied system 5 (13 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `pflow` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `dcpf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `eig` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `tds` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `opf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `short_circuit` | veragrid | yes | veragrid: completed |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `matrices` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `cpf` | veragrid | yes | veragrid: nose reached |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `se` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `contingency` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `unbalanced_fault` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `pflow_3ph` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `pflow_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `protection` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `topology` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `equivalent` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `contingency_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `opf_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: 3 of 4 steps solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `pflow_3ph_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `tap_control` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | varied system 6 (7 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `pflow` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `dcpf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `eig` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `tds` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `opf` | sienna veragrid | no | sienna: REFUSED SiennaError: economic dispatch did not solve: nothing the units can give meets the load of every part of the network within the limits of the un; veragrid: REFUSED ResultsDocError: the optimal power flow did not converge; it has no results table |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `short_circuit` | veragrid | yes | veragrid: completed |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `matrices` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `cpf` | veragrid | yes | veragrid: nose reached |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `se` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `contingency` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `unbalanced_fault` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `pflow_3ph` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `pflow_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: no commitment keeps the limits of the case (unit commitment did not solve); veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `protection` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `topology` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `equivalent` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `contingency_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `opf_series` | sienna veragrid | yes | sienna: 1 of 4 steps have no solution; veragrid: 3 of 4 steps solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `pflow_3ph_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `tap_control` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 7 (14 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `pflow` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `dcpf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `eig` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `tds` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `opf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `short_circuit` | veragrid | yes | veragrid: completed |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `matrices` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `cpf` | veragrid | yes | veragrid: nose reached |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `se` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `contingency` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `unbalanced_fault` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `pflow_3ph` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `pflow_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `protection` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `topology` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `equivalent` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `contingency_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `opf_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: 3 of 4 steps solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `pflow_3ph_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `tap_control` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | varied system 8 (9 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `pflow` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `dcpf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `eig` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `tds` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `opf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `short_circuit` | veragrid | yes | veragrid: completed |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `matrices` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `cpf` | veragrid | yes | veragrid: nose reached |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `se` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `contingency` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `unbalanced_fault` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `pflow_3ph` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `pflow_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `protection` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `topology` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `equivalent` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `contingency_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `opf_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: 3 of 4 steps solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `pflow_3ph_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `tap_control` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `pflow` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `dcpf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `eig` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `tds` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `opf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `short_circuit` | veragrid | yes | veragrid: completed |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `matrices` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `cpf` | veragrid | yes | veragrid: nose reached |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `se` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `contingency` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `unbalanced_fault` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `pflow_3ph` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `pflow_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `protection` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `topology` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `equivalent` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `contingency_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `opf_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: 3 of 4 steps solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `pflow_3ph_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `tap_control` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `pflow` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `dcpf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `eig` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `tds` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `opf` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `short_circuit` | veragrid | yes | veragrid: completed |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `matrices` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `cpf` | veragrid | yes | veragrid: nose reached |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `se` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `contingency` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `unbalanced_fault` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `pflow_3ph` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `pflow_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `protection` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `topology` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `equivalent` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `contingency_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `opf_series` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: 3 of 4 steps solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `pflow_3ph_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `tap_control` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `pflow` | andes pandapower veragrid | yes | andes: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `dcpf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `eig` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `tds` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `opf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `matrices` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=33.400619; veragrid: nose reached |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `contingency` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `pflow_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `uc` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `opf_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: no oscillation from 0.1 to 5 Hz was found |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `pflow` | andes pandapower veragrid | yes | andes: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `dcpf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `eig` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `tds` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `opf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `matrices` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=32.449905; veragrid: nose reached |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `contingency` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `pflow_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `uc` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `opf_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 13 (13 buses, made for the test) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `pflow` | andes pandapower veragrid | yes | andes: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `dcpf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `eig` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `tds` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `opf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `matrices` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=31.687597; veragrid: nose reached |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `contingency` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `pflow_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `uc` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `opf_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `pflow` | andes pandapower veragrid | yes | andes: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `dcpf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `eig` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `tds` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `opf` | pandapower veragrid | no | pandapower: REFUSED ResultsDocError: the optimal power flow did not converge; it has no results table; veragrid: REFUSED ResultsDocError: the optimal power flow did not converge; it has no results table |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `matrices` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=37.470012; veragrid: nose reached |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `contingency` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `pflow_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `uc` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: no dispatch serves the load within the limits: 0.3016 MW are left over |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `opf_series` | pandapower veragrid | yes | pandapower: 2 of 4 steps have no solution; veragrid: 2 of 4 steps solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: 2 of 4 steps solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `opf_aims` | pandapower | yes | pandapower: no dispatch keeps every limit of the case |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `switching` | pandapower | yes | pandapower: no dispatch keeps every limit of the case |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `expansion` | pandapower | yes | pandapower: the load cannot be served within the ratings and the generators' limits, whichever of the candidates are built |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `storage_dispatch` | pandapower | yes | pandapower: no dispatch over the profile keeps every limit of the case |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `pflow` | andes pandapower veragrid | yes | andes: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `dcpf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `eig` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `tds` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `opf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `matrices` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=22.177940; veragrid: nose reached |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `contingency` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `pflow_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `uc` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `opf_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 16 (11 buses, made for the test) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `pflow` | andes pandapower veragrid | yes | andes: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `dcpf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `eig` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `tds` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `opf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `matrices` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=22.388842; veragrid: nose reached |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `contingency` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `pflow_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `uc` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `opf_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `tap_control` | pandapower veragrid | yes | pandapower: 2 of 6 taps are at their last position; veragrid: 2 of 6 taps are at their last position |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 2 (6 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 11 (16 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `pflow` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `eig` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `tds` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `opf` | sienna pandapower veragrid | no | sienna: REFUSED SiennaError: economic dispatch did not solve: nothing the units can give meets the load of every part of the network within the limits of the un; pandapower: REFUSED ResultsDocError: the optimal power flow found no solution: nothing meets the load within the limits of the units, the branches and the volta; veragrid: REFUSED ResultsDocError: the optimal power flow found no solution: nothing meets the load within the limits of the units, the branches and the voltage |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `cpf` | veragrid | yes | veragrid: nose reached |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `se` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 15 (12 buses, made for the test) | `opf_series` | sienna pandapower veragrid | yes | sienna: 2 of 4 steps have no solution; pandapower: 2 of 4 steps have no solution; veragrid: 2 of 4 steps solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `pflow` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `eig` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `tds` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `cpf` | veragrid | yes | veragrid: nose reached |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `se` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 12 (13 buses, made for the test) | `opf_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `pflow` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `eig` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `tds` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `cpf` | veragrid | yes | veragrid: nose reached |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `se` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 14 (7 buses, made for the test) | `opf_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `pflow` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `eig` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `tds` | sienna veragrid | yes | sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `cpf` | veragrid | yes | veragrid: nose reached |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `se` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 17 (17 buses, made for the test) | `opf_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | page | metal works (built) | `dcpf pflow_3ph pflow_series pflow_3ph_series tap_control` | every engine that has it | yes | the engines give the same values |
| 2026-12-31 | page | metal works (built) | `eig` | andes sienna veragrid | yes | equal; Sienna differs in 2 of 12 pairs by the known TGOV1 difference |
| 2026-12-31 | page | metal works (built) | `tds` | andes sienna veragrid | yes | steam unit loses step at 9.58 s in all; VeraGrid within 0.0072 % and Sienna 1.1 % RMS |
| 2026-12-31 | page | metal works (built) | `ring_down` | veragrid | yes | 2.021 2.176 1.929 Hz against eigenvalues 2.019 2.177 1.930 |
| 2026-12-31 | page | metal works (built) | `opf uc opf_series` | sienna pandapower veragrid | differs | Sienna held the export at zero; fixed in f975fef7 and equal since |
| 2026-12-31 | page | metal works (built) | `transfer_capacity optimal_transfer_capacity and both over time` | veragrid | yes | 16 MW and 13 MW worked out by hand |
| 2026-12-31 | page | metal works (built) | `protection` | pandapower veragrid | yes | IEC curve checked by hand at 0.330 s; the currents differ by method |
| 2026-12-31 | page | metal works (built) | `protection_sequence cascade conductor_choice expansion emt emt_eig sddp contingency_series` | engines that have it | yes | answers read; expansion builds nothing as no line is overloaded |
| 2026-12-31 | mcp | whole30 (metal works) | `export to tensa xlsx andes-json psse matpower and back` | all | yes | zero difference in what the format holds |
| 2026-12-31 | mcp | whole31 (metal works with two references) | `every analysis` | andes+pandapower+veragrid | differs | dispatch in VeraGrid and the factors; fixed by one_reference.py |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `pflow` | andes pandapower veragrid | yes | andes: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `dcpf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `eig` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `tds` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `opf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `matrices` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=33.798007; veragrid: nose reached |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `contingency` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `pflow_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `uc` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `opf_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 4 (9 buses, made for the test) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `pflow` | andes pandapower | yes | andes: completed; pandapower: completed |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `dcpf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `eig` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `tds` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `opf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `matrices` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=17.129988; veragrid: nose reached |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `contingency` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `pflow_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `uc` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `opf_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 9 (16 buses, made for the test) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `pflow` | andes pandapower veragrid | yes | andes: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `dcpf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `eig` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `tds` | andes veragrid | yes | andes: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `opf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `matrices` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=51.694536; veragrid: nose reached |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `contingency` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `pflow_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `uc` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `opf_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 10 (6 buses, made for the test) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | page | metal works (built) | `sim` | sienna | yes | both stages cost 8136 $; 292 s with the first compile |
| 2026-12-31 | page | metal works (built) | `opf_series` | sienna pandapower veragrid | yes | 8136 $ in each; largest difference 0.00000013 % |
| 2026-12-31 | page | metal works (built) | `uc` | sienna veragrid | yes | the same plan and cost |
| 2026-12-31 | page | metal works (built) | `contingency` | sienna pandapower veragrid | yes | 6 outages alike within 0.00000026 %; one leaves load without supply |
| 2026-12-31 | page | metal works (built) | `expansion` | veragrid | yes | nothing built as nothing is overloaded |
| 2026-12-31 | page | metal works exported to every format | `export` | all | yes | each file written from the dialog with what it leaves out |
| 2026-12-31 | native | metal works exported to every format | `pflow` | andes pandapower veragrid sienna | yes | each program alone finds the voltages TENSA gives; ANDES reads the .raw on another base and the export now says so |
| 2026-12-31 | page | metal works as PSS/E opened again | `pflow` | andes sienna pandapower veragrid | yes | 5.0567 MW and 15.884 MVAr from the grid in each as in the original |
| 2026-12-31 | page | metal works as PSS/E opened again | `eig` | andes sienna veragrid | yes | the 16 modes of the original; Sienna 0.04 1/s apart on two by its governor and the page says so |
| 2026-12-31 | mcp | whole30 (metal works) | `export to pandapower veragrid sienna tensa-case and back` | all | yes | the same power flow DC flow short circuit and dispatch; modes after Sienna's file 0.013 apart by loads stated as constant power (cured on hub-loads) |
| 2026-12-31 | page | metal works (built) | `topology` | pandapower veragrid | yes | the same values; one branch splits the network as drawn |
| 2026-12-31 | page | metal works (built) | `inputs_analysis` | veragrid | yes | 11 MW against 16 MW and limits -51 to 68 MW as added by hand |
| 2026-12-31 | page | metal works (built) | `transfer_capacity_series` | veragrid | yes | 20 21 22.5 MW: 25 MVA of one transformer less the exchange by hand |
| 2026-12-31 | page | metal works (built) | `optimal_transfer_capacity_series` | veragrid | yes | 17 13.8 9 MW: the units of the area at their lowest by hand |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `pflow` | sienna | no | sienna: REFUSED AndesAppError: Reference buses that are joined share the balance of their network, and this engine solves a network with one. Keep Grid (bus:1)  |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `dcpf` | sienna | no | sienna: REFUSED AndesAppError: Reference buses that are joined share the balance of their network, and this engine solves a network with one. Keep Grid (bus:1)  |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `eig` | sienna | no | sienna: REFUSED AndesAppError: Reference buses that are joined share the balance of their network, and this engine solves a network with one. Keep Grid (bus:1)  |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `tds` | sienna | no | sienna: REFUSED AndesAppError: Reference buses that are joined share the balance of their network, and this engine solves a network with one. Keep Grid (bus:1)  |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `opf` | sienna | yes | sienna: completed |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `matrices` | sienna | yes | sienna: completed |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `contingency` | sienna | no | sienna: REFUSED AndesAppError: Reference buses that are joined share the balance of their network, and this engine solves a network with one. Keep Grid (bus:1)  |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `pflow_series` | sienna | no | sienna: REFUSED AndesAppError: Reference buses that are joined share the balance of their network, and this engine solves a network with one. Keep Grid (bus:1)  |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `uc` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `opf_series` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `opf` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `matrices` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `uc` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `opf_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | page | island (built) | `pflow` | andes+sienna+pandapower+veragrid | yes | all values agree within the tolerances; diesel 1 takes the balance |
| 2026-12-31 | page | island (built) | `dcpf` | sienna+pandapower+veragrid | yes | agree |
| 2026-12-31 | page | island (built) | `pflow_series` | sienna+pandapower+veragrid | yes | agree |
| 2026-12-31 | page | island (built) | `stochastic_pflow` | veragrid | yes |  |
| 2026-12-31 | page | island (built) | `se` | andes+pandapower+veragrid | yes | within 0.0014 % |
| 2026-12-31 | page | island (built) | `inputs_analysis` | veragrid | yes |  |
| 2026-12-31 | page | island (built) | `cpf` | andes+veragrid | yes | 2 of 5 quantities up to 2.6 % apart |
| 2026-12-31 | page | island (built) | `contingency` | sienna+pandapower+veragrid | yes | same values |
| 2026-12-31 | page | island (built) | `contingency_series` | pandapower+veragrid | yes | same values |
| 2026-12-31 | page | island (built) | `hosting_capacity` | veragrid | yes |  |
| 2026-12-31 | page | island (built) | `reliability` | veragrid | yes |  |
| 2026-12-31 | page | island (built) | `short_circuit` | pandapower+veragrid | yes | methods differ: 2.69 kA at most at Hotels 0.4 kV |
| 2026-12-31 | page | island (built) | `tds` | andes+sienna | yes | battery past its limit found; after the set point both run; speeds 0.0037 pu apart because Sienna lacks ESD1 (0.0002 with the battery as constant power) |
| 2026-12-31 | page | island (built) | `eig` | andes+sienna | yes | 2 of 17 pairs apart (ESD1 and TGOV1); 0.594 Hz and 3.279 Hz in both |
| 2026-12-31 | page | island (built) | `pflow_3ph` | pandapower+veragrid | yes | agree to 5e-6 % |
| 2026-12-31 | page | island (built) | `pflow_taps` | pandapower+veragrid | yes | same values |
| 2026-12-31 | page | island (built) | `line_temperature` | pandapower | yes | 49.3 degC on cable A |
| 2026-12-31 | page | island (built) | `overcurrent` | pandapower+veragrid | yes | 7.7 % apart: load current of Hotels 0.067 kA by hand in VeraGrid's |
| 2026-12-31 | page | island (built) | `relay_sequence` | veragrid | yes | cleared at 0.385 s |
| 2026-12-31 | page | island (built) | `equivalent` | pandapower+veragrid | yes | same values |
| 2026-12-31 | page | island (built) | `cascading` | veragrid | yes | the second cable carries it |
| 2026-12-31 | page | island (built) | `investment` | veragrid | yes | none built |
| 2026-12-31 | page | island (built) | `conductor_choice` | veragrid | yes | 550000 $ |
| 2026-12-31 | page | island (built) | `expansion` | pandapower | yes | none needed and proven |
| 2026-12-31 | page | island (built) | `harmonics` | veragrid | yes | 4.1 % at Hotels |
| 2026-12-31 | page | island (built) | `opf` | sienna+pandapower+veragrid | yes | 250.5 $/h in each and by hand (diesels at their minima) |
| 2026-12-31 | page | island (built) | `uc` | sienna+veragrid | yes | same values |
| 2026-12-31 | page | island (built) | `switching` | pandapower | yes | none opened |
| 2026-12-31 | page | island (built) | `storage_dispatch` | pandapower | yes | 5949.6 $ by hand |
| 2026-12-31 | page | island (built) | `opf_series` | sienna+pandapower+veragrid | yes | same values |
| 2026-12-31 | page | island (built) | `sddp` | veragrid | yes | 5856 $ by hand: the stored energy replaces the solar energy |
| 2026-12-31 | page | island (built) | `sim` | sienna | yes | 3376 day ahead and 3378 $ in real time |
| 2026-12-31 | page | island (built) | `transfer_capacity` | veragrid | yes | 4.2 MW by hand; 6.8 with a cable out |
| 2026-12-31 | page | island (built) | `optimal_transfer_capacity` | veragrid | yes | 1.5 MW by hand |
| 2026-12-31 | page | island (built) | `transfer_capacity_series` | veragrid | yes |  |
| 2026-12-31 | page | island (built) | `optimal_transfer_capacity_series` | veragrid | yes | 0.7 MW lowest by hand |
| 2026-12-31 | page | island (built) | `emt` | veragrid | yes | fault at the default times |
| 2026-12-31 | page | island (built) | `emt_eig` | veragrid | yes | no unstable mode |
| 2026-12-31 | http | island (built) | `export and reopen` | nine formats | yes | static results identical; PSS/E and MATPOWER hold no costs or reactances and say so |
| 2026-12-31 | page | hydro and mine (built) | `pflow` | andes pandapower veragrid | yes | all agree within 1e-6 pu |
| 2026-12-31 | page | hydro and mine (built) | `short_circuit` | pandapower veragrid | yes | equal to a calculation by hand for each method |
| 2026-12-31 | page | hydro and mine (built) | `unbalanced_fault` | pandapower veragrid | yes | apart by the method (IEC 60909 or the power flow) and said |
| 2026-12-31 | page | hydro and mine (built) | `eig` | andes sienna | yes | the pairs that differ are explained by the models |
| 2026-12-31 | page | hydro and mine (built) | `eig` | andes veragrid | yes | after the default of TE was put right |
| 2026-12-31 | page | hydro and mine (built) | `tds` | andes sienna veragrid | yes | Sienna and VeraGrid stand equally far from ANDES which runs GENSAL as GENROU |
| 2026-12-31 | page | hydro and mine (built) | `opf` | sienna pandapower veragrid | yes | 379 $/h as by hand |
| 2026-12-31 | page | hydro and mine (built) | `contingency` | pandapower veragrid | yes | same values |
| 2026-12-31 | page | hydro and mine (built) | `cpf` | andes veragrid | yes | margin within 0.006 % |
| 2026-12-31 | page | hydro and mine (built) | `sigma` | veragrid | yes | ran |
| 2026-12-31 | page | hydro and mine (built) | `pflow_3ph` | pandapower veragrid | yes | within 5e-7 % |
| 2026-12-31 | page | hydro and mine (built) | `pflow_series` | pandapower veragrid | yes | same values |
| 2026-12-31 | page | hydro and mine (built) | `pflow_3ph_series` | pandapower veragrid | yes | within 4e-7 % |
| 2026-12-31 | page | hydro and mine (built) | `stochastic_pflow` | veragrid | yes | ran |
| 2026-12-31 | page | hydro and mine (built) | `tap_control` | pandapower veragrid | yes | same values |
| 2026-12-31 | page | hydro and mine (built) | `line_temperature` | pandapower | yes | ran |
| 2026-12-31 | page | hydro and mine (built) | `se` | andes pandapower veragrid | yes | within 0.00033 % |
| 2026-12-31 | page | hydro and mine (built) | `harmonics` | veragrid | yes | ran |
| 2026-12-31 | page | hydro and mine (built) | `matrices` | pandapower veragrid | yes | within tolerance |
| 2026-12-31 | page | hydro and mine (built) | `topology` | pandapower veragrid | yes | same values |
| 2026-12-31 | page | hydro and mine (built) | `diagnostic` | pandapower | yes | ran |
| 2026-12-31 | page | hydro and mine (built) | `inputs_analysis` | veragrid | yes | ran |
| 2026-12-31 | page | hydro and mine (built) | `reliability` | veragrid | yes | ran |
| 2026-12-31 | page | hydro and mine (built) | `contingency_series` | pandapower veragrid | yes | same values |
| 2026-12-31 | page | hydro and mine (built) | `nodal_capacity` | veragrid | yes | ran |
| 2026-12-31 | page | hydro and mine (built) | `investments` | veragrid | yes | ran |
| 2026-12-31 | page | hydro and mine (built) | `candidate_investments` | veragrid | yes | ran |
| 2026-12-31 | page | hydro and mine (built) | `expansion` | pandapower | yes | ran |
| 2026-12-31 | page | hydro and mine (built) | `protection` | pandapower veragrid | yes | apart by the method |
| 2026-12-31 | page | hydro and mine (built) | `protection_sequence` | veragrid | yes | fault cleared at 0.689 s |
| 2026-12-31 | page | hydro and mine (built) | `cascade` | veragrid | yes | ran |
| 2026-12-31 | page | hydro and mine (built) | `equivalent` | pandapower veragrid | yes | within 3e-6 % |
| 2026-12-31 | page | hydro and mine (built) | `clustering` | veragrid | yes | ran |
| 2026-12-31 | page | hydro and mine (built) | `uc` | veragrid | yes | ran |
| 2026-12-31 | page | hydro and mine (built) | `opf_series` | pandapower veragrid | yes | within 2e-6 % |
| 2026-12-31 | page | hydro and mine (built) | `eig` | andes sienna veragrid | yes | differences explained by the models |
| 2026-12-31 | page | hydro and mine (built) | `tds` | sienna veragrid | yes | bus angles within 2.4e-4 rad |
| 2026-12-31 | page | hydro and mine (built) | `uc` | sienna veragrid | yes | 3746.184 $ in both |
| 2026-12-31 | page | hydro and mine (built) | `sim` | sienna | yes | 0.09 MWh not served explained by the hourly mean |
| 2026-12-31 | page | hydro and mine (built) | `emt` | veragrid | yes | hydro machines included |
| 2026-12-31 | page | hydro and mine (built) | `emt_eig` | veragrid | yes | no unstable mode |
| 2026-12-31 | page | hydro and mine (built) | `ring_down` | veragrid | yes | modes at 15.19 and 9.11 rad/s as in the eigenvalues |
| 2026-12-31 | page | hydro and mine (built) | `dcpf` | sienna pandapower veragrid | yes | within tolerance |
| 2026-12-31 | page | hydro and mine (built) | `matrices` | sienna pandapower veragrid | yes | within tolerance |
| 2026-12-31 | page | hydro and mine (built) | `switching` | pandapower | yes | nothing opened; 379 $/h as in the dispatch |
| 2026-12-31 | page | hydro and mine (built) | `opf_aims` | pandapower | yes | least losses 0.323 MW |
| 2026-12-31 | page | hydro and mine (built) | `sddp` | veragrid | yes | gap 0 |
| 2026-12-31 | page | hydro and mine (built) | `storage_dispatch` | pandapower | yes | ran |
| 2026-12-31 | http | hydro and mine (built) | `export and reopen` | nine formats | yes | static results and eigenvalues kept |
| 2026-12-31 | page | hydro and mine (built) | `conductors` | veragrid | yes | ran; capacity checked by hand |
| 2026-12-31 | page | hydro and mine (built) | `atc` | veragrid | yes | ran; capacity checked by hand |
| 2026-12-31 | page | hydro and mine (built) | `otc` | veragrid | yes | ran; capacity checked by hand |
| 2026-12-31 | page | hydro and mine (built) | `atc_series` | veragrid | yes | ran; capacity checked by hand |
| 2026-12-31 | page | hydro and mine (built) | `otc_series` | veragrid | yes | ran; capacity checked by hand |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `pflow` | andes sienna pandapower veragrid | yes | andes: completed; sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `eig` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `tds` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=6.837471; veragrid: nose reached |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `opf_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 30 (5 buses, made for the test) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `pflow` | andes sienna pandapower veragrid | yes | andes: completed; sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `eig` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `tds` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=6.837471; veragrid: nose reached |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `opf_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | varied system 31 (5 buses, made for the test) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | http | GBnetwork (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 2.2e-05@1030 of 2224/2224; veragrid: 2.2e-05@1030 of 2224/2224 |
| 2026-12-31 | http | GBnetwork (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 8.9e-16@139 dA 0@2223 of 2224, missing 0, off 0; pandapower: dV 5.8e-13@1714 dA 7.8e-11@1084 of 2224, missing 0, off 0; veragrid: dV 8.8e-13@1714 dA 9.8e-11@1417 of 2224, missing 0, off 0; sienna: dV 3.1e-07@2194 dA 1.9e-06@2156 of 2224, missing 0, off 0 |
| 2026-12-31 | http | GBreducednetwork (pandapower's own network, opened from its file) | `acopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 6751134.658874289: pandapower: 6829416.777646154 unserved None; veragrid: 6829416.755988469 unserved None |
| 2026-12-31 | http | GBreducednetwork (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 6.7e-05@0 of 29/29; veragrid: 6.7e-05@0 of 29/29 |
| 2026-12-31 | http | GBreducednetwork (pandapower's own network, opened from its file) | `dcopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 6614955.110375057: pandapower: 6703868.265532407 unserved None; veragrid: 6703868.265539854 unserved None |
| 2026-12-31 | http | GBreducednetwork (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 4.4e-16@18 dA 0@28 of 29, missing 0, off 0; pandapower: dV 6.7e-16@18 dA 9.1e-13@7 of 29, missing 0, off 0; veragrid: dV 4.9e-15@23 dA 8.5e-13@22 of 29, missing 0, off 0; sienna: dV 5.5e-14@8 dA 9.9e-12@9 of 29, missing 0, off 0 |
| 2026-12-31 | http | case118 (pandapower's own network, opened from its file) | `acopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 129704.74019994764: pandapower: 129668.85308589973 unserved None; veragrid: 129668.85158774092 unserved None |
| 2026-12-31 | http | case118 (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0.0007@86 of 118/118; veragrid: 0.0007@86 of 118/118 |
| 2026-12-31 | http | case118 (pandapower's own network, opened from its file) | `dcopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 125947.87267940553: pandapower: 125949.60250524455 unserved None; veragrid: 125949.60250518814 unserved None |
| 2026-12-31 | http | case118 (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 5.6e-16@107 dA 0@117 of 118, missing 0, off 0; pandapower: dV 6.7e-16@57 dA 1.7e-13@116 of 118, missing 0, off 0; veragrid: dV 9.5e-11@8 dA 1.1e-08@7 of 118, missing 0, off 0; sienna: dV 9.5e-11@8 dA 1.1e-08@7 of 118, missing 0, off 0 |
| 2026-12-31 | http | case11_iwamoto (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0@10 of 11/11; veragrid: 0@10 of 11/11 |
| 2026-12-31 | http | case11_iwamoto (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run no: andes: NO The power flow did not converge after 26 iterations. More iterations, another method or a case with less load may have a solution.; pandapower: NO The newton power flow did not converge; no previous solution is returned.; veragrid: NO The power flow did not converge after 25 iterations. More iterations, another method or a case with less load may have a solution.; sienna: NO The power flow did not converge. More iterations, another method or a case with less load may have a solution. |
| 2026-12-31 | http | case1354pegase (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 1.1e-13@1340 of 1354/1354; veragrid: 1e-12@1265 of 1354/1354 |
| 2026-12-31 | http | case1354pegase (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 6.7e-16@1336 dA 0@1353 of 1354, missing 0, off 0; pandapower: dV 1.3e-13@656 dA 4.2e-12@1316 of 1354, missing 0, off 0; veragrid: dV 1.6e-13@1143 dA 3.1e-12@1088 of 1354, missing 0, off 0; sienna: dV 6.9e-11@676 dA 5.9e-09@1089 of 1354, missing 0, off 0 |
| 2026-12-31 | http | case14 (pandapower's own network, opened from its file) | `acopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 8081.526613828865: pandapower: 8081.526392989428 unserved None; veragrid: 8081.5262575300385 unserved None |
| 2026-12-31 | http | case14 (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0@13 of 14/14; veragrid: 0@13 of 14/14 |
| 2026-12-31 | http | case14 (pandapower's own network, opened from its file) | `dcopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 7642.593734939243: pandapower: 7642.593734939238 unserved None; veragrid: 7642.593734910983 unserved None |
| 2026-12-31 | http | case14 (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 4.4e-16@10 dA 0@13 of 14, missing 0, off 0; pandapower: dV 1.1e-15@9 dA 0@13 of 14, missing 0, off 0; veragrid: dV 5.7e-09@8 dA 5.1e-07@5 of 14, missing 0, off 0; sienna: dV 6.2e-12@3 dA 3.8e-10@11 of 14, missing 0, off 0 |
| 2026-12-31 | http | case145 (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0.00022@51 of 145/145; veragrid: 0.00022@52 of 145/145 |
| 2026-12-31 | http | case145 (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 8.9e-16@103 dA 0@144 of 145, missing 0, off 0; pandapower: dV 3.6e-15@43 dA 4.8e-13@43 of 145, missing 0, off 0; veragrid: dV 4.1e-10@67 dA 1.2e-08@67 of 145, missing 0, off 0; sienna: dV 4.4e-11@41 dA 1.9e-09@98 of 145, missing 0, off 0 |
| 2026-12-31 | http | case24_ieee_rts (pandapower's own network, opened from its file) | `acopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 63425.29869589082: pandapower: 63403.88677625034 unserved None; veragrid: 63403.88110648111 unserved None |
| 2026-12-31 | http | case24_ieee_rts (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0@23 of 24/24; veragrid: 0@23 of 24/24 |
| 2026-12-31 | http | case24_ieee_rts (pandapower's own network, opened from its file) | `dcopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 61001.240312171445: pandapower: 61001.240312171365 unserved None; veragrid: 61001.24031218229 unserved None |
| 2026-12-31 | http | case24_ieee_rts (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 4.4e-16@18 dA 0@23 of 24, missing 0, off 0; pandapower: dV 4.4e-16@22 dA 5.7e-14@21 of 24, missing 0, off 0; veragrid: dV 4.4e-13@2 dA 2.9e-11@2 of 24, missing 0, off 0; sienna: dV 1.6e-14@8 dA 2.8e-13@7 of 24, missing 0, off 0 |
| 2026-12-31 | http | case30 (pandapower's own network, opened from its file) | `acopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 578.4862507022582: pandapower: 576.8923361980304 unserved None; veragrid: 576.892336849778 unserved None |
| 2026-12-31 | http | case30 (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0@29 of 30/30; veragrid: 0@29 of 30/30 |
| 2026-12-31 | http | case30 (pandapower's own network, opened from its file) | `dcopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 565.205966399922: pandapower: 565.2059663999221 unserved None; veragrid: 565.2059664002735 unserved None |
| 2026-12-31 | http | case30 (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 5.6e-16@18 dA 0@29 of 30, missing 0, off 0; pandapower: dV 1.7e-15@18 dA 8.5e-14@19 of 30, missing 0, off 0; veragrid: dV 8.8e-11@7 dA 1.1e-08@18 of 30, missing 0, off 0; sienna: dV 8.9e-12@7 dA 6.3e-10@21 of 30, missing 0, off 0 |
| 2026-12-31 | http | case300 (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0.011@136 of 300/300; veragrid: 0.011@136 of 300/300 |
| 2026-12-31 | http | case300 (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 5.6e-16@297 dA 0@299 of 300, missing 0, off 0; pandapower: dV 3.6e-14@281 dA 9e-12@217 of 300, missing 0, off 0; veragrid: dV 5.3e-11@281 dA 5.9e-09@281 of 300, missing 0, off 0; sienna: dV 4.8e-11@281 dA 5.4e-09@281 of 300, missing 0, off 0 |
| 2026-12-31 | http | case33bw (pandapower's own network, opened from its file) | `acopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 78.35354252887534: pandapower: 78.35354252911395 unserved None; veragrid: 78.35354252912485 unserved None |
| 2026-12-31 | http | case33bw (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0@32 of 33/33; veragrid: 0@32 of 33/33 |
| 2026-12-31 | http | case33bw (pandapower's own network, opened from its file) | `dcopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 74.30000000000008: pandapower: 74.30000000000052 unserved None; veragrid: 74.30000000000034 unserved None |
| 2026-12-31 | http | case33bw (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 5.6e-16@31 dA 0@32 of 33, missing 0, off 0; pandapower: dV 0@32 dA 0@32 of 33, missing 0, off 0; veragrid: dV 1.1e-09@32 dA 1.3e-07@17 of 33, missing 0, off 0; sienna: dV 3.2e-09@32 dA 1.3e-07@32 of 33, missing 0, off 0 |
| 2026-12-31 | http | case39 (pandapower's own network, opened from its file) | `acopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 41872.3025735884: pandapower: 41864.17759681227 unserved None; veragrid: 41864.17779159358 unserved None |
| 2026-12-31 | http | case39 (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 2.8e-14@38 of 39/39; veragrid: 8.5e-14@38 of 39/39 |
| 2026-12-31 | http | case39 (pandapower's own network, opened from its file) | `dcopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 41263.940785926636: pandapower: 41263.940785926665 unserved None; veragrid: 41263.94078583165 unserved None |
| 2026-12-31 | http | case39 (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 4.4e-16@25 dA 0@38 of 39, missing 0, off 0; pandapower: dV 3.2e-15@7 dA 1.1e-13@38 of 39, missing 0, off 0; veragrid: dV 7e-11@19 dA 8.2e-09@19 of 39, missing 0, off 0; sienna: dV 7e-11@19 dA 8.3e-09@19 of 39, missing 0, off 0 |
| 2026-12-31 | http | case4gs (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0@3 of 4/4; veragrid: 0@3 of 4/4 |
| 2026-12-31 | http | case4gs (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 4.4e-16@1 dA 0@3 of 4, missing 0, off 0; pandapower: dV 0@3 dA 0@3 of 4, missing 0, off 0; veragrid: dV 2.2e-11@2 dA 1.1e-09@2 of 4, missing 0, off 0; sienna: dV 1e-11@2 dA 2.3e-10@3 of 4, missing 0, off 0 |
| 2026-12-31 | http | case5 (pandapower's own network, opened from its file) | `acopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run no: pandapower: 17551.891852267778 unserved None; veragrid: 17551.89092100658 unserved None |
| 2026-12-31 | http | case5 (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0@4 of 5/5; veragrid: 0@4 of 5/5 |
| 2026-12-31 | http | case5 (pandapower's own network, opened from its file) | `dcopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 17479.896925616486: pandapower: 17479.89692636472 unserved None; veragrid: 17479.89692538093 unserved None |
| 2026-12-31 | http | case5 (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 4.4e-16@4 dA 0@4 of 5, missing 0, off 0; pandapower: dV 2.2e-16@4 dA 0@4 of 5, missing 0, off 0; veragrid: dV 5.4e-13@1 dA 1.8e-11@1 of 5, missing 0, off 0; sienna: dV 7.8e-16@1 dA 2.8e-14@4 of 5, missing 0, off 0 |
| 2026-12-31 | http | case57 (pandapower's own network, opened from its file) | `acopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run no: pandapower: NO the optimal power flow found no solution: nothing meets the load within the limits of the units, the branches and the voltages, or the solver stopped before it got there; veragrid: NO the optimal power flow found no solution: nothing meets the load within the limits of the units, the branches and the voltages, or the solver stopped before it got there |
| 2026-12-31 | http | case57 (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0@56 of 57/57; veragrid: 1.4e-13@32 of 57/57 |
| 2026-12-31 | http | case57 (pandapower's own network, opened from its file) | `dcopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 41006.73530366288: pandapower: 41006.73530366287 unserved None; veragrid: 41006.73530366719 unserved None |
| 2026-12-31 | http | case57 (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 5.6e-16@14 dA 0@56 of 57, missing 0, off 0; pandapower: dV 2.3e-15@32 dA 8.5e-14@31 of 57, missing 0, off 0; veragrid: dV 4.7e-08@30 dA 3.2e-06@30 of 57, missing 0, off 0; sienna: dV 3.1e-09@30 dA 1.8e-07@30 of 57, missing 0, off 0 |
| 2026-12-31 | http | case6ww (pandapower's own network, opened from its file) | `acopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 3134.3487331840633: pandapower: 3143.9746100963944 unserved None; veragrid: 3143.9745294318354 unserved None |
| 2026-12-31 | http | case6ww (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0@5 of 6/6; veragrid: 0@5 of 6/6 |
| 2026-12-31 | http | case6ww (pandapower's own network, opened from its file) | `dcopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 3046.4125116812697: pandapower: 3046.4125116812697 unserved None; veragrid: 3046.4125116565465 unserved None |
| 2026-12-31 | http | case6ww (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 4.4e-16@5 dA 0@5 of 6, missing 0, off 0; pandapower: dV 2.2e-16@5 dA 0@5 of 6, missing 0, off 0; veragrid: dV 2e-11@4 dA 1.9e-09@2 of 6, missing 0, off 0; sienna: dV 4.4e-16@2 dA 1.4e-13@5 of 6, missing 0, off 0 |
| 2026-12-31 | http | case89pegase (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0@88 of 89/89; veragrid: 3.1e-13@29 of 89/89 |
| 2026-12-31 | http | case89pegase (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 5.6e-16@0 dA 0@88 of 89, missing 0, off 0; pandapower: dV 6.6e-14@7 dA 8.5e-13@83 of 89, missing 0, off 0; veragrid: dV 4.4e-11@79 dA 4.1e-10@79 of 89, missing 0, off 0; sienna: dV 1.9e-10@34 dA 7.8e-10@49 of 89, missing 0, off 0 |
| 2026-12-31 | http | case9 (pandapower's own network, opened from its file) | `acopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 5311.911844174669: pandapower: 5296.686523629814 unserved None; veragrid: 5296.686204005957 unserved None |
| 2026-12-31 | http | case9 (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0@8 of 9/9; veragrid: 0@8 of 9/9 |
| 2026-12-31 | http | case9 (pandapower's own network, opened from its file) | `dcopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 5216.026607747272: pandapower: 5216.026607747272 unserved None; veragrid: 5216.026607749991 unserved None |
| 2026-12-31 | http | case9 (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 4.4e-16@8 dA 0@8 of 9, missing 0, off 0; pandapower: dV 5.6e-16@6 dA 0@8 of 9, missing 0, off 0; veragrid: dV 5.3e-08@8 dA 2.5e-06@8 of 9, missing 0, off 0; sienna: dV 3.6e-11@8 dA 1.2e-09@8 of 9, missing 0, off 0 |
| 2026-12-31 | http | case_illinois200 (pandapower's own network, opened from its file) | `acopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run no: pandapower: NO the optimal power flow found no solution: nothing meets the load within the limits of the units, the branches and the voltages, or the solver stopped before it got there; veragrid: NO the optimal power flow found no solution: nothing meets the load within the limits of the units, the branches and the voltages, or the solver stopped before it got there |
| 2026-12-31 | http | case_illinois200 (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 1.1e-13@198 of 200/200; veragrid: 3.7e-13@192 of 200/200 |
| 2026-12-31 | http | case_illinois200 (pandapower's own network, opened from its file) | `dcopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 36303.64503451556: pandapower: 36303.64503451576 unserved None; veragrid: 36303.64503440028 unserved None |
| 2026-12-31 | http | case_illinois200 (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 5.6e-16@131 dA 0@199 of 200, missing 0, off 0; pandapower: dV 9.3e-15@18 dA 9.7e-13@37 of 200, missing 0, off 0; veragrid: dV 3.4e-08@99 dA 2.1e-06@126 of 200, missing 0, off 0; sienna: dV 3.4e-11@147 dA 9.1e-10@147 of 200, missing 0, off 0 |
| 2026-12-31 | http | cigre_network_hv (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0@12 of 13/13; veragrid: 5.7e-14@12 of 13/13 |
| 2026-12-31 | http | cigre_network_lv (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0@43 of 41/44; veragrid: 1.7e-13@41 of 41/44 |
| 2026-12-31 | http | cigre_network_lv (pandapower's own network, opened from its file) | `sc` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0@43 of 41/44; veragrid: 1.4@2 of 41/44 |
| 2026-12-31 | http | cigre_network_mv (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0@14 of 15/15; veragrid: 2.8e-14@10 of 15/15 |
| 2026-12-31 | http | cigre_network_mv (pandapower's own network, opened from its file) | `sc` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 3.6e-15@12 of 15/15; veragrid: 0.79@0 of 15/15 |
| 2026-12-31 | http | create_cigre_network_hv (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 4.4e-16@7 dA 0@12 of 13, missing 0, off 0; pandapower: dV 1e-14@5 dA 2.7e-12@12 of 13, missing 0, off 0; veragrid: dV 2.4e-14@6 dA 5.9e-12@6 of 13, missing 0, off 0; sienna: dV 5.1e-10@5 dA 7.5e-09@12 of 13, missing 0, off 0 |
| 2026-12-31 | http | create_cigre_network_lv (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 5.6e-16@33 dA 0@43 of 41, missing 3, off 0; pandapower: dV 0@43 dA 0@43 of 41, missing 3, off 0; veragrid: dV 8.1e-10@36 dA 5.4e-08@36 of 41, missing 3, off 0; sienna: dV 4.4e-09@36 dA 8e-08@36 of 41, missing 3, off 0 |
| 2026-12-31 | http | create_cigre_network_mv (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 1e-12@6 dA 2.8e-11@11 of 15, missing 0, off 0; pandapower: dV 5.6e-15@6 dA 1.7e-13@11 of 15, missing 0, off 0; veragrid: dV 1.3e-14@10 dA 1.7e-13@6 of 15, missing 0, off 0; sienna: dV 2.3e-12@7 dA 5.3e-10@6 of 15, missing 0, off 0 |
| 2026-12-31 | http | create_dickert_lv_network (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 5.6e-16@1 dA 0@2 of 3, missing 0, off 0; pandapower: dV 6.9e-14@1 dA 6.7e-12@2 of 3, missing 0, off 0; veragrid: dV 5.5e-12@2 dA 3.5e-10@2 of 3, missing 0, off 0; sienna: dV 9.4e-12@2 dA 2.9e-10@1 of 3, missing 0, off 0 |
| 2026-12-31 | http | create_kerber_landnetz_freileitung_1 (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 4.4e-16@8 dA 0@14 of 15, missing 0, off 0; pandapower: dV 4e-15@12 dA 1.1e-13@12 of 15, missing 0, off 0; veragrid: dV 2.3e-11@14 dA 1.6e-09@14 of 15, missing 0, off 0; sienna: dV 4e-11@14 dA 8.3e-10@14 of 15, missing 0, off 0 |
| 2026-12-31 | http | create_kerber_vorstadtnetz_kabel_1 (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 5.6e-16@283 dA 2.8e-14@259 of 294, missing 0, off 0; pandapower: dV 2.2e-14@27 dA 5.7e-13@160 of 294, missing 0, off 0; veragrid: dV 2.9e-08@285 dA 1.3e-06@285 of 294, missing 0, off 0; sienna: dV 3.8e-10@284 dA 7.2e-09@278 of 294, missing 0, off 0 |
| 2026-12-31 | http | create_synthetic_voltage_control_lv_network (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 5.6e-16@3 dA 2.8e-14@18 of 26, missing 0, off 0; pandapower: dV 3.6e-15@11 dA 2.6e-13@22 of 26, missing 0, off 0; veragrid: dV 1.2e-07@11 dA 4.2e-06@11 of 26, missing 0, off 0; sienna: dV 7.5e-12@18 dA 2.9e-10@25 of 26, missing 0, off 0 |
| 2026-12-31 | http | dickert_lv_network (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0.0056@1 of 3/3; veragrid: 0.0056@1 of 3/3 |
| 2026-12-31 | http | example_multivoltage (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0.0032@49 of 27/57; veragrid: 0.0032@56 of 27/57 |
| 2026-12-31 | http | example_multivoltage (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 1e-09@54 dA 6.2e-08@56 of 27, missing 30, off 0; pandapower: dV 7.8e-11@54 dA 4.9e-09@56 of 27, missing 30, off 0; veragrid: dV 6.7e-10@54 dA 4.2e-08@56 of 27, missing 30, off 0; sienna: dV 1e-09@54 dA 6.2e-08@56 of 27, missing 30, off 0 |
| 2026-12-31 | http | example_simple (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0.002@6 of 5/7; veragrid: 0.002@6 of 5/7 |
| 2026-12-31 | http | example_simple (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 1.4e-12@5 dA 2.2e-11@3 of 5, missing 2, off 0; pandapower: dV 4.4e-16@6 dA 0@6 of 5, missing 2, off 0; veragrid: dV 2.4e-12@6 dA 2.1e-09@5 of 5, missing 2, off 0; sienna: dV 5.3e-15@6 dA 2.6e-12@5 of 5, missing 2, off 0 |
| 2026-12-31 | http | four_loads_with_branches_out (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0.0026@9 of 10/10; veragrid: 0.0026@9 of 10/10 |
| 2026-12-31 | http | four_loads_with_branches_out (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 4.4e-16@5 dA 0@9 of 10, missing 0, off 0; pandapower: dV 2.9e-15@9 dA 5.7e-14@9 of 10, missing 0, off 0; veragrid: dV 8.3e-14@1 dA 1.6e-10@9 of 10, missing 0, off 0; sienna: dV 5.4e-12@9 dA 9.6e-11@1 of 10, missing 0, off 0 |
| 2026-12-31 | http | iceland (pandapower's own network, opened from its file) | `acopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run no: pandapower: 7189.8693656549085 unserved None; veragrid: 7189.8690090936525 unserved None |
| 2026-12-31 | http | iceland (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 3.8e-12@37 of 189/189; veragrid: 9.1e-13@186 of 189/189 |
| 2026-12-31 | http | iceland (pandapower's own network, opened from its file) | `dcopf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run 6713.426882573318: pandapower: 6713.426882573158 unserved None; veragrid: 6713.426893704084 unserved None |
| 2026-12-31 | http | iceland (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 5.6e-16@89 dA 0@188 of 189, missing 0, off 0; pandapower: dV 1.3e-12@183 dA 3.4e-11@185 of 189, missing 0, off 0; veragrid: dV 1.4e-09@62 dA 1.3e-07@62 of 189, missing 0, off 0; sienna: dV 1e-06@177 dA 9e-06@175 of 189, missing 0, off 0 |
| 2026-12-31 | http | ieee_european_lv_asymmetric (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0.36@639 of 907/907; veragrid: 0.36@639 of 907/907 |
| 2026-12-31 | http | ieee_european_lv_asymmetric (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 4.4e-16@906 dA 0@906 of 907, missing 0, off 0; pandapower: dV 2.4e-12@566 dA 1.3e-10@290 of 907, missing 0, off 0; veragrid: dV 1.2e-07@562 dA 1.4e-06@562 of 907, missing 0, off 0; sienna: dV 4.1e-07@639 dA 3e-06@1 of 907, missing 0, off 0 |
| 2026-12-31 | http | ieee_european_lv_asymmetric (pandapower's own network, opened from its file) | `sc` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 5.4e-12@111 of 907/907; veragrid: 26@0 of 907/907 |
| 2026-12-31 | http | kerber_landnetz_freileitung_1 (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0.0026@6 of 15/15; veragrid: 0.0026@6 of 15/15 |
| 2026-12-31 | http | kerber_vorstadtnetz_kabel_1 (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0.0021@123 of 294/294; veragrid: 0.0021@123 of 294/294 |
| 2026-12-31 | http | mv_oberrhein (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0.0036@174 of 179/179; veragrid: 0.0036@79 of 179/179 |
| 2026-12-31 | http | mv_oberrhein (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 7e-11@159 dA 2.4e-09@159 of 179, missing 0, off 0; pandapower: dV 1.3e-13@147 dA 5.6e-12@200 of 179, missing 0, off 0; veragrid: dV 1.5e-09@190 dA 3.8e-08@190 of 179, missing 0, off 0; sienna: dV 1.5e-09@290 dA 2e-07@155 of 179, missing 0, off 0 |
| 2026-12-31 | http | panda_four_load_branch (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0.0026@5 of 6/6; veragrid: 0.0026@5 of 6/6 |
| 2026-12-31 | http | panda_four_load_branch (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 5.6e-16@3 dA 0@5 of 6, missing 0, off 0; pandapower: dV 7.8e-16@3 dA 5.7e-14@4 of 6, missing 0, off 0; veragrid: dV 1.9e-13@5 dA 9.2e-11@5 of 6, missing 0, off 0; sienna: dV 2.9e-12@5 dA 5.8e-11@1 of 6, missing 0, off 0 |
| 2026-12-31 | http | simple_four_bus_system (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0.0026@2 of 4/4; veragrid: 0.0026@2 of 4/4 |
| 2026-12-31 | http | simple_four_bus_system (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 3.3e-16@3 dA 2.8e-14@2 of 4, missing 0, off 0; pandapower: dV 9.5e-14@3 dA 3.4e-12@3 of 4, missing 0, off 0; veragrid: dV 4e-09@3 dA 1.8e-07@3 of 4, missing 0, off 0; sienna: dV 1.8e-08@3 dA 5.6e-07@3 of 4, missing 0, off 0 |
| 2026-12-31 | http | simple_mv_open_ring_net (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0.0019@5 of 7/7; veragrid: 0.0019@6 of 7/7 |
| 2026-12-31 | http | simple_mv_open_ring_net (pandapower's own network, opened from its file) | `pflow` | andes pandapower veragrid sienna | yes | largest difference from pandapower's own answer, own run True: andes: dV 4.2e-13@5 dA 2.3e-12@4 of 7, missing 0, off 0; pandapower: dV 3e-15@5 dA 1.7e-13@5 of 7, missing 0, off 0; veragrid: dV 1.8e-14@4 dA 9.4e-13@4 of 7, missing 0, off 0; sienna: dV 3.2e-11@4 dA 6.3e-11@4 of 7, missing 0, off 0 |
| 2026-12-31 | http | synthetic_voltage_control_lv_network (pandapower's own network, opened from its file) | `dcpf` | pandapower veragrid | yes | largest difference from pandapower's own answer, own run ok: pandapower: 0.0043@19 of 26/26; veragrid: 0.0043@3 of 26/26 |
| 2026-12-31 | mcp | harbour-full | `pflow` | andes sienna pandapower veragrid | yes | andes: completed; sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | harbour-full | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | harbour-full | `eig` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | harbour-full | `tds` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | harbour-full | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | harbour-full | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | harbour-full | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | harbour-full | `cpf` | andes veragrid | yes | andes: Nose point at lambda=4.915488; veragrid: nose reached |
| 2026-12-31 | mcp | harbour-full | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | harbour-full | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | harbour-full | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | harbour-full | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | harbour-full | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `opf_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | harbour-full | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | harbour-full | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | harbour-full | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | harbour-full | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | harbour-full | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | harbour-full | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | ieee14_full | `pflow` | andes sienna | yes | andes: completed; sienna: completed |
| 2026-12-31 | mcp | ieee14_full | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | ieee14_full | `eig` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | ieee14_full | `tds` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | ieee14_full | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | ieee14_full | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | ieee14_full | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | ieee14_full | `cpf` | andes veragrid | yes | andes: Nose point at lambda=2.943249; veragrid: nose reached |
| 2026-12-31 | mcp | ieee14_full | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | ieee14_full | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `optimal_transfer_capacity` | veragrid | yes | veragrid: no dispatch serves the load within the limits: 25 MW are left over |
| 2026-12-31 | mcp | ieee14_full | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | ieee14_full | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | ieee14_full | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | ieee14_full | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `opf_series` | sienna pandapower veragrid | yes | sienna: no step has a solution (economic dispatch did not solve); pandapower: no step has a solution: Optimal Power Flow did not converge!; veragrid: 0 of 4 steps solved |
| 2026-12-31 | mcp | ieee14_full | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: 0 of 4 steps solved |
| 2026-12-31 | mcp | ieee14_full | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | ieee14_full | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `candidate_investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | ieee14_full | `opf_aims` | pandapower | yes | pandapower: no dispatch keeps every limit of the case |
| 2026-12-31 | mcp | ieee14_full | `switching` | pandapower | yes | pandapower: no dispatch keeps every limit of the case |
| 2026-12-31 | mcp | ieee14_full | `expansion` | pandapower | yes | pandapower: the load cannot be served within the ratings and the generators' limits, whichever of the candidates are built |
| 2026-12-31 | mcp | ieee14_full | `storage_dispatch` | pandapower | yes | pandapower: no dispatch over the profile keeps every limit of the case |
| 2026-12-31 | mcp | ieee39_full | `eig` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | ieee39_full | `tds` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | ieee39_full | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | ieee39_full | `opf_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | ieee39_full | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | ieee39_full | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | kundur_full | `pflow` | andes sienna pandapower veragrid | yes | andes: completed; sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | kundur_full | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | kundur_full | `eig` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | kundur_full | `tds` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | kundur_full | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | kundur_full | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | kundur_full | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | kundur_full | `cpf` | andes veragrid | yes | andes: Nose point at lambda=0.235570; veragrid: nose reached |
| 2026-12-31 | mcp | kundur_full | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | kundur_full | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `optimal_transfer_capacity` | veragrid | yes | veragrid: no dispatch serves the load within the limits: 1380 MW are left over |
| 2026-12-31 | mcp | kundur_full | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `cascade` | veragrid | yes | veragrid: the power flow after stage 1 has no solution, so the cascade cannot be followed further: its mismatch stays at 5.62 pu |
| 2026-12-31 | mcp | kundur_full | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | kundur_full | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | kundur_full | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `opf_series` | sienna pandapower veragrid | yes | sienna: no step has a solution (economic dispatch did not solve); pandapower: no step has a solution: Optimal Power Flow did not converge!; veragrid: 0 of 4 steps solved |
| 2026-12-31 | mcp | kundur_full | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: 0 of 4 steps solved |
| 2026-12-31 | mcp | kundur_full | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | kundur_full | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `protection_sequence` | veragrid | yes | veragrid: VeraGrid could not solve the network after a breaker opened: The post-switch power flow did not converge: Did not converge, even after retry! Error 4.6075e+00 <1e-06 |
| 2026-12-31 | mcp | kundur_full | `candidate_investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | kundur_full | `opf_aims` | pandapower | yes | pandapower: no dispatch keeps every limit of the case |
| 2026-12-31 | mcp | kundur_full | `switching` | pandapower | yes | pandapower: no dispatch keeps every limit of the case |
| 2026-12-31 | mcp | kundur_full | `expansion` | pandapower | yes | pandapower: the load cannot be served within the ratings and the generators' limits, whichever of the candidates are built |
| 2026-12-31 | mcp | kundur_full | `storage_dispatch` | pandapower | yes | pandapower: no dispatch over the profile keeps every limit of the case |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `pflow` | andes | yes | andes: completed |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `eig` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `tds` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=0.238284; veragrid: nose reached |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `pflow_series` | sienna pandapower | yes | sienna: solved; pandapower: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `pflow` | andes | yes | andes: completed |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `cpf` | andes veragrid | yes | andes: Nose point at lambda=0.474923; veragrid: nose reached |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `cascade` | veragrid | yes | veragrid: the power flow after stage 1 has no solution, so the cascade cannot be followed further: its mismatch stays at 0.734 pu |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `opf_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `candidate_investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | pglib_opf_case24_ieee_rts | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | rural-feeder | `pflow` | andes sienna pandapower veragrid | yes | andes: completed; sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | rural-feeder | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | rural-feeder | `eig` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | rural-feeder | `tds` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | rural-feeder | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | rural-feeder | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | rural-feeder | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | rural-feeder | `cpf` | andes veragrid | yes | andes: Nose point at lambda=2.789605; veragrid: nose reached |
| 2026-12-31 | mcp | rural-feeder | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | rural-feeder | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | rural-feeder | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | rural-feeder | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | rural-feeder | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `opf_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | rural-feeder | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | rural-feeder | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | rural-feeder | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | rural-feeder | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | rural-feeder | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | rural-feeder | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `pflow` | andes sienna | yes | andes: completed; sienna: completed |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `eig` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `tds` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=32.449921; veragrid: nose reached |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `opf_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole13 (13 buses, made for the test) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `pflow` | andes sienna | yes | andes: completed; sienna: completed |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `eig` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `tds` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=37.470024; veragrid: nose reached |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `opf_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole15 (12 buses, made for the test) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `pflow` | andes sienna pandapower veragrid | yes | andes: completed; sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `eig` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `tds` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=6.837472; veragrid: nose reached |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `opf_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole30 (5 buses, made for the test) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `pflow` | andes sienna pandapower veragrid | yes | andes: completed; sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `eig` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `tds` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=6.837472; veragrid: nose reached |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `opf_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole31 (5 buses, made for the test) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `pflow` | andes sienna | yes | andes: completed; sienna: completed |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `eig` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `tds` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=32.613338; veragrid: nose reached |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `opf_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole7 (14 buses, made for the test) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `pflow` | andes sienna | yes | andes: completed; sienna: completed |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `eig` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `tds` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=15.910842; veragrid: nose reached |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `opf_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | whole8 (9 buses, made for the test) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | WSCC 9 (opened) | `pflow` | andes sienna pandapower veragrid | yes | andes: completed; sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | WSCC 9 (opened) | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | WSCC 9 (opened) | `eig` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | WSCC 9 (opened) | `tds` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | WSCC 9 (opened) | `opf` | sienna pandapower veragrid | no | sienna: REFUSED SiennaError: A part of the network cannot carry its loads: the loads joined to gen:1-1, gen:2-1, gen:3-1 draw 315 MW and they give 63 MW at most together. Raise a limit, put a unit in ; pandapower: REFUSED ResultsDocError: A part of the network cannot carry its loads: the loads joined to gen:1-1, gen:2-1, gen:3-1 draw 315 MW and they give 63 MW at most together. Raise a limit, put a ; veragrid: REFUSED ResultsDocError: A part of the network cannot carry its loads: the loads joined to gen:1-1, gen:2-1, gen:3-1 draw 315 MW and they give 63 MW at most together. Raise a limit, put a un |
| 2026-12-31 | mcp | WSCC 9 (opened) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | WSCC 9 (opened) | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | WSCC 9 (opened) | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | WSCC 9 (opened) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | WSCC 9 (opened) | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | WSCC 9 (opened) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | WSCC 9 (opened) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | WSCC 9 (opened) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | WSCC 9 (opened) | `optimal_transfer_capacity` | veragrid | yes | veragrid: no dispatch serves the load within the limits: 161.5 MW are left over |
| 2026-12-31 | mcp | WSCC 9 (opened) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | WSCC 9 (opened) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | WSCC 9 (opened) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | WSCC 9 (opened) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | WSCC 9 (opened) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | WSCC 9 (opened) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | WSCC 9 (opened) | `opf_series` | sienna pandapower veragrid | yes | sienna: no step has a solution (economic dispatch did not solve); pandapower: no step has a solution: Optimal Power Flow did not converge!; veragrid: 0 of 4 steps solved |
| 2026-12-31 | mcp | WSCC 9 (opened) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | WSCC 9 (opened) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: 0 of 4 steps solved |
| 2026-12-31 | mcp | WSCC 9 (opened) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | WSCC 9 (opened) | `candidate_investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | WSCC 9 (opened) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | WSCC 9 (opened) | `switching` | pandapower | yes | pandapower: no dispatch keeps every limit of the case |
| 2026-12-31 | mcp | WSCC 9 (opened) | `expansion` | pandapower | yes | pandapower: the load cannot be served within the ratings and the generators' limits, whichever of the candidates are built |
| 2026-12-31 | mcp | WSCC 9 (opened) | `storage_dispatch` | pandapower | yes | pandapower: no dispatch over the profile keeps every limit of the case |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `transfer_capacity` | veragrid | no | veragrid: REFUSED ElementValidationError: no branch in service joins area 1 to area 6; the exchange is what such branches carry |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `optimal_transfer_capacity` | veragrid | no | veragrid: REFUSED ElementValidationError: no branch in service joins area 1 to area 6; the exchange is what such branches carry |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `cascade` | veragrid | yes | veragrid: nothing is overloaded any more |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `opf_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `transfer_capacity_series` | veragrid | no | veragrid: REFUSED ElementValidationError: no branch in service joins area 1 to area 6; the exchange is what such branches carry |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `optimal_transfer_capacity_series` | veragrid | no | veragrid: REFUSED ElementValidationError: no branch in service joins area 1 to area 6; the exchange is what such branches carry |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `conductor_choice` | veragrid | no | veragrid: REFUSED ElementValidationError: no line can be given a conductor: the list has none for the voltage of branch:1-2-1 (345 kV), branch:1-4-1 (345 kV), branch:2-33-1 (345 kV), branch:4-5-1 (345 |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `switching` | pandapower | yes | pandapower: stopped at the time limit |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | WSCC 9 (opened) | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | IEEE 39 (opened) | `eig` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | IEEE 39 (opened) | `tds` | andes sienna veragrid | yes | andes: completed; sienna: completed; veragrid: completed |
| 2026-12-31 | mcp | IEEE 39 (opened) | `opf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | IEEE 39 (opened) | `opf_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `ring_down` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `storage_dispatch` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `pflow` | andes | yes | andes: completed |
| 2026-12-31 | mcp | IEEE 39 (opened) | `dcpf` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | IEEE 39 (opened) | `short_circuit` | pandapower veragrid | yes | pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | IEEE 39 (opened) | `matrices` | sienna pandapower veragrid | yes | sienna: completed; pandapower: completed; veragrid: completed |
| 2026-12-31 | mcp | IEEE 39 (opened) | `cpf` | andes veragrid | yes | andes: Nose point at lambda=0.421548; veragrid: nose reached |
| 2026-12-31 | mcp | IEEE 39 (opened) | `se` | andes pandapower veragrid | yes | andes: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `contingency` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `unbalanced_fault` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `pflow_3ph` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `pflow_series` | sienna pandapower veragrid | yes | sienna: solved; pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `uc` | sienna veragrid | yes | sienna: solved; veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `sim` | sienna | yes | sienna: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `stochastic_pflow` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `reliability` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `cascade` | veragrid | yes | veragrid: the power flow after stage 1 has no solution, so the cascade cannot be followed further: its mismatch stays at 0.502 pu |
| 2026-12-31 | mcp | IEEE 39 (opened) | `nodal_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `sigma` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `harmonics` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `emt` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `emt_eig` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `inputs_analysis` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `investments` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `sddp` | veragrid | yes | veragrid: converged |
| 2026-12-31 | mcp | IEEE 39 (opened) | `protection` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `topology` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `diagnostic` | pandapower | yes | pandapower: diagnosed |
| 2026-12-31 | mcp | IEEE 39 (opened) | `equivalent` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `clustering` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `contingency_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `pflow_3ph_series` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `tap_control` | pandapower veragrid | yes | pandapower: solved; veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `line_temperature` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `protection_sequence` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `candidate_investments` | veragrid | yes | veragrid: no branch is past its rating, so nothing needs to be built |
| 2026-12-31 | mcp | IEEE 39 (opened) | `conductor_choice` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `opf_aims` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `switching` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | IEEE 39 (opened) | `expansion` | pandapower | yes | pandapower: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `optimal_transfer_capacity` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `transfer_capacity_series` | veragrid | yes | veragrid: solved |
| 2026-12-31 | mcp | NPCC (140 buses, opened from its file) | `optimal_transfer_capacity_series` | veragrid | yes | veragrid: solved |
