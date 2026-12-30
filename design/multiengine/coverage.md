# What has been checked

Written by `scripts/coverage_report.py`; do not edit. The checks are the tests in `server/tests/published`, and the workflows are the lines of `workflows.csv`.

## By analysis and engine

The number of checks against a value from outside TENSA and its engines. `none` marks an engine that has the analysis and was held to no such value, `-` one that does not have it. The last two columns count the workflows driven from end to end.

| Analysis | andes | sienna | pandapower | veragrid | By MCP or HTTP | In the page |
| --- | --- | --- | --- | --- | --- | --- |
| Power flow (`pflow`) | none | none | none | none | none | none |
| DC power flow (`dcpf`) | - | 2 | 2 | 2 | none | none |
| Eigenvalues (`eig`) | 8 | 8 | - | 8 | none | none |
| Time domain (`tds`) | 27 | 27 | - | 27 | none | none |
| Optimal power flow (`opf`) | - | none | none | none | none | none |
| Short circuit (`short_circuit`) | - | - | 8 | 5 | none | none |
| Network matrices (`matrices`) | - | none | none | none | none | none |
| Continuation power flow (`cpf`) | none | - | - | none | none | none |
| State estimation (`se`) | none | - | none | none | none | none |
| Contingency analysis (`contingency`) | - | none | none | none | none | none |
| Unbalanced short circuit (`unbalanced_fault`) | - | - | 34 | 22 | none | none |
| Three-phase power flow (`pflow_3ph`) | - | - | 9 | 21 | none | none |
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
| Harmonic power flow (`harmonics`) | - | - | - | 18 | none | none |
| Electromagnetic transients (`emt`) | - | - | - | 6 | none | none |
| Small-signal analysis of the EMT model (`emt_eig`) | - | - | - | 6 | none | none |
| Balance of the case (`inputs_analysis`) | - | - | - | none | none | none |
| Investment evaluation (`investments`) | - | - | - | none | none | none |
| Multi-stage stochastic dispatch (`sddp`) | - | - | - | none | none | none |
| Overcurrent protection (`protection`) | - | - | 15 | 15 | none | none |
| Network structure (`topology`) | - | - | none | none | none | none |
| Case diagnosis (`diagnostic`) | - | - | none | - | none | none |
| Network equivalent (`equivalent`) | - | - | none | none | none | none |
| Representative steps (`clustering`) | - | - | - | none | none | none |
| Contingency analysis over time (`contingency_series`) | - | - | none | none | none | none |
| Optimal power flow over time (`opf_series`) | - | none | none | none | none | none |
| Available transfer capacity over time (`transfer_capacity_series`) | - | - | - | none | none | none |
| Optimal transfer capacity over time (`optimal_transfer_capacity_series`) | - | - | - | none | none | none |
| Three-phase power flow over time (`pflow_3ph_series`) | - | - | 4 | 4 | none | none |
| Power flow with tap changers (`tap_control`) | - | - | none | none | none | none |
| Power flow with conductor temperature (`line_temperature`) | - | - | none | - | none | none |
| Modes from a simulation (`ring_down`) | - | - | - | 2 | none | none |
| Order of protection operations (`protection_sequence`) | - | - | - | 20 | none | none |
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
| `ring_down` | WSCC 9, classical | frequencies of the swing modes | veragrid | 2 | 0.002 rad/s | 0.1 % | published | NPTEL 108107028 Computer Aided Power System Analysis (IIT Roorkee), module 6, lecture 8, table 6.27, https://archive.nptel.ac.in/content/storage2/courses/108107028/module6/lecture8/lecture8.pdf |
| `ring_down` | WSCC 9, classical | real parts of the swing modes | veragrid | 2 | 3.9e-05 1/s | 0.002 1/s | published | NPTEL 108107028 Computer Aided Power System Analysis (IIT Roorkee), module 6, lecture 8, table 6.27, https://archive.nptel.ac.in/content/storage2/courses/108107028/module6/lecture8/lecture8.pdf |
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
