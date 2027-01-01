function mpc = two2
% A load at the end of a lossless line, made for formulas that can be worked out by hand.
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
	1	3	0	0	0	0	1	1	0	110	1	1.1	0.9;
	2	1	80	30	0	0	1	1	0	110	1	1.1	0.9;
];
mpc.gen = [
	1	80	0	500	-500	1	100	1	500	0;
];
mpc.branch = [
	1	2	0	0.2	0	200	200	200	0	0	1	-360	360;
];
