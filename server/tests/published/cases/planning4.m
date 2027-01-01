function mpc = planning4
% A four-bus system made for the planning tests, small enough to solve with a program of one's
% own: a reference unit, a second unit with a set voltage, and two loads whose lines are past
% their ratings. All at 110 kV.
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
	1	3	0	0	0	0	1	1	0	110	1	1.05	0.95;
	2	1	90	25	0	0	1	1	0	110	1	1.05	0.95;
	3	1	110	35	0	10	1	1	0	110	1	1.05	0.95;
	4	2	0	0	0	0	1	1	0	110	1	1.05	0.95;
];
mpc.gen = [
	1	150	0	200	-200	1.03	100	1	300	0;
	4	50	0	100	-100	1.02	100	1	100	0;
];
mpc.branch = [
	1	2	0.02	0.08	0.02	110	0	0	0	0	1	-360	360;
	1	3	0.03	0.12	0.03	60	0	0	0	0	1	-360	360;
	2	3	0.04	0.16	0.03	50	0	0	0	0	1	-360	360;
	3	4	0.02	0.08	0.02	80	0	0	0	0	1	-360	360;
	2	4	0.05	0.20	0.04	0	0	0	0	0	1	-360	360;
];
