function mpc = islands6
% Six buses in three parts, made for these tests: 1, 2 and 3 in a ring with a double circuit,
% 4 and 5 joined to nothing that has a reference, and 6 alone behind a branch that is open.
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
	1	3	10	2	0	0	1	1	0	110	1	1.1	0.9;
	2	1	30	10	0	0	1	1	0	110	1	1.1	0.9;
	3	1	20	5	0	0	1	1	0	110	1	1.1	0.9;
	4	1	15	5	0	0	1	1	0	110	1	1.1	0.9;
	5	1	10	2	0	0	1	1	0	110	1	1.1	0.9;
	6	1	5	1	0	0	1	1	0	110	1	1.1	0.9;
];
mpc.gen = [
	1	60	0	100	-100	1	100	1	200	0;
];
mpc.branch = [
	1	2	0.01	0.1	0	100	100	100	0	0	1	-360	360;
	1	2	0.01	0.1	0	100	100	100	0	0	1	-360	360;
	2	3	0.01	0.1	0	100	100	100	0	0	1	-360	360;
	4	5	0.01	0.1	0	100	100	100	0	0	1	-360	360;
	3	6	0.01	0.1	0	100	100	100	0	0	0	-360	360;
];
