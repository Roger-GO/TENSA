function mpc = pglib3
% pglib_opf_case3_lmbd of the IEEE PES Power Grid Library, PGLib-OPF v23.07 (CC BY 4.0,
% github.com/power-grid-lib/pglib-opf): three buses with quadratic costs and a line of
% 50 MVA. Numbers as in the source.
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
	1	3	110	40	0	0	1	1	0	240	1	1.1	0.9;
	2	2	110	40	0	0	1	1	0	240	1	1.1	0.9;
	3	2	95	50	0	0	1	1	0	240	1	1.1	0.9;
];
mpc.gen = [
	1	1000	0	1000	-1000	1	100	1	2000	0;
	2	1000	0	1000	-1000	1	100	1	2000	0;
	3	0	0	1000	-1000	1	100	1	0	0;
];
mpc.gencost = [
	2	0	0	3	0.11	5	0;
	2	0	0	3	0.085	1.2	0;
	2	0	0	3	0	0	0;
];
mpc.branch = [
	1	3	0.065	0.62	0.45	9000	9000	9000	0	0	1	-30	30;
	3	2	0.025	0.75	0.7	50	50	50	0	0	1	-30	30;
	1	2	0.042	0.9	0.3	9000	9000	9000	0	0	1	-30	30;
];
