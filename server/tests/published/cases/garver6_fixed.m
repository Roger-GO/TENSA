function mpc = garver6_fixed
% Garver's six-bus expansion planning system (L. L. Garver, Transmission network estimation
% using linear programming, IEEE Trans. PAS, 1970) as later papers give it: the reactances and
% the ratings of table IV of arXiv 1907.04775 and of table A3 of MDPI Electricity 7(3), 109,
% where the two differ (branches 2-3 and 3-5) those of the second. Loads of 80, 240, 40, 160
% and 240 MW. Without redispatch: the units at buses 1, 3 and 6 are held at 50, 165 and
% 545 MW. Bus 6 has no line yet.
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
	1	3	80	0	0	0	1	1	0	230	1	1.1	0.9;
	2	1	240	0	0	0	1	1	0	230	1	1.1	0.9;
	3	2	40	0	0	0	1	1	0	230	1	1.1	0.9;
	4	1	160	0	0	0	1	1	0	230	1	1.1	0.9;
	5	1	240	0	0	0	1	1	0	230	1	1.1	0.9;
	6	2	0	0	0	0	1	1	0	230	1	1.1	0.9;
];
mpc.gen = [
	1	50	0	500	-500	1	100	1	50	50;
	3	165	0	500	-500	1	100	1	165	165;
	6	545	0	500	-500	1	100	1	545	545;
];
mpc.branch = [
	1	2	0	0.4	0	100	0	0	0	0	1	-360	360;
	1	4	0	0.6	0	80	0	0	0	0	1	-360	360;
	1	5	0	0.2	0	100	0	0	0	0	1	-360	360;
	2	3	0	0.2	0	100	0	0	0	0	1	-360	360;
	2	4	0	0.4	0	100	0	0	0	0	1	-360	360;
	3	5	0	0.2	0	100	0	0	0	0	1	-360	360;
];
