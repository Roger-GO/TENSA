function mpc = powermodels5
% test/data/matpower/case5.m of PowerModels.jl v0.21.7 (BSD licence,
% github.com/lanl-ansi/PowerModels.jl): the five-bus PJM system with two circuits from bus 3
% to bus 4. PowerModels' switching test takes the DC equations without the ratio of 1.05 and
% the shifts of 1 and -1 degrees these circuits have in the source, and TENSA's have both, so
% they are left out here. Bus 10 of the source is bus 5, and bus 3 has its type.
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
	1	2	0	0	0	0	1	1	0	230	1	1.1	0.9;
	2	1	300	98.61	0	0	1	1	0	230	1	1.1	0.9;
	3	2	300	98.61	0	0	1	1	0	230	1	1.1	0.9;
	4	3	400	131.47	0	0	1	1	0	230	1	1.1	0.9;
	5	2	0	0	0	0	1	1	0	230	1	1.1	0.9;
];
mpc.gen = [
	1	40	30	30	-30	1	100	1	40	0;
	1	170	127.5	127.5	-127.5	1	100	1	170	0;
	3	324.498	390	390	-390	1	100	1	520	0;
	4	0	-10.802	150	-150	1	100	1	200	0;
	5	470.694	-165.039	450	-450	1	100	1	600	0;
];
mpc.gencost = [
	2	0	0	3	0	14	0;
	2	0	0	3	0	15	0;
	2	0	0	3	0	30	0;
	2	0	0	3	0	40	0;
	2	0	0	3	0	10	0;
];
mpc.branch = [
	1	2	0.00281	0.0281	0.00712	400	400	400	0	0	1	-30	30;
	1	4	0.00304	0.0304	0.00658	426	426	426	0	0	1	-30	30;
	1	5	0.00064	0.0064	0.03126	426	426	426	0	0	1	-30	30;
	2	3	0.00108	0.0108	0.01852	426	426	426	0	0	1	-30	30;
	3	4	0.00297	0.0297	0.00674	426	426	426	0	0	1	-30	30;
	4	3	0.00297	0.0297	0.00674	426	426	426	0	0	1	-30	30;
	4	5	0.00297	0.0297	0.00674	240	240	240	0	0	1	-30	30;
];
