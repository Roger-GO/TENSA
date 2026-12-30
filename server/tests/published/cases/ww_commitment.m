function mpc = ww_commitment
% The four units of the unit commitment example of A. J. Wood and B. F. Wollenberg, Power
% Generation, Operation, and Control, chapter 5, at fuel of 2 $/MBtu: incremental heat rates
% of 10440, 9000, 8730 and 11900 Btu/kWh, no-load costs of 213, 585.62, 684.74 and 252 $/h,
% and the start-up costs of a hot unit. The load is the one of hour 1; the hours are 450, 530,
% 600, 540, 400, 280, 290 and 500 MW. A MATPOWER file cannot hold the minimum times of the
% example, nor which units are on at first. The second bus is here because a case needs a line.
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
	1	3	0	0	0	0	1	1	0	230	1	1.1	0.9;
	2	1	450	0	0	0	1	1	0	230	1	1.1	0.9;
];
mpc.gen = [
	1	0	0	300	-300	1	100	1	80	25;
	1	150	0	300	-300	1	100	1	250	60;
	1	300	0	300	-300	1	100	1	300	75;
	1	0	0	300	-300	1	100	1	60	20;
];
mpc.gencost = [
	2	150	0	2	20.88	213;
	2	170	0	2	18	585.62;
	2	500	0	2	17.46	684.74;
	2	0	0	2	23.8	252;
];
mpc.branch = [
	1	2	0	0.001	0	0	0	0	0	0	1	-360	360;
];
