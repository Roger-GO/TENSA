function mpc = angle2
% Two buses and one line, made for these tests: the unit at bus 1 is the cheap one, and the
% line would carry the whole load of bus 2 if the angle across it were not limited to 30
% degrees. Its rating is far above any flow here.
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
	1	3	0	0	0	0	1	1	0	230	1	1.1	0.9;
	2	2	100	0	0	0	1	1	0	230	1	1.1	0.9;
];
mpc.gen = [
	1	50	0	200	-200	1	100	1	200	0;
	2	50	0	200	-200	1	100	1	200	0;
];
mpc.gencost = [
	2	0	0	2	10	0;
	2	0	0	2	30	0;
];
mpc.branch = [
	1	2	0	1	0	900	0	0	0	0	1	-30	30;
];
