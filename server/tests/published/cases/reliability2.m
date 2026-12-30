function mpc = reliability2
% Two buses made for the reliability tests: units of 3, 3 and 5 MW at bus 1 and a load of 7 MW
% at bus 2, over two circuits.
mpc.version = '2';
mpc.baseMVA = 10;
mpc.bus = [
	1	3	0	0	0	0	1	1	0	33	1	1.1	0.9;
	2	1	7	1	0	0	1	1	0	33	1	1.1	0.9;
];
mpc.gen = [
	1	3	0	3	-3	1	10	1	3	0;
	1	2	0	3	-3	1	10	1	3	0;
	1	2	0	5	-5	1	10	1	5	0;
];
mpc.branch = [
	1	2	0.01	0.05	0	10	0	0	0	0	1	-360	360;
	1	2	0.01	0.05	0	10	0	0	0	0	1	-360	360;
];
