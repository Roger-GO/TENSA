function mpc = powermodels3_tnep
% test/data/matpower/case3_tnep.m of PowerModels.jl v0.21.7 (BSD licence,
% github.com/lanl-ansi/PowerModels.jl): three buses, one line and three candidates, which the
% test gives. The angle across a branch is limited to 30 degrees, here as in the source.
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
	2	3	110	40	0	0	1	1	0	240	1	1.1	0.9;
	3	2	110	40	0	0	1	1	0	240	1	1.1	0.9;
	4	2	95	50	0	0	1	1	0	240	2	1.1	0.9;
];
mpc.gen = [
	2	148.067	54.697	1000	-1000	1	100	1	2000	0;
	3	170.006	-8.791	1000	-1000	1	100	1	2000	0;
	4	0	-4.843	1000	-1000	1	100	1	0	0;
];
mpc.gencost = [
	2	0	0	3	0.11	5	0;
	2	0	0	3	0.085	1.2	0;
	2	0	0	3	0	0	0;
];
mpc.branch = [
	2	3	0.042	0.9	0.3	9000	0	0	0	0	1	-30	30;
];
