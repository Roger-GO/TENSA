# What has been checked

Written by `scripts/coverage_report.py`; do not edit. The checks are the tests in `server/tests/published`, and the workflows are the lines of `workflows.csv`.

## By analysis and engine

The number of checks against a value from outside TENSA and its engines. `none` marks an engine that has the analysis and was held to no such value, `-` one that does not have it. The last two columns count the workflows driven from end to end.

| Analysis | andes | sienna | pandapower | veragrid | By MCP or HTTP | In the page |
| --- | --- | --- | --- | --- | --- | --- |
| Power flow (`pflow`) | 30 | 34 | 34 | 38 | none | none |
| DC power flow (`dcpf`) | - | 4 | 4 | 4 | none | none |
| Eigenvalues (`eig`) | none | none | - | none | none | none |
| Time domain (`tds`) | none | none | - | none | none | none |
| Optimal power flow (`opf`) | - | 46 | 44 | 37 | none | none |
| Short circuit (`short_circuit`) | - | - | none | none | none | none |
| Network matrices (`matrices`) | - | 10 | 23 | 24 | none | none |
| Continuation power flow (`cpf`) | 17 | - | - | 17 | none | none |
| State estimation (`se`) | 8 | - | 12 | 12 | none | none |
| Contingency analysis (`contingency`) | - | 9 | 9 | 9 | none | none |
| Unbalanced short circuit (`unbalanced_fault`) | - | - | none | none | none | none |
| Three-phase power flow (`pflow_3ph`) | - | - | none | none | none | none |
| Power flow over time (`pflow_series`) | - | 28 | 28 | 28 | none | none |
| Unit commitment (`uc`) | - | none | - | none | none | none |
| Day-ahead and real-time operation (`sim`) | - | none | - | - | none | none |
| Available transfer capacity (`transfer_capacity`) | - | - | - | none | none | none |
| Optimal transfer capacity (`optimal_transfer_capacity`) | - | - | - | none | none | none |
| Probabilistic power flow (`stochastic_pflow`) | - | - | - | 34 | none | none |
| Reliability (`reliability`) | - | - | - | none | none | none |
| Cascading outages (`cascade`) | - | - | - | none | none | none |
| Hosting capacity (`nodal_capacity`) | - | - | - | none | none | none |
| Sigma analysis (`sigma`) | - | - | - | 12 | none | none |
| Harmonic power flow (`harmonics`) | - | - | - | none | none | none |
| Electromagnetic transients (`emt`) | - | - | - | none | none | none |
| Small-signal analysis of the EMT model (`emt_eig`) | - | - | - | none | none | none |
| Balance of the case (`inputs_analysis`) | - | - | - | 5 | none | none |
| Investment evaluation (`investments`) | - | - | - | none | none | none |
| Multi-stage stochastic dispatch (`sddp`) | - | - | - | none | none | none |
| Overcurrent protection (`protection`) | - | - | none | none | none | none |
| Network structure (`topology`) | - | - | 8 | 8 | none | none |
| Case diagnosis (`diagnostic`) | - | - | 2 | - | none | none |
| Network equivalent (`equivalent`) | - | - | 10 | 10 | none | none |
| Representative steps (`clustering`) | - | - | - | 6 | none | none |
| Contingency analysis over time (`contingency_series`) | - | - | 6 | 6 | none | none |
| Optimal power flow over time (`opf_series`) | - | none | none | none | none | none |
| Available transfer capacity over time (`transfer_capacity_series`) | - | - | - | none | none | none |
| Optimal transfer capacity over time (`optimal_transfer_capacity_series`) | - | - | - | none | none | none |
| Three-phase power flow over time (`pflow_3ph_series`) | - | - | none | none | none | none |
| Power flow with tap changers (`tap_control`) | - | - | 12 | 12 | none | none |
| Power flow with conductor temperature (`line_temperature`) | - | - | 8 | - | none | none |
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
| `clustering` | Wood and Wollenberg 6-bus | load of 2 steps | veragrid | 2 | 0 MW | 1e-06 MW | worked by hand | the best of all splits of the sorted steps, tried one by one in the test |
| `clustering` | Wood and Wollenberg 6-bus | load of 3 steps | veragrid | 3 | 0 MW | 1e-06 MW | worked by hand | the best of all splits of the sorted steps, tried one by one in the test |
| `clustering` | Wood and Wollenberg 6-bus | load of 4 steps | veragrid | 4 | 0 MW | 1e-06 MW | worked by hand | the best of all splits of the sorted steps, tried one by one in the test |
| `clustering` | Wood and Wollenberg 6-bus | weight of 2 steps | veragrid | 2 | 0 1 | 1e-09 1 | worked by hand | the best of all splits of the sorted steps, tried one by one in the test |
| `clustering` | Wood and Wollenberg 6-bus | weight of 3 steps | veragrid | 3 | 0 1 | 1e-09 1 | worked by hand | the best of all splits of the sorted steps, tried one by one in the test |
| `clustering` | Wood and Wollenberg 6-bus | weight of 4 steps | veragrid | 4 | 0 1 | 1e-09 1 | worked by hand | the best of all splits of the sorted steps, tried one by one in the test |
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
| `inputs_analysis` | 7 buses with a phase shifter | balance_mw | veragrid | 2 | 0 MW | 1e-06 MW | worked by hand | the sums over the tables of the case, in the test |
| `inputs_analysis` | 7 buses with a phase shifter | generation_mw | veragrid | 2 | 0 MW | 1e-06 MW | worked by hand | the sums over the tables of the case, in the test |
| `inputs_analysis` | 7 buses with a phase shifter | load_mw | veragrid | 2 | 0 MW | 1e-06 MW | worked by hand | the sums over the tables of the case, in the test |
| `inputs_analysis` | 7 buses with a phase shifter | p_max_mw | veragrid | 2 | 0 MW | 1e-06 MW | worked by hand | the sums over the tables of the case, in the test |
| `inputs_analysis` | 7 buses with a phase shifter | p_min_mw | veragrid | 2 | 0 MW | 1e-06 MW | worked by hand | the sums over the tables of the case, in the test |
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

## Workflows driven from end to end

| Date | Way | System | Analysis | Engines | What was done | Result |
| --- | --- | --- | --- | --- | --- | --- |
