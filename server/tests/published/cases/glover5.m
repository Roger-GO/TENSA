function mpc = glover5
% The five-bus power flow of J. D. Glover, T. J. Overbye and M. S. Sarma, Power System
% Analysis and Design (6th ed., Cengage, 2017), chapter 6, example 6.9: bus, line and
% transformer data of its tables 6.1 to 6.3, on 100 MVA, 15 kV at buses 1 and 3 and 345 kV
% at the others.
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
	1	3	0	0	0	0	1	1	0	15	1	1.1	0.8;
	2	1	800	280	0	0	1	1	0	345	1	1.1	0.8;
	3	2	80	40	0	0	1	1.05	0	15	1	1.1	0.8;
	4	1	0	0	0	0	1	1	0	345	1	1.1	0.8;
	5	1	0	0	0	0	1	1	0	345	1	1.1	0.8;
];
mpc.gen = [
	1	0	0	9999	-9999	1	100	1	1000	0;
	3	520	0	400	-280	1.05	100	1	1000	0;
];
mpc.branch = [
	2	4	0.009	0.1	1.72	1200	1200	1200	0	0	1	-360	360;
	2	5	0.0045	0.05	0.88	1200	1200	1200	0	0	1	-360	360;
	4	5	0.00225	0.025	0.44	1200	1200	1200	0	0	1	-360	360;
	1	5	0.0015	0.02	0	600	600	600	1	0	1	-360	360;
	3	4	0.00075	0.01	0	1000	1000	1000	1	0	1	-360	360;
];
