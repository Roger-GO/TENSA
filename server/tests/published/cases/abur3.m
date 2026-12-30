function mpc = abur3
% The three-bus state estimation example of A. Abur and A. Gomez Exposito, Power System State
% Estimation (Marcel Dekker, 2004), with the values pandapower's state estimation tutorial
% quotes from it. The loads and the unit play no part in an estimate from measurements.
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
	1	3	0	0	0	0	1	1	0	110	1	1.1	0.9;
	2	1	50	30	0	0	1	1	0	110	1	1.1	0.9;
	3	1	150	80	0	0	1	1	0	110	1	1.1	0.9;
];
mpc.gen = [
	1	200	0	300	-300	1	100	1	400	0;
];
mpc.branch = [
	1	2	0.01	0.03	0	0	0	0	0	0	1	-360	360;
	1	3	0.02	0.05	0	0	0	0	0	0	1	-360	360;
	2	3	0.03	0.08	0	0	0	0	0	0	1	-360	360;
];
