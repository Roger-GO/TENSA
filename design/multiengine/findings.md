# Findings from running every analysis end to end

Written while each analysis was run through MCP and by hand in the page. A defect is fixed when it is found and is not listed here. This list is what remains worth planning: what would make TENSA easier, faster or easier to reach. Each entry says where it was seen.

Size: S is a day or less, M a few days, L a week or more.

## Easier to use

| # | Finding | Where | Proposal | Size |
|---|---|---|---|---|
| E1 | A table with one unknown column (the pick-up current of 40 relays) is filled one cell at a time. | Overcurrent protection, order of protection operations | Fill a whole column from its header, and paste from a spreadsheet. | S |
| E2 | Costs, ramp rates, minimum times and ratings can be given to a unit or a branch in the form, in the Generators table and by an agent. A new unit starts without them, so an analysis that needs costs still sends the user to each unit. | Systems built in TENSA | Offer usual costs by kind of unit, for all units at once. | S |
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
| E18 | A list of disturbances says "Toggle Line Line_2 at t=1.083s". | Disturbances | "Line 5-7 opens at 1.0833 s", with the names of the buses and all the digits. | S |
| E19 | The events a case file brings can be seen and not switched off, moved or deleted in the page. The server can do all three. | Disturbances | The same row and buttons as for the ones the user adds. | S |
| E20 | A reference such as the exciter a stabiliser acts on (`avr`) or a remote bus (`busr`) is read-only in the Inspector. | Inspector | A picker of the elements it can name, as in the form that adds one. | S |
| E21 | Motors, switched shunts of more than one kind and renewable plants have no symbol on the diagram. | Diagram | Draw them on their bus. | M |
| E22 | A new system is always 60 Hz on 100 MVA. | Blank system | Ask for the two when it is made, with these as the usual values. | S |
| E23 | The three shares of a ZIP load are typed one by one, and a total other than 100 % is refused after the fact. | Load form | Show the total while typing, and fill the last share. | S |
| E24 | "Trip or reconnect" starts at 1 s even when another event is scheduled for that time. | Disturbances | Take the time after the last event. | S |
| E25 | A plot of a flat signal has one tick on its axis, and a run of many machines has a legend larger than the plot. | Plots | At least three ticks, and a legend that folds. | S |
| E26 | A run that a reload or another case ended is not mentioned. | Results section | A row that says it was ended, and why. | S |
| E27 | Stop on a Sienna run throws away what it had computed. | Time-domain simulation | Keep the part up to there, as the other engines do. | M |
| E28 | A machine's power factor is needed for a fault study and the user has to know to set it. | Short circuit in pandapower | Take the usual value for the kind of machine, marked as assumed. | S |
| E29 | ANDES JSON and pandapower exports get the same file name. | Export | Put the format in the name. | S |
| E30 | The list of signals of a time-domain run takes most of the panel. | Time-domain simulation | Group it and leave it folded, with a search. | S |
| E31 | ANDES runs a GENSAL as a GENROU whose q axis has a small second reactance, which is close and not the same. | Dynamics in ANDES | Pick the stand-in constants that give the least error in the first swing, and say how large it is. | M |
| E32 | A unit on a bus that a file calls a load bus gives its stated reactive power and holds no voltage. A message says so. The way to have it hold one is to type a voltage set point, which nothing on the page says. | Generator form, Generators table | A switch "Holds the voltage of its bus" on the unit. | S |
| E33 | The constants of a machine or a controller are typed one by one, with no usual values and no paste. | Add element form | Fill in usual values for the kind and the rating, marked as assumed, and take a pasted row of a spreadsheet or a .dyr record. | M |
| E34 | The form of a GENSAL says "pu, machine base" and has no field for that base, which is the rating of the generator it is on. | Add element form | Show the rating it will use beside the unit. | S |
| E35 | The input signals of a stabiliser are numbers (IC1, IC2) with nothing to say what each number is. | Add element form | A list of the signals by name. | S |
| E36 | The search of the palette keeps its text after an element was added. | Components palette | Clear it. | S |
| E37 | What an engine ran as another model is told in Messages and not beside the results. | Results section | The same line in the notes of the run. | S |
| E38 | A generator that a machine takes over in a run is shown as off (u = 0) in its table after it. | Generators table | Show the state the case has. | S |
| E39 | The page offers a new system while a case is still loading. | Diagram | Wait for the case. | S |
| E40 | A comparison counts the elements where two engines differ and leaves the reason to the notes at the end. Two fault methods differ by 5 to 9 % by what they are. | Comparison of results | One line under the count that says why when the methods differ, such as IEC 60909 against the voltages of the power flow. | S |
| E41 | The IEEE 39 file of ANDES gives a 1,040 MVA machine a subtransient reactance of 0.008, so a fault at its bus comes to 137,000 MVA. Nothing on the page finds that odd. | Case diagnosis, short circuit | Name the constants outside the usual range of their kind when a case is opened, with the range beside each. | M |
| E42 | Set points are typed in per unit of the system base only, beside results in MW. | Loads and Generators tables | Let a cell take MW and MVAr, with the unit of the column to choose. | M |
| E43 | An engine that lacks data of the case can be ticked and run: VeraGrid takes 34 s to refuse what the panel above it already lists. | Analysis tab | Say so on the engine's own row before the run, with the button that fills the values in. | S |
| E44 | The note on old results does not name the change they are older than, and stays when the change is undone. | Results section | Name the change, and take the note away once the case is again what the results are of. | S |
| E45 | A small system opens at a third of its size, with a note that it is too small to read. | Diagram | Lay a small system out wide, and open it at full size where it fits. | M |
| E46 | Running several analyses again after a change takes one press each. | Results section | Run again everything that is older than the case. | S |
| E47 | Building a feeder by hand, the forms ask in per unit of 100 MVA under short names (p0, q0, Vn), where the case holds MW, MVAr and kV. | Add element, drafts, Properties | Ask in the words and units of the TENSA case. Planned as unit page3. | L |
| E48 | A line is known by its ohms per km and its length, and has to be worked out in per unit. | Add line | Take ohm/km and km, and show the per unit. Planned as page3. | M |
| E49 | A new transformer starts with a tap of 1.05, which moves the voltage by 5 %. | Add transformer | Start at 1. Being fixed. | S |
| E50 | Results list the key of an element (bus:3) and not the name it was given (Mill). | Every table of results | Show the name beside the key. Planned as page3. | M |
| E51 | The diagram rearranges itself at each branch added, so the bus one was about to click has moved. | Diagram | Leave what has a place where it is. Planned as page3. | M |
| E52 | Searching for "power flow" leaves the list scrolled past the analysis of that name. | Analysis tab | Go to the best match. Planned as page3. | S |
| E53 | A system built from scratch stays "Blank system" after it is saved, and its file is a copy. | Save | Make the saved file the open case. Planned as page3. | M |
| E54 | The suggestions for missing values are taken one column at a time, and the second column is out of sight, so a filled form still reads "Needs 2 values". | What an analysis needs | One button that takes every suggestion, and no column out of sight. Planned as page3. | S |
| E55 | When one engine stops early the page still reads "agrees within the tolerances", without saying up to when. | Comparison of time-domain runs | Say up to which time the two were compared. Planned as page3. | S |
| E56 | An outage that leaves the whole load without supply was listed as solved with no violations. | Contingency analysis | Done: the load and the buses each outage leaves without supply are in the table. A next step is to sort by them and to draw them on the diagram. | S |
| E57 | A dispatch with no solution says "did not converge", and nothing says which limit stands in the way. | Optimal power flow | Name the limits that cannot all be kept, from the solution of the relaxed problem. | M |
| E58 | Searching the 160 kinds finds the match, and it stays inside a closed list that still shows the kind chosen before. | Add element | List what was found under the search box, with one press or Enter to take it. | S |
| E59 | A machine asks for its rated power although the generator it belongs to has one. | Add machine, converter | Start from the rating of the generator, as the voltage starts from the bus. | S |
| E60 | One machine form asks for the inertia H and the other for M, which is twice H. | Add machine | Ask for H everywhere and show M beside it. | S |
| E61 | The columns of a table of outages are too narrow to tell the elements apart. | Contingency results | Wide enough for the name of the element. Planned as page3. | S |
| E62 | The first run on Sienna took 161 s while the machine was busy, and the three other engines had answered after half a second. | Every comparison with Sienna | See F3. Until then say in the list of engines that the first run takes minutes. | S |
| E63 | A converter form asks for the generator it stands for although the chosen bus has only one. | Add converter | Choose it, as for a machine. Planned as page3. | S |
| E64 | Ticking an engine moves the list of engines, so the next click lands on something else. | Analysis pane | Keep what an engine still needs under the list. Planned as page3. | S |
| E65 | A wind farm with its converter and no controls was offered the inertia of a classical machine. | Every dynamic analysis | Say which control is missing beside the converter. Being done with the maps to Sienna and VeraGrid. | M |
| E66 | The flags of the converter controls are bare numbers under short names (PFFLAG, VFLAG, QFLAG, PQFLAG). | Add converter control | Choices in words, such as "holds reactive power" and "holds voltage". | M |
| E67 | A wind farm takes three forms, one after the other, and each has to be found by its model name. | Building a system | One "wind farm" and one "solar plant" that add the converter and its controls with usual values, to change afterwards. | M |
| E68 | The impedance, the rating and the nameplate of a transformer are in two parts of its form. | Add transformer | One part for the nameplate. | S |
| E69 | Adding an element arranges the diagram again, so what was built moves away from where it was. | Building a system | See E51. | M |
| E70 | When one engine finds no solution, the comparison says it differs by 100 % and lists every step as answered differently. | Every comparison | Say first that the engine found no solution and compare the others with each other. | S |
| E71 | The forms of the continuation power flow and the state estimation change shape when a second engine is ticked, and the options are not the same ones. | Analysis pane | One form for one engine or several. | M |
| E72 | Two quantities of one table can be cut to the same text ("Buses at the nose, volt..."). | Differences table | Wrap the name. | S |
| E73 | The price of a unit is asked for in the pane of an analysis but the case is not marked as changed, so it is easy to close without saving it. | Filling what an analysis needs | Say beside the filled values that they are in the case and not yet in its file. | S |
| E74 | Hiding the list of analyses and showing it again forgets what was searched for, so the row under the pointer is another analysis. | Analysis pane | Keep the search. | S |
| E75 | Two engines that commit two units of the same bus, limits and cost the other way round are reported as differing by 49 % and answering six entries differently, though the cost is the same within 0.003 %. | Unit commitment, optimal power flow | Compare units that are alike as a group, and say that they are. | M |
| E76 | A file put into the workspace folder by another program shows only after the page is loaded again. | Project tab | Read the folder again when the window gets the focus, and a button for it. | S |
| E77 | A cascade that ends with no solution is shown as an analysis that did not converge. It is the answer: the network does not survive. | Cascading outages | Say "The network has no operating point after stage 4" and the load that was cut off until then. | S |
| E78 | The equivalent has two choices named Ward, one for every engine and one for VeraGrid alone. | Network equivalent | One choice, with the ones an engine lacks greyed out. | S |
| E79 | The areas chosen for one transfer analysis have to be chosen again for the next. | Transfer capacity | Carry fields of the same name and meaning over. | S |
| E80 | An expansion study that finds no line worth building says only that nothing was built, and its chart cuts the label of the vertical axis. | Transmission expansion | Say "The network serves its load without a new line". | S |
| E81 | A list of rows (relays without a rating, for one) has to be filled cell by cell, twenty times the same number. | Every option with rows | "Set for all rows" on the head of a column. | S |
| E82 | A load split evenly over the phases is shown as 0.334, 0.333, 0.333. | Three-phase studies | Keep the exact third and round only what is shown. | S |
| E83 | The help of a choice explains all its values at once, by the names the server has for them ("dpr", "ward"). | Every option with a choice | A line of help for each value, shown for the one that is chosen, in the words of the page. | M |
| E84 | Buses a generator holds show a deviation of 1e-14 in a probabilistic power flow. | Probabilistic power flow | Show a number that is rounding noise as 0. | S |
| E85 | The modes of zero frequency come first in a table of modes, before the ones a person looks for. | Eigenvalues, small-signal of the waveform model | Put them last, with one line that says what they are. | S |
| E86 | The overcurrent study of a case without line ratings waits for the pick-up current of every relay and does not say it could take them from a rating. | Protection | Offer to fill the ratings, then the relays from them. | S |
| E87 | What one engine cannot take of a plant control is a paragraph of nine parameter names in the pane. | Eigenvalues, time domain | One sentence ("VeraGrid has no equation for the plant control of Harbour wind") with the list behind "More". | S |
| E88 | A diagnosis or a search for overloads that finds nothing shows an empty table. | Case diagnosis, candidates against overloads | "Nothing was found" in place of the table. | S |
| E89 | Three engines that agree to ten digits are said to be "no further apart than 0.00000008 %". | Every comparison | "The same in the first nine digits", or just "the same". | S |
| E90 | Candidate lines and the rows of results go by keys (branch:3-4-1) where the line has a name. | Planning, protection | The name first, the key beside it. | S |
| E91 | "Add all 7" puts the seven relays in a second time when they are there, and the run is then refused for two relays at one place. | Options with rows from the case | Leave out what is there already, and hide the button when all are. | S |
| E92 | The first run of an engine in a session takes 20 to 100 s, most of it the engine starting: 89 s for a matrix of six buses in Sienna, 1 s the next time. | Every analysis, first run | Start an engine when its box is ticked, and say "starting Sienna" apart from "calculating". | M |
| E93 | The button "Run optimal power flow with another aim" is wider than the right panel at 1280 px. | Analysis panel | Let the text wrap, or write "Run". | S |
| E94 | What an engine lacks stands twice, in the form and in red over the results, a paragraph each time; the engine is ticked although its need is known. | Any analysis with several engines | First sentence and "More"; leave the engine out until its need is met, and say so. | S |
| E95 | Ten values typed in took a system built by hand from 39 to 47 ready analyses: costs, areas and one reactance. Each was asked for in the analysis where it was missing. | Filling what is missing | One list of everything the case could still be given, with how many analyses each value opens. | M |
| E96 | A dispatch or an optimal power flow of one period that has no solution says only that. A commitment of the same system now says how much load is missing, where and when. | Dispatch, optimal power flow | Solve it again with load that may go unserved, and say how much, at which bus and past which limit. | M |
| E97 | The elements an analysis offers for an option list those out of service with the others, and the run then refuses them. | Load that steps, branch to trip, bus to fault | Done: every list an element is picked from has what is in service first and says "out of service" after the rest, for an option, a row of a table, a bus and a disturbance. The server says it of each element by the rule the runs go by, so what stands on a bus that is off is marked as well. "Add all" takes only what is in service. | S |
| E98 | A short circuit in pandapower and in VeraGrid differs by 10 to 15 % on every system, because one follows IEC 60909 with its voltage factor and the other starts from the solved voltages. Both say so in a note of several lines. | Unbalanced fault, short circuit, protection | One line beside the comparison: "two methods, a difference of about 10 % is expected". | S |
| E99 | A grid saved by VeraGrid with dynamic models opens in TENSA without them; the note says they are kept and not in the case. The way out, from TENSA to the file, has them. | Opening a VeraGrid file | Read the models TENSA knows back out of the file, by the names of their blocks. | L |
| E100 | An optimal power flow with no solution now says which part of the network cannot carry its loads. It says nothing yet of a branch rating or a voltage limit that is the cause. | Optimal power flow | Solve it again with each kind of limit loosened and name the one that gives a solution. | M |
| E101 | An analysis that was not started leaves the result of another one on screen, and the message says how many fields need a value without naming one. | Analysis panel | Name the field and put the cursor in it; say over the results which analysis they are of. | S |
| E102 | An empty system shows a red line for each of its analyses, and a study that needs the network twice says so twice. | Analysis list | One sentence, "Add a bus first", in place of the list of needs. | S |
| E103 | The forms of machines, exciters and governors show the names of the parameters as they are in a data sheet (syn, Sn, xd1) with no words beside them. | Add element | The name in words first and the symbol after it, as the bus and line forms have. | M |
| E104 | The first dynamic study in Sienna took 180 s on a five-bus system and the second 20 s: Julia compiles the first time. | Sienna | A compiled image made at installation, or the compilation in the background once a case with dynamic models is open. | L |
| E105 | A run in which machines lose step ended with a word of failure in one engine and with no word in the others. | Time domain | Done in the server for every engine alike: the time and the units. The page shows it above the results. | S |
| E106 | Sienna held a grid connection or a battery at 0 MW where the case lets it take power, and VeraGrid held the angles of two joined reference buses in a dispatch, which cost 5 % more on a small works. | Optimal power flow, unit commitment, operation over a day | Done: one rule for every engine (`one_reference.py`), and a unit goes down to its own lower limit. | M |
| E107 | A network with two joined reference buses is solved by three engines, and Sienna refuses its power flow once it has started. | Power flow, dynamics | Done: said before the run, with the buses to change (see `needs.py`). | S |
| E108 | The areas of the buses were filled in with one button and the study then offered them by name with their load. This is the way every missing value should be asked for. | Transfer capacity | Keep it as the model for the other studies. | - |
| E109 | "Make a profile" made 24 values for a study that takes 96, and the study said so only after its engine had started. | Day-ahead and real-time operation | Done: an option says that it takes a day of steps and how long they are; the maker follows it and the count is checked before the run. | S |
| E110 | While a study runs again, the results section goes on showing the last answer, a failed one too, with nothing that says a new one is on its way. | Results section | Say over it that the study is running, with the engine and the time so far. | S |
| E111 | A unit that takes power as well as giving it, with a quadratic cost, was priced at one slope by VeraGrid in a commitment, and refused in the stochastic dispatch. | Unit commitment, stochastic dispatch | Done: straight pieces from zero to both ends of the range. | M |
| E112 | A need offered to change the type of a bus, and the fill refused the value it had offered. | What an analysis needs | Done, with a test that sends what is suggested. | S |
| E113 | A PSS/E or MATPOWER file is right and is read as another system by ANDES or VeraGrid on their own (lines on 100 MVA, machines at 60 Hz, units of fixed reactive power, loads that follow the voltage, ids with letters), and the export did not say so. | Export the case | Done: one sentence for each program, shown only where its own power flow would differ, with the format to take instead. | S |
| E114 | A VeraGrid grid holds the dynamic models as equations, so TENSA finds no models in one it wrote itself. The export did not say so. | Export the case | Said now. Later: keep TENSA's own records in the file's comments, so that it comes back whole. | M |
| E115 | The metadata file beside a Sienna system can be picked as a dynamic data file, and is then refused with a sentence about PSS/E. | Open a case | Say that the file goes with the system of the same name and is read with it, or leave it out of the list. | S |
| E116 | A clean export closes the dialog and shows the file in the list; one with something to say stays open with Cancel and Export, which reads as if nothing had been written yet. | Export the case | Done: a file with something to say and one without end the same way. The dialog names what was written, with the notes where there are any, and has one button, Close. Another format or name brings Export back. | S |
| E117 | Two units on the reference bus, one with a stated output: ANDES gave 0.667 and 1.2 MW, the other engines 0.333 and 1.533 MW, all with the same voltages. Which unit meets the balance was known only from ANDES's own kinds. | Power flow | Done: the case decides, by one rule for every engine. A unit with a stated output keeps it, those with none cover the rest, and where all have one they share evenly. | M |
| E118 | The form of a battery speaks of `p0` and `v0` of its generator and tells the user to keep the rating at the system base, which is how one engine works. Its lists are wider than the panel and give it a scroll bar. | Add an element | Ask for the power in MW on the battery's own rating and convert. Cut long names in a list to its width. | S |
| E119 | After another group is chosen the Kind list still offers the kind picked before, from the old group. The battery is only under Storage, where nobody who looks under Distributed resources finds it. | Add an element | Empty the kind with the group; list the battery in both. | S |
| E120 | The legend covers a part of the diagram of a small system. | Diagram | Keep room for it when the diagram is fitted, as for the zoom buttons. | S |
| E121 | After the page was loaded again, a system built by hand came back whole and yet every analysis said it needs a network: the first reading of the needs began before the edits were back, and its answer stayed. | Reload of the page | Done: a reading that is still on its way when the edits are back is dropped and made again. | S |
| E122 | A run whose models cannot take up the power flow said so without a name, and the modes of such a case said nothing at all. | Time domain, eigenvalues | Done in ANDES: both name the model or the unit, what the power flow has the unit give and the limit it is past. Later: offer it as a check before the run, and a button that holds the reactive limits. | M |
| E123 | VeraGrid was offered for a case with a dynamic model it lacks, and failed after it had started. | Time domain, eigenvalues | Say it before the run, with the switch the other engines have to leave such models out. In hand. | M |
| E124 | Sienna runs a unit whose model it lacks at the power it starts from, and refuses the same unit when it has no dynamic model at all. | Time domain, eigenvalues | Offer the same choice for a unit without a model: run it at the power it starts from, said in the notes and before the run. | M |
| E125 | The result of an optimal power flow does not say which units are at a limit, so a cost that is higher than expected has to be worked out by hand. | Optimal power flow, unit commitment | Mark the units at their lowest or highest output, and the branches at their ratings, in the table. | S |
| E126 | The storage studies suggested a battery of 20 MW whatever the size of the system, and an area of 2.6 MW was called 3 MW. | Dispatch with storage, transfer capacities | Done: a tenth of the load for four hours; three figures under 100 MW. | S |
| E127 | The loads in the form of the modes from a simulation are called "As-case", in the other forms "As the case says". | Modes from a simulation | One wording. | S |
| E128 | A power flow of a network with no stored voltages behind a phase shift ended at a false low voltage in ANDES and Sienna, or found nothing. | Power flow, and every study that starts from one | Done: every engine starts at the voltages of the case, or at the angles of a linear flow where it has none, and tries once more from the network alone when that fails. | M |
| E129 | ANDES adds 1e-8 pu to each line, and takes a load outside 0.8 to 1.2 pu as an impedance, which no other engine does and the case does not say. | Power flow and what follows it in ANDES | Done: both are taken out. A load has a voltage range where the case gives it one. | M |
| E130 | Buses a closed switch joins in a pandapower file become one bus. The notes on opening say so, but the switch cannot be opened in TENSA and the names of the joined buses are only in the note. | Opening pandapower files | Keep the switch as an element (the catalogue has `Jumper`) that can be opened and closed. | L |
| E131 | A pandapower file gives its external grid a short-circuit power, and the short circuit was refused for want of a machine reactance. | Short circuit, protection, unbalanced fault | Done: the grid has the impedance of that power, and a unit can be given its rated power factor (1 for a grid). To add: let a person give a grid connection its short-circuit power and R/X in the element form, instead of a reactance. | M |
| E132 | The optimal power flow in pandapower held a transformer to its rating without its charging, so its loading came out up to 5 % over. | Optimal power flow | Done: the limit is on the power at the ends of the branch, charging included. | S |
| E133 | A pandapower file with no highest loading runs without branch limits in pandapower and with them in TENSA, and the costs differ. | Optimal power flow | Done: said when the file is opened. To add: a choice to run without the ratings. | S |

## Faster

| # | Finding | Where | Proposal | Size |
|---|---|---|---|---|
| F1 | The first VeraGrid run of some studies takes 50 to 90 s, the next one 2 s. | Harmonics, sigma, continuation | Compile in the background once the case is open. | M |
| F2 | Choosing an analysis that ANDES lacks preselects Sienna and starts Julia, which takes 2 to 3 GB. | Analysis tab | Preselect the lightest engine that has it, and start Julia only on a run. | S |
| F3 | The first dynamic run in Sienna takes about 2.5 minutes, most of it Julia compiling, and the page says only that it is still running. | Time domain and eigenvalues in Sienna | Ship a compiled system image, or compile when the engine is picked. Say what is being waited for. | L |
| F4 | The progress of an engine is one text for the whole run. | Every long run | Name the phase: reading, compiling, power flow, simulating, with the simulated time. | S |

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
| D3 | Unit commitment and the day in two stages leave shunt conductance and phase shifters out in Sienna. | Sienna | Done: both are in unit commitment and in the day in two stages; only the flows by PTDF still refuse a phase shifter, by its name. | M |
| D4 | Sienna has one row for two circuits between the same buses in its PTDF and LODF. | Network matrices | Split the row by the susceptance of each circuit. | S |
| D5 | An IEEEST on anything but the rotor speed runs in ANDES and is refused in Sienna, whose stabiliser does not start from it or measures something else. | Dynamics | Report it to PowerSimulationsDynamics. | S |
| D6 | ANDES by itself stops when some faults clear, and after others leaves a bus at zero volts and reports the run as solved. On IEEE 39 a fault of three cycles at bus 19 is enough. | Time domain | Done in TENSA: every step is checked and solved again. Report it to ANDES with the two cases of `test_faults_that_clear.py`. | S |
