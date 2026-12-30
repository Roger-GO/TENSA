function mpc = overbye5
% The five-bus example of T. J. Overbye, ECEN 615, Methods of Electric Power Systems
% Analysis, Texas A&M University, fall 2020, lecture 13: the reactances, the ratings and the
% outputs and loads of the slides. So that bus 3 has a unit to turn down, 50 MW are given at
% bus 3 and taken there as load, which changes no flow. Areas: bus 2 is area 2, bus 3 is
% area 3, the rest area 1.
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
	1	3	200	0	0	0	1	1	0	138	1	1.1	0.9;
	2	2	100	0	0	0	2	1	0	138	1	1.1	0.9;
	3	2	168	0	0	0	3	1	0	138	1	1.1	0.9;
	4	1	0	0	0	0	1	1	0	138	1	1.1	0.9;
	5	1	100	0	0	0	1	1	0	138	1	1.1	0.9;
];
mpc.gen = [
	1	258	0	300	-300	1	100	1	500	0;
	2	260	0	300	-300	1	100	1	500	0;
	3	50	0	300	-300	1	100	1	50	0;
];
mpc.gencost = [
	2	0	0	2	10	0;
	2	0	0	2	10	0;
	2	0	0	2	10	0;
];
mpc.branch = [
	1	2	0	0.16	0	150	0	0	0	0	1	-360	360;
	1	3	0	0.08	0	400	0	0	0	0	1	-360	360;
	1	4	0	0.08	0	150	0	0	0	0	1	-360	360;
	2	3	0	0.08	0	150	0	0	0	0	1	-360	360;
	3	4	0	0.08	0	150	0	0	0	0	1	-360	360;
	4	5	0	0.1	0	1000	0	0	0	0	1	-360	360;
];
