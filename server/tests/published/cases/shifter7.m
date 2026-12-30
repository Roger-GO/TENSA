function mpc = shifter7
% Seven buses made for these tests, to hold in one network what a plain example lacks: a
% phase-shifting transformer (3-4) and one off its nominal ratio (2-5) across a loop, two
% unequal parallel circuits (1-2), a branch out of service (4-6), shunts with a conductance
% (5, 6), a bus with two units (3) and one that hangs on a single line (7).
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
	1	3	20	5	0	0	1	1.04	0	230	1	1.1	0.9;
	2	1	30	10	0	0	1	1	0	230	1	1.1	0.9;
	3	2	0	0	0	0	1	1.02	0	230	1	1.1	0.9;
	4	1	60	25	0	0	1	1	0	115	1	1.1	0.9;
	5	1	50	20	1.5	12	2	1	0	115	1	1.1	0.9;
	6	1	40	10	0	-8	2	1	0	115	1	1.1	0.9;
	7	1	15	4	0	0	2	1	0	115	1	1.1	0.9;
];
mpc.gen = [
	1	100	0	150	-100	1.04	100	1	250	0;
	3	60	0	40	-3	1.02	100	1	120	0;
	3	40	0	20	-2	1.02	100	1	80	0;
];
mpc.branch = [
	1	2	0.01	0.06	0.03	150	150	150	0	0	1	-360	360;
	1	2	0.02	0.1	0.02	90	90	90	0	0	1	-360	360;
	1	3	0.015	0.08	0.04	120	120	120	0	0	1	-360	360;
	2	3	0.02	0.12	0.05	100	100	100	0	0	1	-360	360;
	2	5	0.004	0.09	0	140	140	140	0.96	0	1	-360	360;
	3	4	0.003	0.07	0	140	140	140	1.02	-6	1	-360	360;
	4	5	0.04	0.14	0.02	60	60	60	0	0	1	-360	360;
	4	6	0.03	0.11	0.02	60	60	60	0	0	0	-360	360;
	5	6	0.035	0.13	0.02	70	70	70	0	0	1	-360	360;
	6	7	0.05	0.16	0.01	40	40	40	0	0	1	-360	360;
];
mpc.gencost = [
	2	0	0	3	0.02	18	100;
	2	0	0	3	0.03	12	0;
	2	0	0	3	0.05	14	0;
];
