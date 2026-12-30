# What has been checked

Written by `scripts/coverage_report.py`; do not edit. The checks are the tests in `server/tests/published`, and the workflows are the lines of `workflows.csv`.

## By analysis and engine

The number of checks against a value from outside TENSA and its engines. `none` marks an engine that has the analysis and was held to no such value, `-` one that does not have it. The last two columns count the workflows driven from end to end.

| Analysis | andes | sienna | pandapower | veragrid | By MCP or HTTP | In the page |
| --- | --- | --- | --- | --- | --- | --- |
| Power flow (`pflow`) | 15 | 15 | 15 | 15 | 3 | none |
| DC power flow (`dcpf`) | - | 2 | 2 | 2 | 3 | none |
| Eigenvalues (`eig`) | 12 | 12 | - | 12 | 2 | none |
| Time domain (`tds`) | 27 | 27 | - | 27 | 2 | none |
| Optimal power flow (`opf`) | - | 8 | 8 | 8 | 4 | none |
| Short circuit (`short_circuit`) | - | - | 8 | 5 | 2 | none |
| Network matrices (`matrices`) | - | none | none | none | 3 | none |
| Continuation power flow (`cpf`) | none | - | - | none | 3 | none |
| State estimation (`se`) | none | - | none | none | 3 | none |
| Contingency analysis (`contingency`) | - | none | none | none | 2 | none |
| Unbalanced short circuit (`unbalanced_fault`) | - | - | 34 | 22 | 2 | none |
| Three-phase power flow (`pflow_3ph`) | - | - | 9 | 21 | 2 | none |
| Power flow over time (`pflow_series`) | - | none | none | none | 4 | none |
| Unit commitment (`uc`) | - | 9 | - | 6 | 4 | none |
| Day-ahead and real-time operation (`sim`) | - | 6 | - | - | 2 | none |
| Available transfer capacity (`transfer_capacity`) | - | - | - | 7 | 2 | none |
| Optimal transfer capacity (`optimal_transfer_capacity`) | - | - | - | 3 | 2 | none |
| Probabilistic power flow (`stochastic_pflow`) | - | - | - | none | 3 | none |
| Reliability (`reliability`) | - | - | - | 6 | 3 | none |
| Cascading outages (`cascade`) | - | - | - | 4 | 2 | none |
| Hosting capacity (`nodal_capacity`) | - | - | - | 8 | 2 | none |
| Sigma analysis (`sigma`) | - | - | - | none | 3 | none |
| Harmonic power flow (`harmonics`) | - | - | - | 18 | 2 | none |
| Electromagnetic transients (`emt`) | - | - | - | 6 | 2 | none |
| Small-signal analysis of the EMT model (`emt_eig`) | - | - | - | 6 | 2 | none |
| Balance of the case (`inputs_analysis`) | - | - | - | none | 3 | none |
| Investment evaluation (`investments`) | - | - | - | 4 | 2 | none |
| Multi-stage stochastic dispatch (`sddp`) | - | - | - | 4 | 3 | none |
| Overcurrent protection (`protection`) | - | - | 15 | 15 | 2 | none |
| Network structure (`topology`) | - | - | none | none | 3 | none |
| Case diagnosis (`diagnostic`) | - | - | none | - | 3 | none |
| Network equivalent (`equivalent`) | - | - | none | none | 3 | none |
| Representative steps (`clustering`) | - | - | - | none | 3 | none |
| Contingency analysis over time (`contingency_series`) | - | - | none | none | 2 | none |
| Optimal power flow over time (`opf_series`) | - | 6 | 6 | 8 | 3 | none |
| Available transfer capacity over time (`transfer_capacity_series`) | - | - | - | 2 | 2 | none |
| Optimal transfer capacity over time (`optimal_transfer_capacity_series`) | - | - | - | 3 | 2 | none |
| Three-phase power flow over time (`pflow_3ph_series`) | - | - | 4 | 4 | 2 | none |
| Power flow with tap changers (`tap_control`) | - | - | none | none | 3 | none |
| Power flow with conductor temperature (`line_temperature`) | - | - | none | - | 3 | none |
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
| `dcpf` | Wood and Wollenberg 3-bus | branch flows | pandapower | 3 | 2.7e-15 MW | 0.0001 MW | published | Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, the three-bus DC power flow example |
| `dcpf` | Wood and Wollenberg 3-bus | branch flows | sienna | 3 | 1.4e-14 MW | 0.0001 MW | published | Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, the three-bus DC power flow example |
| `dcpf` | Wood and Wollenberg 3-bus | branch flows | veragrid | 3 | 2.7e-15 MW | 0.0001 MW | published | Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, the three-bus DC power flow example |
| `dcpf` | Wood and Wollenberg 3-bus | bus angles | pandapower | 3 | 1e-17 rad | 1e-06 rad | published | Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, the three-bus DC power flow example |
| `dcpf` | Wood and Wollenberg 3-bus | bus angles | sienna | 3 | 4.2e-17 rad | 1e-06 rad | published | Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, the three-bus DC power flow example |
| `dcpf` | Wood and Wollenberg 3-bus | bus angles | veragrid | 3 | 2.8e-17 rad | 1e-06 rad | published | Wood and Wollenberg, Power Generation, Operation, and Control, 2nd ed., chapter 4, the three-bus DC power flow example |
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
| `investments` | four buses | loss_mw of every combination | veragrid | 8 | 6.2e-10 MW | 0.0001 MW | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `investments` | four buses | overload_score of every combination | veragrid | 8 | 1.3e-08 % | 0.002 % | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `investments` | four buses | total_score of every combination | veragrid | 8 | 1.3e-08 1 | 0.002 1 | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `investments` | four buses | voltage_score of every combination | veragrid | 8 | 7e-12 pu | 0.0001 pu | another program | AC power flows of the test, solved by scipy (tests/published/_ac.py) |
| `nodal_capacity` | Overbye 5-bus | generation each bus can take | veragrid | 5 | 1.1e-13 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `nodal_capacity` | Overbye 5-bus | generation the buses can take together | veragrid | 1 | 0 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `nodal_capacity` | Overbye 5-bus | load each bus can take | veragrid | 5 | 5.7e-14 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `nodal_capacity` | Overbye 5-bus | load the buses can take together | veragrid | 1 | 1.1e-13 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `nodal_capacity` | PGLib IEEE RTS 24-bus | generation each bus can take | veragrid | 4 | 2.3e-12 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `nodal_capacity` | PGLib IEEE RTS 24-bus | generation the buses can take together | veragrid | 1 | 1.4e-12 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `nodal_capacity` | PGLib IEEE RTS 24-bus | load each bus can take | veragrid | 4 | 8e-13 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
| `nodal_capacity` | PGLib IEEE RTS 24-bus | load the buses can take together | veragrid | 1 | 2e-12 MW | 0.02 MW | another program | DC equations and a linear program of the test, solved by numpy and scipy (tests/published/_dispatch.py) |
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
| `sim` | three buses | cost of the day ahead, copper_plate | sienna | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | cost of the day ahead, dc | sienna | 1 | 0 $ | 0.001 % | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | energy cost of the real time, copper_plate | sienna | 1 | 0 $ | 0.001 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | energy cost of the real time, dc | sienna | 1 | 4.4e-11 $ | 0.001 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | output in real time, copper_plate | sienna | 288 | 5.7e-14 MW | 0.01 MW | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sim` | three buses | output in real time, dc | sienna | 288 | 7.8e-14 MW | 0.01 MW | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `storage_dispatch` | three buses | cost | pandapower | 1 | 0 $ | 0.01 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `storage_dispatch` | three buses | cost_without | pandapower | 1 | 0 $ | 0.01 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `switching` | PowerModels case5 | branches closed | pandapower | 1 | 0 | exact | published | PowerModels.jl v0.21.7, test/ots.jl (github.com/lanl-ansi/PowerModels.jl) |
| `switching` | PowerModels case5 | cost with none open | pandapower | 1 | 1.1e-11 $/h | 0.01 $/h | another program | DC dispatch of the test for every set of open branches, scipy's HiGHS (tests/published/_dispatch.py) |
| `switching` | PowerModels case5 | least cost | pandapower | 1 | 0.05 $/h | 0.06 $/h | published | PowerModels.jl v0.21.7, test/ots.jl (github.com/lanl-ansi/PowerModels.jl) |
| `switching` | pglib5 | least cost of every set of open branches | pandapower | 1 | 0 $/h | 0.0001 % | another program | DC dispatch of the test for every set of open branches, scipy's HiGHS (tests/published/_dispatch.py) |
| `switching` | powermodels5 | least cost of every set of open branches | pandapower | 1 | 3.6e-12 $/h | 0.0001 % | another program | DC dispatch of the test for every set of open branches, scipy's HiGHS (tests/published/_dispatch.py) |
| `switching` | two buses with an angle limit | least cost at the angle limit | pandapower | 1 | 2.3e-13 $/h | 0.01 $/h | worked by hand | a line without resistance at an angle of 30 degrees, worked out in the test |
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
