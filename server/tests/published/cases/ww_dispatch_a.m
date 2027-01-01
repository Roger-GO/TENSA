function mpc = ww_dispatch_a
% Example 3A of A. J. Wood and B. F. Wollenberg, Power Generation, Operation, and Control,
% chapter 3: three units at one load of 850 MW. The coal unit burns fuel of 1.1 $/MBtu and has
% C1 = 561 + 7.92 P + 0.001562 P^2 $/h. The book has no network; the second bus and the line
% of no limit are here because a case needs one.
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
	1	3	0	0	0	0	1	1	0	230	1	1.1	0.9;
	2	1	850	0	0	0	1	1	0	230	1	1.1	0.9;
];
mpc.gen = [
	1	400	0	900	-900	1	100	1	600	150;
	1	300	0	900	-900	1	100	1	400	100;
	1	150	0	900	-900	1	100	1	200	50;
];
mpc.gencost = [
	2	0	0	3	0.001562	7.92	561;
	2	0	0	3	0.00194	7.85	310;
	2	0	0	3	0.00482	7.97	78;
];
mpc.branch = [
	1	2	0	0.001	0	0	0	0	0	0	1	-360	360;
];
