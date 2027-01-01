function mpc = operation3
% A three-bus system made for these tests, small enough to solve with a program of one's own:
% three units with a least output, a cost of running, starting and stopping, and ramp rates
% in MW per minute (RAMP_AGC, column 17); three lines, which all have a rating.
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
	1	3	0	0	0	0	1	1	0	230	1	1.1	0.9;
	2	2	60	0	0	0	1	1	0	230	1	1.1	0.9;
	3	2	120	0	0	0	1	1	0	230	1	1.1	0.9;
];
mpc.gen = [
	1	100	0	200	-200	1	100	1	200	40	0	0	0	0	0	0	0.7	0	0	0	0;
	2	50	0	200	-200	1	100	1	120	20	0	0	0	0	0	0	0.5	0	0	0	0;
	3	30	0	200	-200	1	100	1	80	10	0	0	0	0	0	0	0	0	0	0	0;
];
mpc.gencost = [
	2	900	0	2	12	300;
	2	300	50	2	25	150;
	2	60	0	2	45	60;
];
mpc.branch = [
	1	2	0	0.1	0	90	0	0	0	0	1	-360	360;
	1	3	0	0.2	0	80	0	0	0	0	1	-360	360;
	2	3	0	0.2	0	60	0	0	0	0	1	-360	360;
];
