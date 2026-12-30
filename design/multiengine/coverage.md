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
| Unit commitment (`uc`) | - | 9 | - | 6 | none | none |
| Day-ahead and real-time operation (`sim`) | - | 6 | - | - | none | none |
| Available transfer capacity (`transfer_capacity`) | - | - | - | 7 | none | none |
| Optimal transfer capacity (`optimal_transfer_capacity`) | - | - | - | 3 | none | none |
| Probabilistic power flow (`stochastic_pflow`) | - | - | - | none | none | none |
| Reliability (`reliability`) | - | - | - | 6 | none | none |
| Cascading outages (`cascade`) | - | - | - | 4 | none | none |
| Hosting capacity (`nodal_capacity`) | - | - | - | 8 | none | none |
| Sigma analysis (`sigma`) | - | - | - | none | none | none |
| Harmonic power flow (`harmonics`) | - | - | - | none | none | none |
| Electromagnetic transients (`emt`) | - | - | - | none | none | none |
| Small-signal analysis of the EMT model (`emt_eig`) | - | - | - | none | none | none |
| Balance of the case (`inputs_analysis`) | - | - | - | none | none | none |
| Investment evaluation (`investments`) | - | - | - | 4 | none | none |
| Multi-stage stochastic dispatch (`sddp`) | - | - | - | 4 | none | none |
| Overcurrent protection (`protection`) | - | - | none | none | none | none |
| Network structure (`topology`) | - | - | none | none | none | none |
| Case diagnosis (`diagnostic`) | - | - | none | - | none | none |
| Network equivalent (`equivalent`) | - | - | none | none | none | none |
| Representative steps (`clustering`) | - | - | - | none | none | none |
| Contingency analysis over time (`contingency_series`) | - | - | none | none | none | none |
| Optimal power flow over time (`opf_series`) | - | 6 | 6 | 8 | none | none |
| Available transfer capacity over time (`transfer_capacity_series`) | - | - | - | 2 | none | none |
| Optimal transfer capacity over time (`optimal_transfer_capacity_series`) | - | - | - | 3 | none | none |
| Three-phase power flow over time (`pflow_3ph_series`) | - | - | none | none | none | none |
| Power flow with tap changers (`tap_control`) | - | - | none | none | none | none |
| Power flow with conductor temperature (`line_temperature`) | - | - | none | - | none | none |
| Modes from a simulation (`ring_down`) | - | - | - | none | none | none |
| Order of protection operations (`protection_sequence`) | - | - | - | none | none | none |
| Candidates against overloads (`candidate_investments`) | - | - | - | 4 | none | none |
| Choice of conductors (`conductor_choice`) | - | - | - | 10 | none | none |
| Optimal power flow with another aim (`opf_aims`) | - | - | 25 | - | none | none |
| Optimal transmission switching (`switching`) | - | - | 6 | - | none | none |
| Transmission expansion (`expansion`) | - | - | 8 | - | none | none |
| Dispatch with storage (`storage_dispatch`) | - | - | 2 | - | none | none |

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
| `expansion` | PowerModels case3_tnep | cost of the lines at 30 degrees | pandapower | 1 | 0 | 0.001 | published | PowerModels.jl v0.21.7, test/tnep.jl (github.com/lanl-ansi/PowerModels.jl) |
| `expansion` | PowerModels case3_tnep | cost of the lines at 60 degrees | pandapower | 1 | 0 | 0.001 | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `expansion` | garver6 | cost of the lines | pandapower | 1 | 0 M$ | 0.001 M$ | published | Zhang et al., Transmission expansion planning using an AC model, table VI, the DC model (optimization-online.org/wp-content/uploads/2013/01/3722.pdf) |
| `expansion` | garver6 | cost of the lines, own program | pandapower | 1 | 0 M$ | 0.001 M$ | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `expansion` | garver6 | lines built | pandapower | 1 | 0 | exact | published | Zhang et al., Transmission expansion planning using an AC model, table VI, the DC model (optimization-online.org/wp-content/uploads/2013/01/3722.pdf) |
| `expansion` | garver6_fixed | cost of the lines | pandapower | 1 | 0 M$ | 0.001 M$ | published | arXiv 1412.6961, section 3, Garver's system without redispatch |
| `expansion` | garver6_fixed | cost of the lines, own program | pandapower | 1 | 0 M$ | 0.001 M$ | another program | mixed-integer program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `expansion` | garver6_fixed | lines built | pandapower | 1 | 0 | exact | published | arXiv 1412.6961, section 3, Garver's system without redispatch |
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
| `reliability` | three units and two circuits | ens_mwh of a year, generation_adequacy | veragrid | 1 | 0.59 MWh | 2.8 MWh | worked by hand | expectation and standard error of the two-state chain of each element in whole hours, worked out in the test over all the states |
| `reliability` | three units and two circuits | ens_mwh of a year, grid | veragrid | 1 | 0.098 MWh | 3.3 MWh | worked by hand | expectation and standard error of the two-state chain of each element in whole hours, worked out in the test over all the states |
| `reliability` | three units and two circuits | lole_h of a year, generation_adequacy | veragrid | 1 | 0.36 h | 2.3 h | worked by hand | expectation and standard error of the two-state chain of each element in whole hours, worked out in the test over all the states |
| `reliability` | three units and two circuits | lole_h of a year, grid | veragrid | 1 | 0.014 h | 0.48 h | worked by hand | expectation and standard error of the two-state chain of each element in whole hours, worked out in the test over all the states |
| `reliability` | three units and two circuits | lolf of a year, generation_adequacy | veragrid | 1 | 0.011 1/a | 0.084 1/a | worked by hand | expectation and standard error of the two-state chain of each element in whole hours, worked out in the test over all the states |
| `reliability` | three units and two circuits | lolf of a year, grid | veragrid | 1 | 0.0093 1/a | 0.034 1/a | worked by hand | expectation and standard error of the two-state chain of each element in whole hours, worked out in the test over all the states |
| `sddp` | three buses | cost, dc | veragrid | 1 | 3.6e-12 $ | 0.01 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sddp` | three buses | cost, no_limits | veragrid | 1 | 3.6e-12 $ | 0.01 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sddp` | three buses | lower_bound, dc | veragrid | 1 | 3.6e-12 $ | 0.01 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
| `sddp` | three buses | lower_bound, no_limits | veragrid | 1 | 3.6e-12 $ | 0.01 % | another program | linear program of the test, solved by scipy's HiGHS (tests/published/_dispatch.py) |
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

## Workflows driven from end to end

| Date | Way | System | Analysis | Engines | What was done | Result |
| --- | --- | --- | --- | --- | --- | --- |
