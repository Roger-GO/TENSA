function mpc = sun5
% The five-node DC OPF of J. Sun and L. Tesfatsion, DC Optimal Power Flow Formulation and
% Solution Using QuadProgJ (IEEE PES General Meeting 2007), table II, with the loads of hour
% 0. Its costs are F + A p + B p^2. It has no reactive data: the loads take none here.
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
	1	3	0	0	0	0	1	1	0	230	1	1.1	0.9;
	2	1	350	0	0	0	1	1	0	230	1	1.1	0.9;
	3	2	300	0	0	0	1	1	0	230	1	1.1	0.9;
	4	2	250	0	0	0	1	1	0	230	1	1.1	0.9;
	5	2	0	0	0	0	1	1	0	230	1	1.1	0.9;
];
mpc.gen = [
	1	100	0	999	-999	1	100	1	110	0;
	1	20	0	999	-999	1	100	1	100	0;
	3	330	0	999	-999	1	100	1	520	0;
	4	10	0	999	-999	1	100	1	200	0;
	5	440	0	999	-999	1	100	1	600	0;
];
mpc.gencost = [
	2	0	0	3	0.005	14	16;
	2	0	0	3	0.006	15	19;
	2	0	0	3	0.010	25	28;
	2	0	0	3	0.012	30	10;
	2	0	0	3	0.007	10	24;
];
mpc.branch = [
	1	2	0	0.0281	0	250	250	250	0	0	1	-360	360;
	1	4	0	0.0304	0	150	150	150	0	0	1	-360	360;
	1	5	0	0.0064	0	400	400	400	0	0	1	-360	360;
	2	3	0	0.0108	0	350	350	350	0	0	1	-360	360;
	3	4	0	0.0297	0	240	240	240	0	0	1	-360	360;
	4	5	0	0.0297	0	240	240	240	0	0	1	-360	360;
];
