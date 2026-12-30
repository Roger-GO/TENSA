# What has been checked

Written by `scripts/coverage_report.py`; do not edit. The checks are the tests in `server/tests/published`, and the workflows are the lines of `workflows.csv`.

## By analysis and engine

The number of checks against a value from outside TENSA and its engines. `none` marks an engine that has the analysis and was held to no such value, `-` one that does not have it. The last two columns count the workflows driven from end to end.

| Analysis | andes | sienna | pandapower | veragrid | By MCP or HTTP | In the page |
| --- | --- | --- | --- | --- | --- | --- |
| Power flow (`pflow`) | 45 | 49 | 49 | 53 | 3 | none |
| DC power flow (`dcpf`) | - | 4 | 4 | 4 | 3 | none |
| Eigenvalues (`eig`) | 12 | 12 | - | 12 | 2 | none |
| Time domain (`tds`) | 27 | 27 | - | 27 | 2 | none |
| Optimal power flow (`opf`) | - | 54 | 52 | 45 | 4 | none |
| Short circuit (`short_circuit`) | - | - | 8 | 5 | 2 | none |
| Network matrices (`matrices`) | - | 10 | 23 | 24 | 3 | none |
| Continuation power flow (`cpf`) | 17 | - | - | 17 | 3 | none |
| State estimation (`se`) | 8 | - | 12 | 12 | 3 | none |
| Contingency analysis (`contingency`) | - | 9 | 9 | 9 | 2 | none |
| Unbalanced short circuit (`unbalanced_fault`) | - | - | 34 | 22 | 2 | none |
| Three-phase power flow (`pflow_3ph`) | - | - | 9 | 21 | 2 | none |
| Power flow over time (`pflow_series`) | - | 28 | 28 | 28 | 4 | none |
| Unit commitment (`uc`) | - | 9 | - | 6 | 4 | none |
| Day-ahead and real-time operation (`sim`) | - | 6 | - | - | 2 | none |
| Available transfer capacity (`transfer_capacity`) | - | - | - | 7 | 2 | none |
| Optimal transfer capacity (`optimal_transfer_capacity`) | - | - | - | 3 | 2 | none |
| Probabilistic power flow (`stochastic_pflow`) | - | - | - | 34 | 3 | none |
| Reliability (`reliability`) | - | - | - | 6 | 3 | none |
| Cascading outages (`cascade`) | - | - | - | 4 | 2 | none |
| Hosting capacity (`nodal_capacity`) | - | - | - | 8 | 2 | none |
| Sigma analysis (`sigma`) | - | - | - | 12 | 3 | none |
| Harmonic power flow (`harmonics`) | - | - | - | 18 | 2 | none |
| Electromagnetic transients (`emt`) | - | - | - | 6 | 2 | none |
| Small-signal analysis of the EMT model (`emt_eig`) | - | - | - | 6 | 2 | none |
| Balance of the case (`inputs_analysis`) | - | - | - | 5 | 3 | none |
| Investment evaluation (`investments`) | - | - | - | 4 | 2 | none |
| Multi-stage stochastic dispatch (`sddp`) | - | - | - | 4 | 3 | none |
| Overcurrent protection (`protection`) | - | - | 15 | 15 | 2 | none |
| Network structure (`topology`) | - | - | 8 | 8 | 3 | none |
| Case diagnosis (`diagnostic`) | - | - | 2 | - | 3 | none |
| Network equivalent (`equivalent`) | - | - | 10 | 10 | 3 | none |
| Representative steps (`clustering`) | - | - | - | 6 | 3 | none |
| Contingency analysis over time (`contingency_series`) | - | - | 6 | 6 | 2 | none |
| Optimal power flow over time (`opf_series`) | - | 6 | 6 | 8 | 3 | none |
| Available transfer capacity over time (`transfer_capacity_series`) | - | - | - | 2 | 2 | none |
| Optimal transfer capacity over time (`optimal_transfer_capacity_series`) | - | - | - | 3 | 2 | none |
| Three-phase power flow over time (`pflow_3ph_series`) | - | - | 4 | 4 | 2 | none |
| Power flow with tap changers (`tap_control`) | - | - | 12 | 12 | 3 | none |
| Power flow with conductor temperature (`line_temperature`) | - | - | 8 | - | 3 | none |
| Modes from a simulation (`ring_down`) | - | - | - | 2 | 2 | none |
| Order of protection operations (`protection_sequence`) | - | - | - | 20 | 2 | none |
| Candidates against overloads (`candidate_investments`) | - | - | - | 4 | 2 | none |
| Choice of conductors (`conductor_choice`) | - | - | - | 10 | 2 | none |
| Optimal power flow with another aim (`opf_aims`) | - | - | 25 | - | 3 | none |
| Optimal transmission switching (`switching`) | - | - | 6 | - | 2 | none |
| Transmission expansion (`expansion`) | - | - | 8 | - | 2 | none |
| Dispatch with storage (`storage_dispatch`) | - | - | 2 | - | 2 | none |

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
| `contingency` | 7 buses with a phase shifter | highest loading of each outage, AC | sienna | 7 | 7.9e-05 % | 0.001 % | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | 7 buses with a phase shifter | highest loading of each outage, AC | veragrid | 7 | 1.8e-12 % | 0.001 % | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | 7 buses with a phase shifter | highest loading of each outage, DC | pandapower | 7 | 8.5e-14 % | 0.001 % | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | 7 buses with a phase shifter | highest loading of each outage, DC | sienna | 7 | 6.6e-07 % | 0.001 % | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | 7 buses with a phase shifter | highest loading of each outage, DC | veragrid | 7 | 2e-13 % | 0.001 % | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | 7 buses with a phase shifter | lowest voltage of each outage | pandapower | 7 | 5.4e-09 pu | 1e-05 pu | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | 7 buses with a phase shifter | lowest voltage of each outage | sienna | 7 | 3.4e-07 pu | 1e-05 pu | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | 7 buses with a phase shifter | lowest voltage of each outage | veragrid | 7 | 4.8e-14 pu | 1e-05 pu | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | branches over their rating in each outage | pandapower | 11 | 0 | exact | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | branches over their rating in each outage | sienna | 11 | 0 | exact | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | branches over their rating in each outage | veragrid | 11 | 0 | exact | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | highest loading of each outage, AC | pandapower | 11 | 1.2e-06 % | 0.001 % | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | highest loading of each outage, AC | sienna | 11 | 6.9e-05 % | 0.001 % | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | highest loading of each outage, AC | veragrid | 11 | 3.6e-13 % | 0.001 % | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | highest loading of each outage, DC | pandapower | 11 | 5.7e-14 % | 0.001 % | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | highest loading of each outage, DC | sienna | 11 | 9.1e-07 % | 0.001 % | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | highest loading of each outage, DC | veragrid | 11 | 8.5e-14 % | 0.001 % | another program | the DC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | highest loading with the unit at bus 2 lost | pandapower | 1 | 0 % | 0.001 % | another program | the DC power flow without the unit, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | highest loading with the unit at bus 2 lost | sienna | 1 | 5e-07 % | 0.001 % | another program | the DC power flow without the unit, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | highest loading with the unit at bus 2 lost | veragrid | 1 | 2.8e-14 % | 0.001 % | another program | the DC power flow without the unit, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | lowest voltage of each outage | pandapower | 11 | 8.1e-10 pu | 1e-05 pu | another program | the AC power flow of each outage, tests/published/_net.py |
| `contingency` | Wood and Wollenberg 6-bus | lowest voltage of each outage | sienna | 11 | 6.5e-08 pu | 1e-05 pu | another program | the AC power flow of each outage, tests/published/_net.py |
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
| `cpf` | 2 buses | highest loading | andes | 1 | 1.2e-06 1 | 0.002 1 | worked by hand | the largest load of a lossless line at 1 pu, worked out in the test |
| `cpf` | 2 buses | highest loading | veragrid | 1 | 3.6e-06 1 | 0.002 1 | worked by hand | the largest load of a lossless line at 1 pu, worked out in the test |
| `cpf` | 2 buses | voltage at the nose | andes | 1 | 0.00035 pu | 0.03 pu | worked by hand | the largest load of a lossless line at 1 pu, worked out in the test |
| `cpf` | 2 buses | voltage at the nose | veragrid | 1 | 0.00065 pu | 0.03 pu | worked by hand | the largest load of a lossless line at 1 pu, worked out in the test |
| `cpf` | 7 buses with a phase shifter | highest loading, load | andes | 1 | 0.00029 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | highest loading, load | veragrid | 1 | 5.2e-06 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | highest loading, load, reactive limits held | andes | 1 | 0.0003 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | highest loading, load, reactive limits held | veragrid | 1 | 2.5e-05 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | highest loading, load_and_generation | andes | 1 | 0.00043 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | highest loading, load_and_generation | veragrid | 1 | 2.5e-07 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | highest loading, load_and_generation, reactive limits held | andes | 1 | 0.00076 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | highest loading, load_and_generation, reactive limits held | veragrid | 1 | 2.2e-05 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | load margin, load | andes | 1 | 0.062 MW | 0.43 MW | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | load margin, load | veragrid | 1 | 0.0011 MW | 0.43 MW | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | load margin, load, limits | andes | 1 | 0.064 MW | 0.43 MW | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | load margin, load, limits | veragrid | 1 | 0.0053 MW | 0.43 MW | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | load margin, load_and_generation | andes | 1 | 0.093 MW | 0.43 MW | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | load margin, load_and_generation | veragrid | 1 | 5.4e-05 MW | 0.43 MW | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | load margin, load_and_generation, limits | andes | 1 | 0.16 MW | 0.43 MW | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | load margin, load_and_generation, limits | veragrid | 1 | 0.0048 MW | 0.43 MW | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | voltages on the way, load | andes | 7 | 6e-08 pu | 0.0001 pu | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | voltages on the way, load | veragrid | 7 | 7.7e-08 pu | 0.0001 pu | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | voltages on the way, load, limits | andes | 7 | 4.8e-08 pu | 0.0001 pu | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | voltages on the way, load, limits | veragrid | 7 | 2.2e-09 pu | 0.0001 pu | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | voltages on the way, load_and_generation | andes | 7 | 2.4e-08 pu | 0.0001 pu | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | voltages on the way, load_and_generation | veragrid | 7 | 8.9e-08 pu | 0.0001 pu | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | voltages on the way, load_and_generation, limits | andes | 7 | 4.5e-08 pu | 0.0001 pu | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | 7 buses with a phase shifter | voltages on the way, load_and_generation, limits | veragrid | 7 | 8.4e-08 pu | 0.0001 pu | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | IEEE 14-bus | highest loading, loads and units raised | andes | 1 | 1.9e-05 1 | 0.0015 1 | published | MATPOWER 8.1, lib/t/t_cpf.m, https://github.com/MATPOWER/matpower |
| `cpf` | IEEE 14-bus | highest loading, loads and units raised | veragrid | 1 | 2.3e-05 1 | 0.0015 1 | published | MATPOWER 8.1, lib/t/t_cpf.m, https://github.com/MATPOWER/matpower |
| `cpf` | MATPOWER 9-bus of the CPF test | highest loading, loads and units raised | andes | 1 | 1.4e-05 1 | 0.0015 1 | published | MATPOWER 8.1, lib/t/t_cpf.m, https://github.com/MATPOWER/matpower |
| `cpf` | MATPOWER 9-bus of the CPF test | highest loading, loads and units raised | veragrid | 1 | 7.2e-06 1 | 0.0015 1 | published | MATPOWER 8.1, lib/t/t_cpf.m, https://github.com/MATPOWER/matpower |
| `cpf` | MATPOWER 9-bus of the CPF test | highest loading, reactive limits held | andes | 1 | 0.00084 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `cpf` | MATPOWER 9-bus of the CPF test | highest loading, reactive limits held | veragrid | 1 | 1.1e-05 1 | 0.002 1 | another program | the last loading at which Newton's method finds a solution, tests/published/_net.py |
| `dcpf` | 7 buses with a phase shifter | branch flows | pandapower | 10 | 2.8e-14 MW | 1e-06 MW | worked by hand | flow = (angle from - angle to - shift) / (x ratio), solved in tests/published/_net.py |
| `dcpf` | 7 buses with a phase shifter | branch flows | sienna | 10 | 4.1e-07 MW | 1e-06 MW | worked by hand | flow = (angle from - angle to - shift) / (x ratio), solved in tests/published/_net.py |
| `dcpf` | 7 buses with a phase shifter | branch flows, without the shunt | veragrid | 10 | 2.5e-14 MW | 1e-06 MW | worked by hand | flow = (angle from - angle to - shift) / (x ratio), solved in tests/published/_net.py |
| `dcpf` | 7 buses with a phase shifter | bus angles | pandapower | 7 | 2.8e-17 rad | 1e-08 rad | worked by hand | flow = (angle from - angle to - shift) / (x ratio), solved in tests/published/_net.py |
| `dcpf` | 7 buses with a phase shifter | bus angles | sienna | 7 | 7.8e-09 rad | 1e-08 rad | worked by hand | flow = (angle from - angle to - shift) / (x ratio), solved in tests/published/_net.py |
| `dcpf` | 7 buses with a phase shifter | bus angles, without the shunt | veragrid | 7 | 2.8e-17 rad | 1e-08 rad | worked by hand | flow = (angle from - angle to - shift) / (x ratio), solved in tests/published/_net.py |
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
| `dispatch` | pglib3 | cost, dc | sienna | 1 | 0.0041 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md (github.com/power-grid-lib/pglib-opf) |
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
| `eig` | Kundur's Example 13.1 | swing of the machine | andes | 1 | 8.1e-06 rad/s | 0.02 % | worked by hand | sqrt(K_S w0 / 2H), K_S = E' E_B cos(delta) / X |
| `eig` | Kundur's Example 13.1 | swing of the machine | sienna | 1 | 8e-06 rad/s | 0.02 % | worked by hand | sqrt(K_S w0 / 2H), K_S = E' E_B cos(delta) / X |
| `eig` | Kundur's Example 13.1 | swing of the machine | veragrid | 1 | 8.1e-06 rad/s | 0.02 % | worked by hand | sqrt(K_S w0 / 2H), K_S = E' E_B cos(delta) / X |
| `eig` | Kundur's two areas | frequencies of the swing modes | andes | 3 | 0.011 Hz | 1.3 % | published | Kundur, Power System Stability and Control, Example 12.6 with manual excitation, as given in table 1 of arXiv 1909.02227 |
| `eig` | Kundur's two areas | frequencies of the swing modes | sienna | 3 | 0.011 Hz | 1.3 % | published | Kundur, Power System Stability and Control, Example 12.6 with manual excitation, as given in table 1 of arXiv 1909.02227 |
| `eig` | Kundur's two areas | frequencies of the swing modes | veragrid | 3 | 0.011 Hz | 1.3 % | published | Kundur, Power System Stability and Control, Example 12.6 with manual excitation, as given in table 1 of arXiv 1909.02227 |
| `eig` | Kundur's two areas | imag parts of the swing modes, impedance loads | andes | 3 | 1.9e-06 rad/s | 0.002 rad/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | imag parts of the swing modes, impedance loads | sienna | 3 | 7.1e-07 rad/s | 0.002 rad/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | imag parts of the swing modes, impedance loads | veragrid | 3 | 1e-07 rad/s | 0.002 rad/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | imag parts of the swing modes, power loads | andes | 3 | 1.9e-06 rad/s | 0.002 rad/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | imag parts of the swing modes, power loads | sienna | 3 | 4.2e-07 rad/s | 0.002 rad/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | imag parts of the swing modes, power loads | veragrid | 3 | 0.00017 rad/s | 0.002 rad/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | real parts of the swing modes, impedance loads | andes | 3 | 2.7e-07 1/s | 0.002 1/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | real parts of the swing modes, impedance loads | sienna | 3 | 3.7e-07 1/s | 0.002 1/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | real parts of the swing modes, impedance loads | veragrid | 3 | 2.6e-08 1/s | 0.002 1/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | real parts of the swing modes, power loads | andes | 3 | 1.7e-06 1/s | 0.002 1/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | real parts of the swing modes, power loads | sienna | 3 | 1.8e-07 1/s | 0.002 1/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
| `eig` | Kundur's two areas | real parts of the swing modes, power loads | veragrid | 3 | 0.00017 1/s | 0.002 1/s | another program | GENROU linearised in tests/published/_round_rotor.py; machine and network data of https://colib.net/testCases/kundur_two_area_system/index.html |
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
| `opf` | 7 buses with a phase shifter | DC flows | pandapower | 10 | 2.7e-09 MW | 0.01 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | DC flows | sienna | 10 | 1.8e-13 MW | 0.01 MW | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | DC prices | pandapower | 7 | 1e-09 $/MWh | 0.01 $/MWh | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | DC prices | sienna | 7 | 2.2e-09 $/MWh | 0.01 $/MWh | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | cost of the DC dispatch | pandapower | 1 | 1.2e-08 $/h | 0.05 $/h | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | cost of the DC dispatch | sienna | 1 | 4.5e-13 $/h | 0.05 $/h | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | 7 buses with a phase shifter | cost of the DC dispatch | veragrid | 1 | 0.99 $/h | 31 $/h | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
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
| `opf` | PGLib-OPF case24_ieee_rts | least cost of the DC dispatch | pandapower | 1 | 1.1e-08 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case24_ieee_rts | least cost of the DC dispatch | sienna | 1 | 2.9e-11 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case24_ieee_rts | least cost of the DC dispatch | veragrid | 1 | 12 $/h | 69 $/h or 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case30_ieee | cost of the AC dispatch | pandapower | 1 | 0.015 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case30_ieee | cost of the AC dispatch | sienna | 1 | 0.015 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case30_ieee | cost of the AC dispatch | veragrid | 1 | 0.015 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case30_ieee | cost of the DC dispatch | sienna | 1 | 0.015 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case30_ieee | least cost of the DC dispatch | pandapower | 1 | 1.9e-08 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case30_ieee | least cost of the DC dispatch | sienna | 1 | 9.1e-13 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case30_ieee | least cost of the DC dispatch | veragrid | 1 | 2.1e-11 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case3_lmbd | cost of the AC dispatch | pandapower | 1 | 0.044 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case3_lmbd | cost of the AC dispatch | sienna | 1 | 0.043 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case3_lmbd | cost of the AC dispatch | veragrid | 1 | 0.043 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case3_lmbd | cost of the DC dispatch | sienna | 1 | 0.0041 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case3_lmbd | least cost of the DC dispatch | pandapower | 1 | 1.7e-07 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case3_lmbd | least cost of the DC dispatch | sienna | 1 | 9.1e-13 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case3_lmbd | least cost of the DC dispatch | veragrid | 1 | 0 $/h | 1.2e+04 $/h or 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case57_ieee | cost of the AC dispatch | pandapower | 1 | 0.34 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case57_ieee | cost of the AC dispatch | sienna | 1 | 0.34 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case57_ieee | cost of the AC dispatch | veragrid | 1 | 0.34 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case57_ieee | cost of the DC dispatch | pandapower | 1 | 0.052 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case57_ieee | cost of the DC dispatch | sienna | 1 | 0.052 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case57_ieee | cost of the DC dispatch | veragrid | 1 | 0.052 $/h | 0.005 % | published | PGLib-OPF v23.07, BASELINE.md, typical operating conditions, https://github.com/power-grid-lib/pglib-opf |
| `opf` | PGLib-OPF case57_ieee | least cost of the DC dispatch | pandapower | 1 | 2.7e-07 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case57_ieee | least cost of the DC dispatch | sienna | 1 | 7.3e-12 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case57_ieee | least cost of the DC dispatch | veragrid | 1 | 3.6e-11 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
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
| `opf` | PGLib-OPF case5_pjm | flow on the line at its limit | sienna | 1 | 0 MW | 0.0051 MW | published | the PJM five-bus system, https://prep-next.github.io/PREP-SHOT/en/latest/PJM5.html, from MATPOWER's case5 |
| `opf` | PGLib-OPF case5_pjm | flow on the line at its limit | veragrid | 1 | 0 MW | 0.0051 MW | published | the PJM five-bus system, https://prep-next.github.io/PREP-SHOT/en/latest/PJM5.html, from MATPOWER's case5 |
| `opf` | PGLib-OPF case5_pjm | least cost of the DC dispatch | pandapower | 1 | 1.9e-07 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case5_pjm | least cost of the DC dispatch | sienna | 1 | 0 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | PGLib-OPF case5_pjm | least cost of the DC dispatch | veragrid | 1 | 1.5e-11 $/h | 0.0001 % | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | Sun and Tesfatsion 5-node | DC dispatch | pandapower | 5 | 0.0042 MW | 0.0051 MW | published | J. Sun and L. Tesfatsion, DC Optimal Power Flow Formulation and Solution Using QuadProgJ, IEEE PES General Meeting 2007, tables III and IV, hour 0 |
| `opf` | Sun and Tesfatsion 5-node | DC dispatch | sienna | 5 | 0.0042 MW | 0.0051 MW | published | J. Sun and L. Tesfatsion, DC Optimal Power Flow Formulation and Solution Using QuadProgJ, IEEE PES General Meeting 2007, tables III and IV, hour 0 |
| `opf` | Sun and Tesfatsion 5-node | DC flows | pandapower | 6 | 0.0043 MW | 0.0051 MW | published | J. Sun and L. Tesfatsion, DC Optimal Power Flow Formulation and Solution Using QuadProgJ, IEEE PES General Meeting 2007, tables III and IV, hour 0 |
| `opf` | Sun and Tesfatsion 5-node | DC flows | sienna | 6 | 0.0043 MW | 0.0051 MW | published | J. Sun and L. Tesfatsion, DC Optimal Power Flow Formulation and Solution Using QuadProgJ, IEEE PES General Meeting 2007, tables III and IV, hour 0 |
| `opf` | Sun and Tesfatsion 5-node | DC prices | pandapower | 5 | 0.0043 $/MWh | 0.0051 $/MWh | published | J. Sun and L. Tesfatsion, DC Optimal Power Flow Formulation and Solution Using QuadProgJ, IEEE PES General Meeting 2007, tables III and IV, hour 0 |
| `opf` | Sun and Tesfatsion 5-node | DC prices | sienna | 5 | 0.0043 $/MWh | 0.0051 $/MWh | published | J. Sun and L. Tesfatsion, DC Optimal Power Flow Formulation and Solution Using QuadProgJ, IEEE PES General Meeting 2007, tables III and IV, hour 0 |
| `opf` | Sun and Tesfatsion 5-node | cost of the DC dispatch | pandapower | 1 | 8.6e-08 $/h | 0.01 $/h | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | Sun and Tesfatsion 5-node | cost of the DC dispatch | sienna | 1 | 0 $/h | 0.01 $/h | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | Sun and Tesfatsion 5-node | cost of the DC dispatch | veragrid | 1 | 0.51 $/h | 91 $/h | another program | the least cost by scipy's SLSQP on the case's own equations, tests/published/_opf.py |
| `opf` | WSCC 9-bus, built | least cost, AC | pandapower | 1 | 0.0035 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built | least cost, AC | sienna | 1 | 0.0038 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built | least cost, AC | veragrid | 1 | 0.0031 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built | least cost, DC | pandapower | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built | least cost, DC | sienna | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built | least cost, DC | veragrid | 1 | 0.18 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as json | least cost, AC | pandapower | 1 | 0.0035 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as json | least cost, AC | sienna | 1 | 0.0038 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as json | least cost, AC | veragrid | 1 | 0.0031 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as json | least cost, DC | pandapower | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as json | least cost, DC | sienna | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as json | least cost, DC | veragrid | 1 | 0.18 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as m | least cost, AC | pandapower | 1 | 0.0035 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as m | least cost, AC | sienna | 1 | 0.0038 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as m | least cost, AC | veragrid | 1 | 0.0031 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as m | least cost, DC | pandapower | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as m | least cost, DC | sienna | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as m | least cost, DC | veragrid | 1 | 0.18 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as xlsx | least cost, AC | pandapower | 1 | 0.0035 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as xlsx | least cost, AC | sienna | 1 | 0.0038 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as xlsx | least cost, AC | veragrid | 1 | 0.0031 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as xlsx | least cost, DC | pandapower | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as xlsx | least cost, DC | sienna | 1 | 0.0034 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
| `opf` | WSCC 9-bus, built and opened as xlsx | least cost, DC | veragrid | 1 | 0.18 $/h | 0.2 $/h | published | MATPOWER, case9: rundcopf and runopf, objective function value |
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
| `opf_series` | three buses | output of the units | sienna | 18 | 4.3e-14 MW | 0.01 MW | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `opf_series` | three buses | output of the units | veragrid | 18 | 2.8e-14 MW | 0.01 MW | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `opf_series` | three buses | output of the units with ramps | veragrid | 18 | 4.6e-14 MW | 0.01 MW | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `opf_series` | two buses with an angle limit | cost with the angle limit | sienna | 1 | 2.3e-13 $ | 0.01 $ | worked by hand | the flow of a line without resistance at an angle of 30 degrees, worked out in the test |
| `opf_series` | two buses with an angle limit | cost without the angle limit, as the note says | pandapower | 1 | 2.8e-07 $ | 0.01 $ | worked by hand | the flow of a line without resistance at an angle of 30 degrees, worked out in the test |
| `opf_series` | two buses with an angle limit | cost without the angle limit, as the note says | veragrid | 1 | 0 $ | 0.01 $ | worked by hand | the flow of a line without resistance at an angle of 30 degrees, worked out in the test |
| `opf_series` | two buses with an angle limit across a transformer | cost without the angle limit, as the note says | pandapower | 1 | 2.8e-07 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses with an angle limit across a transformer | cost without the angle limit, as the note says | sienna | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses with an angle limit across a transformer | cost without the angle limit, as the note says | veragrid | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses with an angle limit across two circuits | cost without the angle limit, as the note says | pandapower | 1 | 3.7e-08 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses with an angle limit across two circuits | cost without the angle limit, as the note says | sienna | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `opf_series` | two buses with an angle limit across two circuits | cost without the angle limit, as the note says | veragrid | 1 | 0 $ | 0.01 $ | worked by hand | the whole load from the unit at 10 $/MWh |
| `optimal_transfer_capacity` | Overbye 5-bus | highest exchange | veragrid | 1 | 0 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `optimal_transfer_capacity` | PGLib IEEE RTS 24-bus | highest exchange | veragrid | 1 | 2.2e-12 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `optimal_transfer_capacity` | PGLib IEEE RTS 24-bus | highest exchange that every outage leaves in the ratings | veragrid | 1 | 7.4e-13 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `optimal_transfer_capacity_series` | Overbye 5-bus | highest exchange by step | veragrid | 3 | 1.1e-13 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `optimal_transfer_capacity_series` | PGLib IEEE RTS 24-bus | highest exchange by step | veragrid | 3 | 2.2e-12 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `optimal_transfer_capacity_series` | PGLib IEEE RTS 24-bus | highest exchange that every outage leaves in the ratings by step | veragrid | 3 | 0.015 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `pflow` | 7 buses with a phase shifter | branch p_from_mw | andes | 10 | 6.7e-06 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_from_mw | pandapower | 10 | 2.9e-12 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_from_mw | sienna | 10 | 1.8e-05 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_from_mw | veragrid | 10 | 1.1e-12 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_from_mw, with reactive limits | andes | 10 | 7e-06 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_from_mw, with reactive limits | pandapower | 10 | 1.4e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_from_mw, with reactive limits | sienna | 10 | 2.9e-05 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_from_mw, with reactive limits | veragrid | 10 | 1.3e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_to_mw | andes | 10 | 6e-06 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_to_mw | pandapower | 10 | 2.9e-12 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_to_mw | sienna | 10 | 1.8e-05 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_to_mw | veragrid | 10 | 1.1e-12 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_to_mw, with reactive limits | andes | 10 | 6.3e-06 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_to_mw, with reactive limits | pandapower | 10 | 1.4e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_to_mw, with reactive limits | sienna | 10 | 2.8e-05 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch p_to_mw, with reactive limits | veragrid | 10 | 1.3e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_from_mvar | andes | 10 | 5.3e-06 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_from_mvar | pandapower | 10 | 2.2e-12 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_from_mvar | sienna | 10 | 0.00015 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_from_mvar | veragrid | 10 | 5.2e-13 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_from_mvar, with reactive limits | andes | 10 | 2.7e-06 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_from_mvar, with reactive limits | pandapower | 10 | 4.4e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_from_mvar, with reactive limits | sienna | 10 | 0.00026 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_from_mvar, with reactive limits | veragrid | 10 | 4.5e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_to_mvar | andes | 10 | 5.1e-06 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_to_mvar | pandapower | 10 | 2.1e-12 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_to_mvar | sienna | 10 | 0.00014 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_to_mvar | veragrid | 10 | 4.8e-13 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_to_mvar, with reactive limits | andes | 10 | 2.3e-06 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_to_mvar, with reactive limits | pandapower | 10 | 4.3e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_to_mvar, with reactive limits | sienna | 10 | 0.00024 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | branch q_to_mvar, with reactive limits | veragrid | 10 | 4.3e-09 MW or MVAr | 0.001 MW or MVAr | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus angles | andes | 7 | 1.1e-06 deg | 0.0001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus angles | pandapower | 7 | 5.5e-13 deg | 0.0001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus angles | sienna | 7 | 2.4e-06 deg | 0.0001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus angles | veragrid | 7 | 2.2e-13 deg | 0.0001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus angles, with reactive limits | andes | 7 | 1.1e-06 deg | 0.0001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus angles, with reactive limits | pandapower | 7 | 1.4e-10 deg | 0.0001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus angles, with reactive limits | sienna | 7 | 4.2e-06 deg | 0.0001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus angles, with reactive limits | veragrid | 7 | 9.5e-11 deg | 0.0001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages | andes | 7 | 3e-08 pu | 1e-06 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages | pandapower | 7 | 7.8e-15 pu | 1e-06 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages | sienna | 7 | 2e-07 pu | 1e-06 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages | veragrid | 7 | 2.1e-15 pu | 1e-06 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by dishonest_newton | andes | 7 | 3.8e-08 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by fast_decoupled | veragrid | 7 | 6.5e-08 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by fast_decoupled_bx | pandapower | 7 | 3.6e-09 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by fast_decoupled_xb | pandapower | 7 | 2.9e-09 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by gauss_seidel | pandapower | 7 | 1.3e-09 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by gauss_seidel | veragrid | 7 | 2.2e-07 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by gradient_descent | sienna | 7 | 2e-07 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by holomorphic_embedding | veragrid | 7 | 2.7e-09 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by iwamoto | pandapower | 7 | 6.8e-11 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by iwamoto | veragrid | 7 | 5.3e-08 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by levenberg_marquardt | sienna | 7 | 2e-07 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by levenberg_marquardt | veragrid | 7 | 9.1e-09 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by newton | andes | 7 | 3.8e-08 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by newton | pandapower | 7 | 3.2e-09 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by newton | sienna | 7 | 2e-07 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by newton | veragrid | 7 | 5.3e-08 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by newton_krylov | andes | 7 | 3.8e-08 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by powell_dog_leg | veragrid | 7 | 5.3e-08 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by robust_homotopy | sienna | 7 | 2e-07 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages by trust_region | sienna | 7 | 2e-07 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages, with reactive limits | andes | 7 | 3.3e-08 pu | 1e-06 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages, with reactive limits | pandapower | 7 | 3.4e-12 pu | 1e-06 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages, with reactive limits | sienna | 7 | 3.1e-07 pu | 1e-06 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | 7 buses with a phase shifter | bus voltages, with reactive limits | veragrid | 7 | 3.4e-12 pu | 1e-06 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus angles | andes | 5 | 0.00043 deg | 0.0006 deg | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | bus angles | pandapower | 5 | 0.00042 deg | 0.0006 deg | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | bus angles | sienna | 5 | 0.00041 deg | 0.0006 deg | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | bus angles | veragrid | 5 | 0.00042 deg | 0.0006 deg | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | bus voltages | andes | 5 | 0.0003 pu | 0.0005 pu | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | bus voltages | pandapower | 5 | 0.0003 pu | 0.0005 pu | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | bus voltages | sienna | 5 | 0.0003 pu | 0.0005 pu | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | bus voltages | veragrid | 5 | 0.0003 pu | 0.0005 pu | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | bus voltages by dishonest_newton | andes | 5 | 2.6e-07 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by fast_decoupled | veragrid | 5 | 4.5e-08 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by fast_decoupled_bx | pandapower | 5 | 4.3e-10 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by fast_decoupled_xb | pandapower | 5 | 4.1e-10 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by gauss_seidel | pandapower | 5 | 5.8e-11 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by gauss_seidel | veragrid | 5 | 8.4e-09 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by gradient_descent | sienna | 5 | 2.1e-07 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by holomorphic_embedding | veragrid | 5 | 1.1e-08 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by iwamoto | pandapower | 5 | 6.7e-11 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by iwamoto | veragrid | 5 | 1.4e-11 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by levenberg_marquardt | sienna | 5 | 2.1e-07 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by levenberg_marquardt | veragrid | 5 | 6.1e-09 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by newton | andes | 5 | 2.7e-07 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by newton | pandapower | 5 | 6.7e-16 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by newton | sienna | 5 | 2.1e-07 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by newton | veragrid | 5 | 1.4e-11 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by newton_krylov | andes | 5 | 2.8e-07 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by powell_dog_leg | veragrid | 5 | 1.4e-11 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by robust_homotopy | sienna | 5 | 2.1e-07 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | bus voltages by trust_region | sienna | 5 | 2.1e-07 pu | 0.0001 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | Glover 5-bus | slack output, and reactive output at bus 3 | andes | 3 | 0.48 MW or MVAr | 0.5 MW or MVAr | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | slack output, and reactive output at bus 3 | pandapower | 3 | 0.48 MW or MVAr | 0.5 MW or MVAr | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | slack output, and reactive output at bus 3 | sienna | 3 | 0.48 MW or MVAr | 0.5 MW or MVAr | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | Glover 5-bus | slack output, and reactive output at bus 3 | veragrid | 3 | 0.48 MW or MVAr | 0.5 MW or MVAr | published | Glover, Overbye and Sarma, Power System Analysis and Design, 6th ed., example 6.9, as solved in T. J. Overbye's lecture 4 of ECEN 615, 2020, slides 39 to 47 (https://overbye.engr.tamu.edu/wp-content/uploads/sites/146/2020/09/ECEN615_Fall2020_Lect4.pdf) |
| `pflow` | IEEE 14-bus | bus angles | andes | 14 | 1.7e-06 deg | 0.001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | IEEE 14-bus | bus angles | pandapower | 14 | 3.9e-10 deg | 0.001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | IEEE 14-bus | bus angles | sienna | 14 | 3.6e-06 deg | 0.001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | IEEE 14-bus | bus angles | veragrid | 14 | 5.1e-07 deg | 0.001 deg | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | IEEE 14-bus | bus angles of the archive | andes | 14 | 0.017 deg | 0.018 deg | published | IEEE 14-bus test case of the University of Washington archive (ieee14cdf.txt), its final voltages and angles, as MATPOWER's case14.m carries them |
| `pflow` | IEEE 14-bus | bus angles of the archive | pandapower | 14 | 0.017 deg | 0.018 deg | published | IEEE 14-bus test case of the University of Washington archive (ieee14cdf.txt), its final voltages and angles, as MATPOWER's case14.m carries them |
| `pflow` | IEEE 14-bus | bus angles of the archive | sienna | 14 | 0.017 deg | 0.018 deg | published | IEEE 14-bus test case of the University of Washington archive (ieee14cdf.txt), its final voltages and angles, as MATPOWER's case14.m carries them |
| `pflow` | IEEE 14-bus | bus angles of the archive | veragrid | 14 | 0.017 deg | 0.018 deg | published | IEEE 14-bus test case of the University of Washington archive (ieee14cdf.txt), its final voltages and angles, as MATPOWER's case14.m carries them |
| `pflow` | IEEE 14-bus | bus voltages | andes | 14 | 5.5e-09 pu | 1e-05 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | IEEE 14-bus | bus voltages | pandapower | 14 | 6.2e-12 pu | 1e-05 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | IEEE 14-bus | bus voltages | sienna | 14 | 9.7e-08 pu | 1e-05 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | IEEE 14-bus | bus voltages | veragrid | 14 | 5.7e-09 pu | 1e-05 pu | another program | Newton's method on the MATPOWER branch model, tests/published/_net.py |
| `pflow` | IEEE 14-bus | bus voltages of the archive | andes | 14 | 0.0013 pu | 0.0013 pu | published | IEEE 14-bus test case of the University of Washington archive (ieee14cdf.txt), its final voltages and angles, as MATPOWER's case14.m carries them |
| `pflow` | IEEE 14-bus | bus voltages of the archive | pandapower | 14 | 0.0013 pu | 0.0013 pu | published | IEEE 14-bus test case of the University of Washington archive (ieee14cdf.txt), its final voltages and angles, as MATPOWER's case14.m carries them |
| `pflow` | IEEE 14-bus | bus voltages of the archive | sienna | 14 | 0.0013 pu | 0.0013 pu | published | IEEE 14-bus test case of the University of Washington archive (ieee14cdf.txt), its final voltages and angles, as MATPOWER's case14.m carries them |
| `pflow` | IEEE 14-bus | bus voltages of the archive | veragrid | 14 | 0.0013 pu | 0.0013 pu | published | IEEE 14-bus test case of the University of Washington archive (ieee14cdf.txt), its final voltages and angles, as MATPOWER's case14.m carries them |
| `pflow` | RTS-GMLC | bus angles with reactive limits | andes | 73 | 0.0053 deg | 0.01 deg | published | PSS/E 33 load flow report RTSOP_PSSE_Hooman.txt of https://github.com/GridMod/RTS-GMLC |
| `pflow` | RTS-GMLC | bus angles with reactive limits | pandapower | 73 | 0.005 deg | 0.01 deg | published | PSS/E 33 load flow report RTSOP_PSSE_Hooman.txt of https://github.com/GridMod/RTS-GMLC |
| `pflow` | RTS-GMLC | bus angles with reactive limits | sienna | 73 | 0.005 deg | 0.01 deg | published | PSS/E 33 load flow report RTSOP_PSSE_Hooman.txt of https://github.com/GridMod/RTS-GMLC |
| `pflow` | RTS-GMLC | bus angles with reactive limits | veragrid | 73 | 0.005 deg | 0.01 deg | published | PSS/E 33 load flow report RTSOP_PSSE_Hooman.txt of https://github.com/GridMod/RTS-GMLC |
| `pflow` | RTS-GMLC | bus voltages with reactive limits | andes | 73 | 5.8e-05 pu | 0.0001 pu | published | PSS/E 33 load flow report RTSOP_PSSE_Hooman.txt of https://github.com/GridMod/RTS-GMLC |
| `pflow` | RTS-GMLC | bus voltages with reactive limits | pandapower | 73 | 4.9e-05 pu | 0.0001 pu | published | PSS/E 33 load flow report RTSOP_PSSE_Hooman.txt of https://github.com/GridMod/RTS-GMLC |
| `pflow` | RTS-GMLC | bus voltages with reactive limits | sienna | 73 | 5e-05 pu | 0.0001 pu | published | PSS/E 33 load flow report RTSOP_PSSE_Hooman.txt of https://github.com/GridMod/RTS-GMLC |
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
| `pflow_series` | 7 buses with a phase shifter | energy lost | sienna | 1 | 5.5e-06 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | energy lost | sienna | 1 | 5.5e-06 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | energy lost | veragrid | 1 | 1.3e-12 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | energy lost | veragrid | 1 | 1.2e-12 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | flow curves | pandapower | 36 | 2e-07 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | flow curves | pandapower | 36 | 2.3e-07 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | flow curves | sienna | 36 | 1.8e-05 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | flow curves | sienna | 36 | 1.9e-05 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | flow curves | veragrid | 36 | 2.3e-11 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | flow curves | veragrid | 36 | 2e-11 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | highest loading of each step | pandapower | 4 | 4.7e-07 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | highest loading of each step | pandapower | 4 | 5.3e-07 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | highest loading of each step | sienna | 4 | 3.2e-05 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | highest loading of each step | sienna | 4 | 3.4e-05 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | highest loading of each step | veragrid | 4 | 4.1e-11 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | highest loading of each step | veragrid | 4 | 3.6e-11 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | load of each step | pandapower | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | load of each step | pandapower | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | load of each step | sienna | 4 | 0 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | load of each step | sienna | 4 | 0 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | load of each step | veragrid | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | load of each step | veragrid | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | losses of each step | pandapower | 4 | 5.2e-09 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | losses of each step | pandapower | 4 | 6.2e-09 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | losses of each step | sienna | 4 | 4.2e-06 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | losses of each step | sienna | 4 | 4.1e-06 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | losses of each step | veragrid | 4 | 2.4e-12 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | losses of each step | veragrid | 4 | 2.2e-12 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | lowest voltage of each step | pandapower | 4 | 8.8e-10 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | lowest voltage of each step | pandapower | 4 | 1e-09 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | lowest voltage of each step | sienna | 4 | 2e-07 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | lowest voltage of each step | sienna | 4 | 2e-07 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | lowest voltage of each step | veragrid | 4 | 6.8e-14 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | lowest voltage of each step | veragrid | 4 | 6.1e-14 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | voltage curves | pandapower | 28 | 8.8e-10 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | voltage curves | pandapower | 28 | 1e-09 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | voltage curves | sienna | 28 | 2e-07 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | voltage curves | sienna | 28 | 2e-07 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | voltage curves | veragrid | 28 | 6.8e-14 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | 7 buses with a phase shifter | voltage curves | veragrid | 28 | 6.1e-14 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | energy lost | pandapower | 1 | 1.9e-08 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | energy lost | pandapower | 1 | 3.7e-08 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | energy lost | sienna | 1 | 5.1e-06 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | energy lost | sienna | 1 | 4.3e-06 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | energy lost | veragrid | 1 | 2.9e-10 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | energy lost | veragrid | 1 | 9.8e-11 MWh | 0.002 MWh | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | flow curves | pandapower | 44 | 1e-07 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | flow curves | pandapower | 44 | 2e-07 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | flow curves | sienna | 44 | 1.8e-05 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | flow curves | sienna | 44 | 1.9e-05 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | flow curves | veragrid | 44 | 2.4e-09 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | flow curves | veragrid | 44 | 2.3e-09 MW | 0.01 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | highest loading of each step | pandapower | 4 | 1.3e-07 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | highest loading of each step | pandapower | 4 | 4.4e-07 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | highest loading of each step | sienna | 4 | 9e-05 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | highest loading of each step | sienna | 4 | 8.5e-05 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | highest loading of each step | veragrid | 4 | 3.6e-09 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | highest loading of each step | veragrid | 4 | 7.3e-10 % | 0.01 % | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | load of each step | pandapower | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | load of each step | pandapower | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | load of each step | sienna | 4 | 0 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | load of each step | sienna | 4 | 0 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | load of each step | veragrid | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | load of each step | veragrid | 4 | 2.8e-14 MW | 0.0001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | losses of each step | pandapower | 4 | 3.5e-08 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | losses of each step | pandapower | 4 | 7e-08 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | losses of each step | sienna | 4 | 3.4e-06 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | losses of each step | sienna | 4 | 4e-06 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | losses of each step | veragrid | 4 | 3.1e-10 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | losses of each step | veragrid | 4 | 1e-10 MW | 0.001 MW | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | lowest voltage of each step | pandapower | 4 | 1.7e-10 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | lowest voltage of each step | pandapower | 4 | 3.1e-10 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | lowest voltage of each step | sienna | 4 | 4.3e-08 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | lowest voltage of each step | sienna | 4 | 4.3e-08 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | lowest voltage of each step | veragrid | 4 | 2e-12 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | lowest voltage of each step | veragrid | 4 | 8.7e-13 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | voltage curves | pandapower | 24 | 1.7e-10 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | voltage curves | pandapower | 24 | 3.1e-10 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | voltage curves | sienna | 24 | 8.4e-08 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
| `pflow_series` | Wood and Wollenberg 6-bus | voltage curves | sienna | 24 | 8.4e-08 pu | 1e-05 pu | another program | a power flow of each step by Newton's method, tests/published/_net.py |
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
| `se` | 7 buses with a phase shifter | estimated angles | andes | 7 | 1.8e-08 deg | 0.0001 deg | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | estimated angles | pandapower | 7 | 1.8e-08 deg | 0.0001 deg | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | estimated angles | pandapower | 7 | 6.2e-09 deg | 0.0001 deg | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | estimated angles | veragrid | 7 | 1.8e-08 deg | 0.0001 deg | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | estimated angles | veragrid | 7 | 6.3e-09 deg | 0.0001 deg | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | estimated voltages | andes | 7 | 4.3e-10 pu | 1e-06 pu | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | estimated voltages | pandapower | 7 | 4.3e-10 pu | 1e-06 pu | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | estimated voltages | pandapower | 7 | 4.4e-10 pu | 1e-06 pu | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | estimated voltages | veragrid | 7 | 4.3e-10 pu | 1e-06 pu | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | estimated voltages | veragrid | 7 | 4.4e-10 pu | 1e-06 pu | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | voltages with the bad measurement taken out | andes | 7 | 5e-10 pu | 1e-06 pu | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | voltages with the bad measurement taken out | pandapower | 7 | 5e-10 pu | 1e-06 pu | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | voltages with the bad measurement taken out | veragrid | 7 | 5e-10 pu | 1e-06 pu | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | weighted sum of squares | andes | 1 | 1.1e-12 1 | 0.001 % | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | weighted sum of squares | pandapower | 1 | 7.8e-13 1 | 0.001 % | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | weighted sum of squares | pandapower | 1 | 5.8e-13 1 | 0.001 % | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | weighted sum of squares | veragrid | 1 | 7.4e-13 1 | 0.001 % | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | weighted sum of squares | veragrid | 1 | 4.3e-13 1 | 0.001 % | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | weighted sum of squares without it | andes | 1 | 1e-12 1 | 0.001 % | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | weighted sum of squares without it | pandapower | 1 | 3e-12 1 | 0.001 % | another program | weighted least squares by scipy on the network's own equations, in the test |
| `se` | 7 buses with a phase shifter | weighted sum of squares without it | veragrid | 1 | 4.5e-12 1 | 0.001 % | another program | weighted least squares by scipy on the network's own equations, in the test |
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
| `sim` | three buses | cost of the day ahead, copper_plate | sienna | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | cost of the day ahead, dc | sienna | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | energy cost of the real time, copper_plate | sienna | 1 | 0 $ | 0.001 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | energy cost of the real time, dc | sienna | 1 | 4.4e-11 $ | 0.001 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | output in real time, copper_plate | sienna | 288 | 5.7e-14 MW | 0.01 MW | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | output in real time, dc | sienna | 288 | 7.8e-14 MW | 0.01 MW | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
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
| `tds` | Kundur's Example 13.1 | largest rotor angle | sienna | 1 | 0.0025 deg | 0.3 deg | worked by hand | equal-area criterion |
| `tds` | Kundur's Example 13.1 | largest rotor angle | veragrid | 1 | 0.01 deg | 0.3 deg | worked by hand | equal-area criterion |
| `tds` | Kundur's Example 13.1 | rotor angle before the fault | andes | 1 | 0.0023 deg | 0.01 deg | published | Kundur, Power System Stability and Control, Example 13.1, as worked in EE549 (IIT Patna), slides 18-23, https://www.iitp.ac.in/~siva/2022/ee549/Transient_Stability.pdf |
| `tds` | Kundur's Example 13.1 | rotor angle before the fault | sienna | 1 | 0.0023 deg | 0.01 deg | published | Kundur, Power System Stability and Control, Example 13.1, as worked in EE549 (IIT Patna), slides 18-23, https://www.iitp.ac.in/~siva/2022/ee549/Transient_Stability.pdf |
| `tds` | Kundur's Example 13.1 | rotor angle before the fault | veragrid | 1 | 0.0023 deg | 0.01 deg | published | Kundur, Power System Stability and Control, Example 13.1, as worked in EE549 (IIT Patna), slides 18-23, https://www.iitp.ac.in/~siva/2022/ee549/Transient_Stability.pdf |
| `tds` | Kundur's two areas | angle of machine 2 against machine 1 | andes | 1928 | 0.00057 deg | 0.043 deg | another program | GENROU by DOP853, tests/published/_round_rotor.py |
| `tds` | Kundur's two areas | angle of machine 2 against machine 1 | sienna | 1937 | 0.0012 deg | 0.043 deg | another program | GENROU by DOP853, tests/published/_round_rotor.py |
| `tds` | Kundur's two areas | angle of machine 2 against machine 1 | veragrid | 1921 | 0.00019 deg | 0.043 deg | another program | GENROU by DOP853, tests/published/_round_rotor.py |
| `tds` | Kundur's two areas | angle of machine 3 against machine 1 | andes | 1928 | 0.0022 deg | 0.3 deg | another program | GENROU by DOP853, tests/published/_round_rotor.py |
| `tds` | Kundur's two areas | angle of machine 3 against machine 1 | sienna | 1937 | 0.001 deg | 0.3 deg | another program | GENROU by DOP853, tests/published/_round_rotor.py |
| `tds` | Kundur's two areas | angle of machine 3 against machine 1 | veragrid | 1921 | 0.0016 deg | 0.3 deg | another program | GENROU by DOP853, tests/published/_round_rotor.py |
| `tds` | Kundur's two areas | angle of machine 4 against machine 1 | andes | 1928 | 0.0021 deg | 0.28 deg | another program | GENROU by DOP853, tests/published/_round_rotor.py |
| `tds` | Kundur's two areas | angle of machine 4 against machine 1 | sienna | 1937 | 0.0011 deg | 0.28 deg | another program | GENROU by DOP853, tests/published/_round_rotor.py |
| `tds` | Kundur's two areas | angle of machine 4 against machine 1 | veragrid | 1921 | 0.0016 deg | 0.28 deg | another program | GENROU by DOP853, tests/published/_round_rotor.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, fault | andes | 968 | 0.014 deg | 0.78 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, fault | sienna | 976 | 0.077 deg | 0.78 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, fault | veragrid | 961 | 0.0087 deg | 0.78 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, line trip | andes | 963 | 0.0022 deg | 0.073 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, line trip | sienna | 967 | 0.00071 deg | 0.073 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, line trip | veragrid | 961 | 0.0011 deg | 0.073 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, load step | andes | 963 | 0.00044 deg | 0.033 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, load step | sienna | 967 | 0.00072 deg | 0.033 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, load step | veragrid | 961 | 0.00023 deg | 0.033 deg | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | angle of machine 2 against machine 1, unit trip | andes | 578 | 0.0032 deg | 0.12 deg | another program | swing equations by DOP853, tests/published/_network.py |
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
| `tds` | WSCC 9, classical | speed of machine 1, load step | sienna | 967 | 4.8e-06 pu | 9.5e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 1, load step | veragrid | 961 | 3e-08 pu | 9.5e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 1, unit trip | andes | 578 | 9.2e-07 pu | 0.00021 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 1, unit trip | sienna | 967 | 6.6e-05 pu | 0.00034 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 1, unit trip | veragrid | 961 | 2.1e-07 pu | 0.00034 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, fault | andes | 968 | 6.4e-06 pu | 0.00024 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, fault | sienna | 976 | 2e-05 pu | 0.00024 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, fault | veragrid | 961 | 1.7e-06 pu | 0.00024 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, line trip | andes | 963 | 6.1e-07 pu | 5.8e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, line trip | sienna | 967 | 1.5e-06 pu | 5.8e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, line trip | veragrid | 961 | 3.9e-07 pu | 5.8e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, load step | andes | 963 | 3.2e-07 pu | 9.4e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, load step | sienna | 967 | 4.7e-06 pu | 9.4e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, load step | veragrid | 961 | 1e-07 pu | 9.4e-05 pu | another program | swing equations by DOP853, tests/published/_network.py |
| `tds` | WSCC 9, classical | speed of machine 2, unit trip | andes | 578 | 1.6e-06 pu | 0.00021 pu | another program | swing equations by DOP853, tests/published/_network.py |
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
| `uc` | Wood and Wollenberg, four units | cost of the horizon | sienna | 1 | 1e-06 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | Wood and Wollenberg, four units | cost of the horizon | veragrid | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | Wood and Wollenberg, four units | production cost of hours 1, 2, 4, 5 and 8 | sienna | 5 | 0.36 $ | 0.6 $ | published | A. J. Wood and B. F. Wollenberg, Power Generation, Operation, and Control, 2nd ed., the four-unit example of chapter 5, as printed in scirp.org/html/58014_58014.htm |
| `uc` | Wood and Wollenberg, four units | production cost of hours 1, 2, 4, 5 and 8 | veragrid | 5 | 0.36 $ | 0.6 $ | published | A. J. Wood and B. F. Wollenberg, Power Generation, Operation, and Control, 2nd ed., the four-unit example of chapter 5, as printed in scirp.org/html/58014_58014.htm |
| `uc` | three buses | cost of the horizon, copper_plate | sienna | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | cost of the horizon, copper_plate | veragrid | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | cost of the horizon, dc | sienna | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | cost of the horizon, dc | veragrid | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | output of the units, copper_plate | sienna | 18 | 5.7e-14 MW | 0.01 MW | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | output of the units, copper_plate | veragrid | 18 | 2.8e-14 MW | 0.01 MW | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | output of the units, dc | sienna | 18 | 3.6e-14 MW | 0.01 MW | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `uc` | three buses | output of the units, dc | veragrid | 18 | 9.2e-14 MW | 0.01 MW | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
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
