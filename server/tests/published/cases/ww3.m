function mpc = ww3
% The three-bus DC power flow example of A. J. Wood and B. F. Wollenberg, Power
% Generation, Operation, and Control (2nd ed., Wiley, 1996), chapter 4: line reactances
% of 0.2, 0.4 and 0.25 pu, 65 MW at bus 1, 100 MW taken at bus 2, bus 3 the reference.
% The base voltage is not in the book; the DC equations do not use it.
mpc.version = '2';
mpc.baseMVA = 100;
mpc.bus = [
	1	2	0	0	0	0	1	1	0	230	1	1.1	0.9;
	2	1	100	0	0	0	1	1	0	230	1	1.1	0.9;
	3	3	0	0	0	0	1	1	0	230	1	1.1	0.9;
];
mpc.gen = [
	1	65	0	100	-100	1	100	1	200	0;
	3	35	0	100	-100	1	100	1	200	0;
];
mpc.branch = [
	1	2	0	0.2	0	0	0	0	0	0	1	-360	360;
	1	3	0	0.4	0	0	0	0	0	0	1	-360	360;
	2	3	0	0.25	0	0	0	0	0	0	1	-360	360;
];
