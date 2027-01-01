"""What the parameters of TENSA's catalogue are measured in, and what each one is.

This is the one place a unit is written down. ``make_catalogue.py`` puts it into the catalogue
of kinds, which the case document and the workbook are written in, and
``build_andes_models.py`` takes the units of the page and of the HTTP API from that catalogue,
so all of them say the same of a parameter.

A table is made of sections. ``[group:Exciter]`` speaks for every kind of a group,
``[AC8B ST5B]`` for the kinds it names, and ``[*]`` for every kind. What a kind says of its own
goes before what its group says, and that before ``[*]``. A line is
``name | unit | base | what it is``:

* unit: ``-`` is a number without a unit (a ratio, an exponent, a code), ``?`` is a unit that
  could not be established and is left out, and ``~`` is no number at all: the line only says
  what a reference or a text is, where the engine that defines it does not.
* base: what a per-unit value is on, by the short names of ``BASES``. A kind ANDES has gets its
  base from what ANDES converts (``make_catalogue.andes_base``), so here it is only given for a
  value ANDES does not convert, or converts as something it is not. It is the base of the
  published model, and ANDES is handed the number that acts as the value does
  (``tensa/engines/andes/bases.py``, which says for each what ANDES makes of it).
* what it is: a sentence. Empty keeps the text of the engine.

Sources, in this order: what the engine states and computes (the models of ANDES 2.0, the block
templates of VeraGridEngine, the field descriptions of PowerSystems.jl), then the published
models: IEEE Std 421.5 for exciters, limiters and stabilisers, IEEE Std 1110 for machines, the
PSS/E model library for the order and the bases of a record, and the generic renewable models
of WECC. Where ANDES states a unit its own equations contradict, the equations hold: it
writes "p.u." for the time constants of most exciters, and "ohm" for an impedance it converts
as a per-unit value.

Two conventions: a proportional and a rate-feedback gain are in p.u., as IEEE Std 421.5 has
them, while an integral gain is in p.u./s and the derivative gain of a PID in p.u. s.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache

#: The base of a per-unit value by the short name a table gives it.
BASES = {
    "mP": "machine power", "1/mP": "1 / machine power", "mZ": "machine impedance",
    "mI": "machine current", "1/mI": "1 / machine current",
    "tP": "turbine power", "1/tP": "1 / turbine power",
    "dP": "device power", "dI": "device current",
    "sP": "system power", "sZ": "system impedance",
}  # fmt: skip

COMMON = """
[*]
Sn | MVA | | Rated apparent power. Per-unit values on the element's own base are on this power.
Vn | kV | | Rated voltage.
fn | Hz | | Rated frequency.
gammap | - | | Share of the active power of the static generator that this device takes over, from 0 to 1.
gammaq | - | | Share of the reactive power of the static generator that this device takes over, from 0 to 1.
bus | ~ | | The bus it is connected to.
gen | ~ | | The generator of the power flow that it takes the place of in a dynamic study.
syn | ~ | | The synchronous machine it belongs to.
avr | ~ | | The exciter it acts on.
reg | ~ | | The converter model it controls.
ree | ~ | | The electrical control model it is attached to.

[Bus Node]
v0 | p.u. | | Voltage magnitude the power flow starts from.

[Bus]
a0 | rad | | Voltage angle the power flow starts from.
vmax | p.u. | | Highest voltage allowed at the bus.
vmin | p.u. | | Lowest voltage allowed at the bus.

[Node]
Vdcn | kV | | Rated DC voltage.
Idcn | kA | | Rated DC current.

[Line]
Sn | MVA | | Power that the impedances and admittances of the branch are per unit of.
Vn1 | kV | | Rated voltage at the from bus.
Vn2 | kV | | Rated voltage at the to bus.
r | p.u. | | Series resistance.
x | p.u. | | Series reactance.
b | p.u. | | Total charging susceptance of the branch, half of it at each end.
g | p.u. | | Total shunt conductance of the branch, half of it at each end.
b1 | p.u. | | Extra shunt susceptance at the from bus.
g1 | p.u. | | Extra shunt conductance at the from bus.
b2 | p.u. | | Extra shunt susceptance at the to bus.
g2 | p.u. | | Extra shunt conductance at the to bus.
tap | - | | Turns ratio of the transformer, in per unit of its rated ratio. It is 1 for a line.
phi | rad | | Phase shift of the transformer.
rate_a | MVA | | Long-term rating, for normal operation.
rate_b | MVA | | Short-term rating.
rate_c | MVA | | Emergency rating.

[Fortescue]
r | p.u. | | Series resistance of the interface transformer.
x | p.u. | | Short-circuit reactance of the interface transformer.
g | p.u. | | Shunt conductance that stands for the iron losses.
b | p.u. | | Magnetising susceptance.

[PQ]
p0 | p.u. | sP | Active power the load draws.
q0 | p.u. | sP | Reactive power the load draws.
vmax | p.u. | | Voltage above which the power flow of ANDES takes the load as a constant impedance. Empty for a load of constant power at any voltage.
vmin | p.u. | | Voltage below which the power flow of ANDES takes the load as a constant impedance. Empty for a load of constant power at any voltage.

[PV Slack]
p0 | p.u. | sP | Active power set point.
q0 | p.u. | sP | Reactive power the power flow starts from.
pmax | p.u. | sP | Highest active power.
pmin | p.u. | sP | Lowest active power.
qmax | p.u. | sP | Highest reactive power.
qmin | p.u. | sP | Lowest reactive power.
v0 | p.u. | | Voltage set point.
vmax | p.u. | | Highest voltage allowed at the generator.
vmin | p.u. | | Lowest voltage allowed at the generator.
ra | p.u. | mZ | Source resistance of the generator. The power flow does not use it.
xs | p.u. | mZ | Source reactance of the generator. The power flow does not use it.
wmod | - | | Control mode of the machine in the PSS/E file. ANDES does not use it.

[Slack]
a0 | rad | | Voltage angle the generator holds, the reference of the system.

[group:StaticShunt]
g | p.u. | | Shunt conductance.
b | p.u. | | Shunt susceptance, positive for a capacitor.

[ShuntSw]
gs | p.u. | | Conductance of one step in each switched block, on the same base as g.
bs | p.u. | | Susceptance of one step in each switched block, on the same base as b.
ns | - | | Number of steps in each switched block.
vref | p.u. | | Voltage the shunt holds by switching its steps.
dv | p.u. | | Deviation from the voltage reference that is let through before a step is switched.
dt | s | | Shortest time between two switchings.

[group:DCLink]
Vdcn1 | kV | | Rated DC voltage at node 1.
Vdcn2 | kV | | Rated DC voltage at node 2.
Idcn | kA | | Rated DC current.
R | p.u. | | Resistance.
L | p.u. s | | Inductance, as the time constant it gives with a resistance of 1 p.u.
C | p.u. s | | Capacitance, as the time constant it gives with a resistance of 1 p.u.
voltage | p.u. | | Voltage of the grounded node, which is normally 0.

[VSCShunt]
Vn | kV | | Rated voltage on the AC side.
Vdcn1 | kV | | Rated DC voltage at node 1.
Vdcn2 | kV | | Rated DC voltage at node 2.
Idcn | kA | | Rated DC current.
rsh | p.u. | | Resistance between the converter and the AC bus, at the rated AC voltage.
xsh | p.u. | | Reactance between the converter and the AC bus, at the rated AC voltage.
control | - | | What the converter holds: 0 for P and Q, 1 for P and V, 2 for the DC voltage and Q, 3 for the DC voltage and V.
v0 | p.u. | | AC voltage the converter holds, or the one the power flow starts from.
p0 | p.u. | sP | Active power the converter takes from the AC bus.
q0 | p.u. | sP | Reactive power the converter takes from the AC bus.
vdc0 | p.u. | | DC voltage the converter holds.
k0 | p.u. | | Constant part of the converter losses. ANDES does not use it.
k1 | p.u. | | Converter losses in proportion to the current. ANDES does not use it.
k2 | p.u. | | Converter losses in proportion to the square of the current. ANDES does not use it.
droop | - | | Whether the DC voltage is controlled with a droop, 1 or 0. ANDES does not use it.
K | p.u. | | Droop of the DC voltage control. ANDES does not use it.
vhigh | p.u. | | DC voltage above which the droop acts. ANDES does not use it.
vlow | p.u. | | DC voltage below which the droop acts. ANDES does not use it.
vshmax | p.u. | | Highest AC voltage of the converter. ANDES does not use it.
vshmin | p.u. | | Lowest AC voltage of the converter. ANDES does not use it.
Ishmax | p.u. | | Highest AC current of the converter. ANDES does not use it.

[FLoad]
kp | % | | Share of the active power of the load that this model takes over.
kq | % | | Share of the reactive power of the load that this model takes over.
Tf | s | | Time constant of the filter on the measured frequency. ANDES does not use it.
ap | - | | Exponent of the voltage in the active power.
aq | - | | Exponent of the voltage in the reactive power.
bp | - | | Exponent of the frequency in the active power.
bq | - | | Exponent of the frequency in the reactive power.

[ZIP]
kpp | % | | Share of the active power that is constant power.
kpi | % | | Share of the active power that is constant current.
kpz | % | | Share of the active power that is constant impedance.
kqp | % | | Share of the reactive power that is constant power.
kqi | % | | Share of the reactive power that is constant current.
kqz | % | | Share of the reactive power that is constant impedance.

[Fault]
tf | s | | Time at which the fault is applied.
tc | s | | Time at which the fault is cleared.
xf | p.u. | sZ | Reactance from the bus to ground during the fault.
rf | p.u. | sZ | Resistance from the bus to ground during the fault.

[Toggle]
t | s | | Time at which the device is switched.

[Alter]
t | s | | Time at which the value is changed.
method | - | | How the value is changed: +, -, *, / or =.
amount | ? | | The number the change is made with, in the unit of the value that is changed.
rand | - | | 1 to draw the number at random between the two bounds, 0 to use the amount.
lb | ? | | Lower bound of the random number, in the unit of the value that is changed.
ub | ? | | Upper bound of the random number, in the unit of the value that is changed.

[TimeSeries]
mode | - | | How the series is applied: 1 at the exact times of the file. ANDES has no interpolation yet.

[ACE ACEc]
bias | MW/0.1 Hz | | Frequency bias of the area, the power it answers a deviation of 0.1 Hz with. It is negative.

[group:FreqMeasurement]
Tf | s | | Time constant of the filter on the bus voltage angle.
Tw | s | | Time constant of the washout that turns the angle into a frequency.
Tr | s | | Time constant of the washout that turns the frequency into its rate of change.

[group:PLL]
Kp | p.u./rad | | Proportional gain, from the angle error to the frequency.
Ki | p.u./rad/s | | Integral gain, from the angle error to the frequency.
Tf | s | | Time constant of the filter on the measured angle.
Tp | s | | Time constant of the filter on the estimated angle.

[group:PhasorMeasurement]
Ta | s | | Time constant of the filter on the measured angle.
Tv | s | | Time constant of the filter on the measured voltage.
"""

MACHINES = """
[group:SynGen]
ra | p.u. | | Armature resistance.
xl | p.u. | | Leakage reactance.
xs | p.u. | | Reactance behind which the voltage is played back.
xd | p.u. | | Synchronous reactance in the d axis.
xq | p.u. | | Synchronous reactance in the q axis.
xd1 | p.u. | | Transient reactance in the d axis.
xq1 | p.u. | | Transient reactance in the q axis.
xd2 | p.u. | | Subtransient reactance in the d axis.
xq2 | p.u. | | Subtransient reactance in the q axis.
Td10 | s | | Open-circuit transient time constant in the d axis.
Td20 | s | | Open-circuit subtransient time constant in the d axis.
Tq10 | s | | Open-circuit transient time constant in the q axis.
Tq20 | s | | Open-circuit subtransient time constant in the q axis.
M | s | | Starting time of the machine, twice its inertia constant H.
D | p.u. | | Damping: the torque for a speed deviation of 1 p.u.
kp | p.u. | | Gain of an active power feedback. ANDES does not use it.
kw | p.u. | | Gain of a speed feedback. ANDES does not use it.
S10 | - | | Saturation factor at 1.0 p.u. flux.
S12 | - | | Saturation factor at 1.2 p.u. flux.

[GENCLS]
S10 | - | | Saturation factor at 1.0 p.u. flux. The classical model does not use it.
S12 | - | | Saturation factor at 1.2 p.u. flux. The classical model does not use it.
xl | p.u. | | Leakage reactance. The classical model does not use it.

[PLBVFU1]
Vscale | p.u. | | Voltage in the file that stands for 1 p.u.
fscale | p.u. | | Frequency in the file that stands for 1 p.u.
Tv | s | | Time constant of the filter on the voltage that is played back.
Tf | s | | Time constant of the filter on the frequency that is played back.

[GENROE GENSAE GENSAL GENTRA]
Tdo1 | s | | Open-circuit transient time constant in the d axis.
H | s | mP | Inertia constant, the stored energy at rated speed over the rated power.
D | p.u. | mP | Damping: the torque for a speed deviation of 1 p.u.
Xd | p.u. | mZ | Synchronous reactance in the d axis.
Xq | p.u. | mZ | Synchronous reactance in the q axis.
Xd1 | p.u. | mZ | Transient reactance in the d axis.
S10 | - | | Saturation factor at 1.0 p.u. flux.
S12 | - | | Saturation factor at 1.2 p.u. flux.

[GENROE GENSAE GENSAL]
Tdo2 | s | | Open-circuit subtransient time constant in the d axis.
Tqo2 | s | | Open-circuit subtransient time constant in the q axis.
Xd2 | p.u. | mZ | Subtransient reactance, the same in both axes.
Xl | p.u. | mZ | Leakage reactance.

[GENROE]
Tqo1 | s | | Open-circuit transient time constant in the q axis.
Xq1 | p.u. | mZ | Transient reactance in the q axis.

[GENTRA]
AF | - | | Acceleration factor PSS/E uses to solve the network with saturation.

[CSVGN1]
K | p.u. | dP | Gain of the voltage regulator, from the voltage error to the admittance.
T1 | s | | Lead time constant of the first stage.
T2 | s | | Lead time constant of the second stage.
T3 | s | | Lag time constant of the first stage.
T4 | s | | Lag time constant of the second stage.
T5 | s | | Time constant of the thyristor bridge.
RMIN | Mvar | | Smallest reactive power of the reactor.
VMAX | p.u. | | Highest output of the regulator.
VMIN | p.u. | | Lowest output of the regulator.
CBASE | Mvar | | Rating of the capacitor bank.

[group:Motor]
rs | p.u. | | Stator resistance.
xs | p.u. | | Stator reactance.
rr1 | p.u. | | Resistance of the first rotor cage.
xr1 | p.u. | | Reactance of the first rotor cage.
rr2 | p.u. | | Resistance of the second rotor cage.
xr2 | p.u. | | Reactance of the second rotor cage.
xm | p.u. | | Magnetising reactance.
Hm | s | | Inertia constant of the motor and its load.
c1 | p.u. | mP | Part of the load torque that does not depend on the speed.
c2 | p.u. | mP | Part of the load torque in proportion to the speed.
c3 | p.u. | mP | Part of the load torque in proportion to the square of the speed.
zb | - | | 1 when the machine can also work as a brake, 0 when it cannot.

[SHAFT5]
MHP | s | | Starting time of the high-pressure turbine, twice its inertia constant.
MIP | s | | Starting time of the intermediate-pressure turbine, twice its inertia constant.
MLP | s | | Starting time of the low-pressure turbine, twice its inertia constant.
MEX | s | | Starting time of the exciter mass, twice its inertia constant.
KHP | p.u./rad | | Stiffness of the shaft between the high-pressure and intermediate-pressure turbines.
KIP | p.u./rad | | Stiffness of the shaft between the intermediate-pressure and low-pressure turbines.
KLP | p.u./rad | | Stiffness of the shaft between the low-pressure turbine and the generator rotor.
KEX | p.u./rad | | Stiffness of the shaft between the generator rotor and the exciter.
DHP | p.u. | | Damping of the high-pressure turbine: the torque for a speed deviation of 1 p.u.
DIP | p.u. | | Damping of the intermediate-pressure turbine: the torque for a speed deviation of 1 p.u.
DLP | p.u. | | Damping of the low-pressure turbine: the torque for a speed deviation of 1 p.u.
DEX | p.u. | | Damping of the exciter mass: the torque for a speed deviation of 1 p.u.
D12 | p.u. | | Damping between the high-pressure and intermediate-pressure turbines, for a speed difference of 1 p.u.
D23 | p.u. | | Damping between the intermediate-pressure and low-pressure turbines, for a speed difference of 1 p.u.
D34 | p.u. | | Damping between the low-pressure turbine and the generator rotor, for a speed difference of 1 p.u.
D45 | p.u. | | Damping between the generator rotor and the exciter, for a speed difference of 1 p.u.
"""

EXCITERS = """
[group:Exciter]
TR | s | | Time constant of the filter on the measured terminal voltage.
VIMAX | p.u. | | Highest voltage error the regulator takes.
VIMIN | p.u. | | Lowest voltage error the regulator takes.
TC | s | | Lead time constant of the regulator's lead-lag block.
TB | s | | Lag time constant of the regulator's lead-lag block.
TC1 | s | | Lead time constant of the second lead-lag block.
TB1 | s | | Lag time constant of the second lead-lag block.
KA | p.u. | | Gain of the voltage regulator.
TA | s | | Time constant of the voltage regulator.
VAMAX | p.u. | | Highest output of the regulator amplifier.
VAMIN | p.u. | | Lowest output of the regulator amplifier.
VRMAX | p.u. | | Highest output of the voltage regulator.
VRMIN | p.u. | | Lowest output of the voltage regulator.
KE | p.u. | | Exciter constant related to its self-excited field.
TE | s | | Time constant of the exciter field.
KF | p.u. | | Gain of the rate feedback that stabilises the exciter.
TF | s | | Time constant of the rate feedback.
KF1 | p.u. | | Gain of the rate feedback that stabilises the exciter.
TF1 | s | | Time constant of the rate feedback.
E1 | p.u. | | First field voltage at which the saturation of the exciter is given.
SE1 | p.u. | | Saturation of the exciter at the first field voltage, E1.
E2 | p.u. | | Second field voltage at which the saturation of the exciter is given.
SE2 | p.u. | | Saturation of the exciter at the second field voltage, E2.
KC | p.u. | | Loading factor of the rectifier, from its commutating reactance.
KD | p.u. | | Demagnetising factor: how much the generator field current loads the exciter.
VFEMAX | p.u. | | Limit of the exciter field current.
VEMIN | p.u. | | Lowest voltage of the exciter.
EFDMAX | p.u. | | Highest field voltage.
EFDMIN | p.u. | | Lowest field voltage.
VBMAX | p.u. | | Highest voltage of the supply of the rectifier.
KG | p.u. | | Feedback gain of the inner field voltage regulator.
Switch | - | | A switch of the PSS/E record that ANDES does not use.
OEL | - | | Where the overexcitation limiter acts: as an input to the voltage error or at a gate.
UEL | - | | Where the underexcitation limiter acts: as an input to the voltage error or at a gate.
KR | p.u. | | Gain of the regulator.
TRH | s | | Travel time of the rheostat that sets the field.
KV | p.u. | | Voltage error at which the regulator goes to full raise or full lower.

[ESAC1A ESDC1A ESDC2A]
VRMAX | p.u. | | Highest output of the voltage regulator. ANDES takes 0 as no limit.

[AC8B]
kP | p.u. | | Proportional gain of the PID regulator.
kI | p.u./s | | Integral gain of the PID regulator.
kD | p.u. s | | Derivative gain of the PID regulator.
Td | s | | Time constant of the derivative channel.
VPMAX | p.u. | | Highest output of the PID regulator.
VPMIN | p.u. | | Lowest output of the PID regulator.
KA | p.u. | | Gain of the amplifier after the PID regulator.
TA | s | | Time constant of the amplifier after the PID regulator.

[ESAC8B DC4B EXBAS]
KP | p.u. | | Proportional gain of the regulator.
KI | p.u./s | | Integral gain of the regulator.

[ESAC8B DC4B]
KD | p.u. s | | Derivative gain of the PID regulator.
TD | s | | Time constant of the derivative channel.
KA | p.u. | | Gain of the amplifier after the PID regulator.
TA | s | | Time constant of the amplifier after the PID regulator.

[AC7B ESST4B]
KPR | p.u. | | Proportional gain of the voltage regulator.
KIR | p.u./s | | Integral gain of the voltage regulator.

[AC7B]
KDR | p.u. s | | Derivative gain of the voltage regulator.
TDR | s | | Time constant of the derivative channel.
KPA | p.u. | | Proportional gain of the field current regulator.
KIA | p.u./s | | Integral gain of the field current regulator.
KP | p.u. | | Gain from the terminal voltage to the supply of the exciter field.
KL | p.u. | | Lower limit of the exciter field supply, as a factor on the exciter field current.
KF1 | p.u. | | Feedback gain from the field voltage.
KF2 | p.u. | | Feedback gain from the exciter field current.
KF3 | p.u. | | Gain of the rate feedback from the exciter field current.
TF3 | s | | Time constant of the rate feedback.

[ESST4B]
VRMAX | p.u. | | Highest output of the voltage regulator.
VRMIN | p.u. | | Lowest output of the voltage regulator.
TA | s | | Time constant of the rectifier bridge.
KPM | p.u. | | Proportional gain of the inner field voltage regulator.
KIM | p.u./s | | Integral gain of the inner field voltage regulator.

[ESST3A ESST4B]
KP | p.u. | | Gain of the supply from the terminal voltage.
KI | p.u. | 1/mI | Gain of the supply from the terminal current.
XL | p.u. | mZ | Reactance of the potential source.
THETAP | deg | | Phase angle of the potential circuit.
VGMAX | p.u. | | Highest output of the inner feedback.
VMMAX | p.u. | | Highest output of the inner field voltage regulator.
VMMIN | p.u. | | Lowest output of the inner field voltage regulator.

[ESST3A]
KM | p.u. | | Gain of the inner field voltage regulator.
TM | s | | Time constant of the inner field voltage regulator.

[IEEET3]
KP | p.u. | | Gain of the supply from the terminal voltage.
KI | p.u. | 1/mI | Gain of the supply from the terminal current.

[ESST1A]
ILR | p.u. | | Generator field current at which its limiter starts to act.
KLR | p.u. | | Gain of the generator field current limiter.
UELc | - | | Where the underexcitation limiter acts, 1 to 3 as PSS/E numbers the places.
VOSc | - | | Where the stabiliser acts: 1 at the voltage error, 2 at the regulator output.

[EXAC2]
VLR | p.u. | | Reference of the exciter field current limiter.
KL | p.u. | | Gain of the exciter field current limiter.
KH | p.u. | | Feedback gain from the exciter field current.
KB | p.u. | | Gain of the second stage of the regulator.

[ESAC2A]
KB | p.u. | | Gain of the second stage of the regulator.
KH | p.u. | | Feedback gain from the exciter field current.

[ESAC5A]
TF1 | s | | Time constant of the rate feedback.
TF2 | s | | Lag time constant of the lead-lag block in the rate feedback.
TF3 | s | | Lead time constant of the lead-lag block in the rate feedback.

[ESAC3A EXAC3]
KR | p.u. | | Constant of the regulator supply, which is taken from the field voltage.
KN | p.u. | | Gain of the rate feedback above the field voltage EFDN.
EFDN | p.u. | | Field voltage at which the rate feedback gain changes from KF to KN.

[EXAC3]
KLV | p.u. | | Gain of the limiter that acts at a low field voltage.
VLV | p.u. | | Field voltage below which that limiter acts.

[SEXS SCRX]
TATB | - | | Ratio of the lead to the lag time constant.
TB | s | | Lag time constant of the lead-lag block.
K | p.u. | | Gain of the regulator.
TE | s | | Time constant of the exciter.
EMIN | p.u. | | Lowest field voltage.
EMAX | p.u. | | Highest field voltage.

[SCRX]
CSWITCH | - | | Supply of the exciter: 0 from the terminal voltage, 1 independent of it.
RC_RFD | - | | Ratio of the crowbar resistance to the field resistance, 0 for an exciter that takes negative field current.

[BBSEX1]
TF | s | | Time constant of the filter on the measured terminal voltage.
K | p.u. | | Gain of the regulator.
T1 | s | | Lag time constant of the regulator.
T2 | s | | Lead time constant of the regulator.
T3 | s | | Lead time constant of the input block.
T4 | s | | Lag time constant of the input block.
Switch | - | | Where the stabiliser acts: 0 at the voltage error, 1 at the field voltage.

[EXBAS]
TF1 | s | | Lead time constant of the lead-lag block in the rate feedback.
TF2 | s | | Lag time constant of the lead-lag block in the rate feedback.

[EXNI EXPIC1 IEEET2 IEEEX2]
TF1 | s | | First time constant of the rate feedback.
TF2 | s | | Second time constant of the rate feedback.

[EXNI]
SWITCH | - | | Supply of the exciter: 0 from the terminal voltage, 1 independent of it.
R | - | | Ratio of the crowbar resistance to the field resistance.

[EXPIC1]
KA | p.u./s | | Integral gain of the regulator. Its proportional gain is KA times TA1.
TA1 | s | | Lead time constant of the proportional and integral regulator.
VR1 | p.u. | | Highest output of the proportional and integral regulator.
VR2 | p.u. | | Lowest output of the proportional and integral regulator.
TA2 | s | | First lag time constant of the second stage.
TA3 | s | | Lead time constant of the second stage.
TA4 | s | | Second lag time constant of the second stage.

[ESST2A EXST2 EXST2A IEEEX3 EXPIC1]
KP | p.u. | | Gain of the supply from the terminal voltage.
KI | p.u. | 1/mI | Gain of the supply from the terminal current.

[IEEET4]
KR | p.u. | | Voltage error below which the slow part of the regulator does not act.

[IEET5A]
TRH | s | | Time constant of the slow part of the regulator.

[IEET1A]
SEMAX | p.u. | | Saturation of the exciter at the highest field voltage, EFDMAX.

[IEET1B]
VSMAX | p.u. | | Highest voltage error the regulator takes.
VSMIN | p.u. | | Lowest voltage error the regulator takes.
TA1 | s | | Time constant of the first stage of the regulator.
TA2 | s | | Time constant of the second stage of the regulator.
Switch | - | | Signal of the rate feedback: 0 for the regulator output, 1 for the field voltage.
Xe | p.u. | mZ | Reactance that compensates the terminal voltage for the current of the machine.

[ESAC6A]
Tr | s | | Time constant of the filter on the measured terminal voltage.
Ka | p.u. | | Gain of the voltage regulator.
Ta | s | | Lag time constant of the voltage regulator.
Tk | s | | Lead time constant of the voltage regulator.
Tb | s | | Lag time constant of the lead-lag block.
Tc | s | | Lead time constant of the lead-lag block.
Va_lim_2 | p.u. | | Highest output of the regulator amplifier.
Va_lim_1 | p.u. | | Lowest output of the regulator amplifier.
Vr_lim_2 | p.u. | | Highest output of the voltage regulator.
Vr_lim_1 | p.u. | | Lowest output of the voltage regulator.
Te | s | | Time constant of the exciter field.
VFE_lim | p.u. | | Reference of the exciter field current limiter.
Kh | p.u. | | Gain of the exciter field current limiter.
VH_max | p.u. | | Highest output of the exciter field current limiter.
Th | s | | Lag time constant of the exciter field current limiter.
Tj | s | | Lead time constant of the exciter field current limiter.
Kc | p.u. | | Loading factor of the rectifier, from its commutating reactance.
Kd | p.u. | | Demagnetising factor: how much the generator field current loads the exciter.
Ke | p.u. | | Exciter constant related to its self-excited field.
E_sat_1 | p.u. | | First exciter voltage at which its saturation is given.
Se_1 | p.u. | | Saturation of the exciter at the first voltage.
E_sat_2 | p.u. | | Second exciter voltage at which its saturation is given.
Se_2 | p.u. | | Saturation of the exciter at the second voltage.

[ST5B]
TC1 | s | | First lead time constant of the regulator.
TB1 | s | | First lag time constant of the regulator.
TC2 | s | | Second lead time constant of the regulator.
TB2 | s | | Second lag time constant of the regulator.
T1 | s | | Time constant of the firing circuit.
TUC1 | s | | First lead time constant while the underexcitation limiter acts.
TUB1 | s | | First lag time constant while the underexcitation limiter acts.
TUC2 | s | | Second lead time constant while the underexcitation limiter acts.
TUB2 | s | | Second lag time constant while the underexcitation limiter acts.
TOC1 | s | | First lead time constant while the overexcitation limiter acts.
TOB1 | s | | First lag time constant while the overexcitation limiter acts.
TOC2 | s | | Second lead time constant while the overexcitation limiter acts.
TOB2 | s | | Second lag time constant while the overexcitation limiter acts.

[ST6B]
OEL_Flag | - | | Where the overexcitation limiter acts: 1 before the high-value gate, 2 after it.
Tr | s | | Time constant of the filter on the measured terminal voltage.
K_pa | p.u. | | Proportional gain of the voltage regulator.
K_ia | p.u./s | | Integral gain of the voltage regulator.
K_da | p.u. s | | Derivative gain of the voltage regulator.
T_da | s | | Time constant of the derivative channel.
Va_lim_2 | p.u. | | Highest output of the voltage regulator.
Va_lim_1 | p.u. | | Lowest output of the voltage regulator.
K_ff | p.u. | | Feed-forward gain of the inner field voltage regulator.
K_m | p.u. | | Forward gain of the inner field voltage regulator.
K_ci | p.u. | | Gain that adjusts the limit of the field current.
K_lr | p.u. | | Gain of the field current limiter.
I_lr | p.u. | | Field current at which its limiter starts to act.
Vr_lim_2 | p.u. | | Highest output of the rectifier control.
Vr_lim_1 | p.u. | | Lowest output of the rectifier control.
Kg | p.u. | | Feedback gain of the inner field voltage regulator.
Tg | s | | Time constant of the feedback of the inner field voltage regulator.

[ST7B]
TG | s | | Lead time constant of the input block.
TF | s | | Lag time constant of the input block.
VMAX | p.u. | | Highest voltage reference.
VMIN | p.u. | | Lowest voltage reference.
KPA | p.u. | | Proportional gain of the regulator.
KH | p.u. | | Gain with which the field voltage feedback moves the lower limit of the regulator.
KL | p.u. | | Gain with which the field voltage feedback moves the upper limit of the regulator.
KIA | p.u. | | Gain of the feedback from the field voltage.
TIA | s | | Time constant of the feedback from the field voltage.

[ST8C]
OEL_Flag | - | | Where the overexcitation limiter acts: below 2 at the voltage error, 2 at a gate.
UEL_Flag | - | | Where the underexcitation limiter acts: below 2 at the voltage error, 2 at a gate.
SCL_Flag | - | | Where the stator current limiter acts: below 2 at the voltage error, 2 at the gates.
SW1_Flag | - | | Supply of the exciter: below 2 from the terminal voltage, 2 independent of it.
Tr | s | | Time constant of the filter on the measured terminal voltage.
K_pr | p.u. | | Proportional gain of the voltage regulator.
K_ir | p.u./s | | Integral gain of the voltage regulator.
Vpi_lim_2 | p.u. | | Highest output of the voltage regulator.
Vpi_lim_1 | p.u. | | Lowest output of the voltage regulator.
K_pa | p.u. | | Proportional gain of the field current regulator.
K_ia | p.u./s | | Integral gain of the field current regulator.
Va_lim_2 | p.u. | | Highest output of the field current regulator.
Va_lim_1 | p.u. | | Lowest output of the field current regulator.
K_a | p.u. | | Gain of the rectifier bridge.
T_a | s | | Time constant of the rectifier bridge.
Vr_lim_2 | p.u. | | Highest output of the rectifier control.
Vr_lim_1 | p.u. | | Lowest output of the rectifier control.
K_f | p.u. | | Feedback gain from the field current.
T_f | s | | Time constant of the feedback from the field current.
K_c1 | p.u. | | Loading factor of the first rectifier, from its commutating reactance.
K_p | p.u. | | Gain of the supply from the terminal voltage.
K_i1 | p.u. | 1/mI | Gain of the first supply from the terminal current.
X_l | p.u. | mZ | Reactance of the potential source.
\u03b8_p | deg | | Phase angle of the potential circuit.
VB1_max | p.u. | | Highest voltage of the first supply.
K_c2 | p.u. | | Loading factor of the second rectifier, from its commutating reactance.
K_i2 | p.u. | 1/mI | Gain of the second supply from the terminal current.
VB2_max | p.u. | | Highest voltage of the second supply.
"""

STABILISERS = """
[group:PSS]
LSMAX | p.u. | | Highest output of the stabiliser.
LSMIN | p.u. | | Lowest output of the stabiliser.
VCU | p.u. | | Terminal voltage above which the output is set to zero.
VCL | p.u. | | Terminal voltage below which the output is set to zero.
VSTMAX | p.u. | | Highest output of the stabiliser.
VSTMIN | p.u. | | Lowest output of the stabiliser.
IC1 | - | | What the first input signal is, by the number PSS/E gives it.
IB1 | - | | Bus the first input signal is measured at, 0 for the terminals of the machine.
IC2 | - | | What the second input signal is, by the number PSS/E gives it.
IB2 | - | | Bus the second input signal is measured at, 0 for the terminals of the machine.

[IEEEST]
MODE | - | | Input signal: 1 rotor speed, 2 bus frequency, 3 electrical power, 4 accelerating power, 5 bus voltage, 6 rate of change of the bus voltage.
A1 | s | | Coefficient of s in the first denominator of the filter.
A2 | s^2 | | Coefficient of s squared in the first denominator of the filter.
A3 | s | | Coefficient of s in the second denominator of the filter.
A4 | s^2 | | Coefficient of s squared in the second denominator of the filter.
A5 | s | | Coefficient of s in the numerator of the filter.
A6 | s^2 | | Coefficient of s squared in the numerator of the filter.
T1 | s | | Lead time constant of the first lead-lag block.
T2 | s | | Lag time constant of the first lead-lag block.
T3 | s | | Lead time constant of the second lead-lag block.
T4 | s | | Lag time constant of the second lead-lag block.
T5 | s | | Time constant in the numerator of the washout.
T6 | s | | Time constant in the denominator of the washout.
KS | p.u. | | Gain of the stabiliser. A power at its input is per unit of the power of the machine.

[ST2CUT IEE2ST]
K1 | p.u. | | Gain on the first input signal. A power there is per unit of the power of the machine.
K2 | p.u. | | Gain on the second input signal. A power there is per unit of the power of the machine.
T1 | s | | Time constant of the filter on the first input signal.
T2 | s | | Time constant of the filter on the second input signal.
T3 | s | | Time constant in the numerator of the washout.
T4 | s | | Time constant in the denominator of the washout.
T5 | s | | Lead time constant of the first lead-lag block.
T6 | s | | Lag time constant of the first lead-lag block.
T7 | s | | Lead time constant of the second lead-lag block.
T8 | s | | Lag time constant of the second lead-lag block.
T9 | s | | Lead time constant of the third lead-lag block.
T10 | s | | Lag time constant of the third lead-lag block.

[ST2CUT]
MODE | - | | First input signal: 0 none, 1 rotor speed, 2 bus frequency, 3 electrical power, 4 accelerating power, 5 bus voltage, 6 rate of change of the bus voltage.
MODE2 | - | | Second input signal, by the same numbers as the first.
VCU | p.u. | | How far the voltage can rise above its value at the start before the output is set to zero.
VCL | p.u. | | How far the voltage can fall below its value at the start, as a negative number, before the output is set to zero.

[PSS2A PSS2B]
M | - | | Exponent of the denominator of the ramp-tracking filter.
N | - | | Exponent of the ramp-tracking filter as a whole.
TW1 | s | | First washout time constant of the first input.
TW2 | s | | Second washout time constant of the first input.
T6 | s | | Time constant of the filter on the first input.
TW3 | s | | First washout time constant of the second input.
TW4 | s | | Second washout time constant of the second input.
T7 | s | | Time constant of the filter on the second input.
KS2 | p.u. | | Gain on the second input, usually T7 over twice the inertia constant.
KS3 | p.u. | | Gain with which the second input is added to the first, usually 1.
T8 | s | | Lead time constant of the ramp-tracking filter.
T9 | s | | Lag time constant of the ramp-tracking filter.
KS1 | p.u. | | Gain of the stabiliser.
T1 | s | | Lead time constant of the first lead-lag block.
T2 | s | | Lag time constant of the first lead-lag block.
T3 | s | | Lead time constant of the second lead-lag block.
T4 | s | | Lag time constant of the second lead-lag block.

[PSS2B]
T10 | s | | Lead time constant of the third lead-lag block.
T11 | s | | Lag time constant of the third lead-lag block.
VS1MAX | p.u. | | Highest value of the first input.
VS1MIN | p.u. | | Lowest value of the first input.
VS2MAX | p.u. | | Highest value of the second input.
VS2MIN | p.u. | | Lowest value of the second input.

[PSS3B]
ICS1 | - | | What the first input signal is, by the number PSS/E gives it.
REMBUS1 | - | | Bus the first input signal is measured at, 0 for the terminals of the machine.
ICS2 | - | | What the second input signal is, by the number PSS/E gives it.
REMBUS2 | - | | Bus the second input signal is measured at, 0 for the terminals of the machine.
KS1 | p.u. | | Gain on the first input signal.
T1 | s | | Time constant of the filter on the first input signal.
TW1 | s | | Washout time constant of the first input signal.
KS2 | p.u. | | Gain on the second input signal.
T2 | s | | Time constant of the filter on the second input signal.
TW2 | s | | Washout time constant of the second input signal.
TW3 | s | | Washout time constant after the two signals are added.
A1 | s | | Coefficient of s in the numerator of the first filter.
A2 | s^2 | | Coefficient of s squared in the numerator of the first filter.
A3 | s | | Coefficient of s in the denominator of the first filter.
A4 | s^2 | | Coefficient of s squared in the denominator of the first filter.
A5 | s | | Coefficient of s in the numerator of the second filter.
A6 | s^2 | | Coefficient of s squared in the numerator of the second filter.
A7 | s | | Coefficient of s in the denominator of the second filter.
A8 | s^2 | | Coefficient of s squared in the denominator of the second filter.

[STAB1]
KoverT | p.u./s | | Gain of the stabiliser over its washout time constant T.
T | s | | Washout time constant.
T1overT3 | - | | Ratio of the lead to the lag time constant in the first lead-lag block.
T3 | s | | Lag time constant of the first lead-lag block.
T2overT4 | - | | Ratio of the lead to the lag time constant in the second lead-lag block.
T4 | s | | Lag time constant of the second lead-lag block.

[STAB1 STAB2A]
HLIM | p.u. | | Limit of the output, the same in both directions.

[STAB2A]
K2 | p.u. | | Gain of each washout stage on the electrical power.
T2 | s | | Time constant of each washout stage.
K3 | p.u. | | Gain of the path with a lag.
T3 | s | | Time constant of the path with a lag.
K4 | p.u. | | Gain of the direct path.
K5 | p.u. | | Gain of each output stage.
T5 | s | | Time constant of each output stage.

[STAB3]
Tt | s | | Time constant of the power transducer.
TX1 | s | | Time constant of the lag on the power error.
TX2 | s | | Time constant of the washout.
KX | p.u. | | Gain of the washout.
VLIM | p.u. | | Limit of the output, the same in both directions.

[STAB4]
KX | p.u. | | Gain of the washout.
TT | s | | Time constant of the power transducer.
TX1 | s | | Lag time constant of the first lead-lag block.
TX2 | s | | Time constant of the washout.
Ta | s | | Lead time constant of the first lead-lag block.
Tb | s | | Lead time constant of the second lead-lag block.
Tc | s | | Lag time constant of the second lead-lag block.
Td | s | | Time constant of the first output filter.
Te | s | | Time constant of the second output filter.
L1 | p.u. | | Lowest output of the stabiliser.
L2 | p.u. | | Highest output of the stabiliser.

[STABNI]
K | p.u. | | Gain on the electrical power.
T1 | s | | Lead time constant.
T2 | s | | Time constant of the power transducer.
T0 | s | | Time constant of the washouts and of the filter after them.
LIMIT | p.u. | | Limit of the output, the same in both directions.

[IVOST IVOGO]
K1 | p.u. | | Gain of the first stage.
A1 | - | | Constant term in the numerator of the first stage.
A2 | - | | Constant term in the denominator of the first stage.
T1 | s | | Time constant in the numerator of the first stage.
T2 | s | | Time constant in the denominator of the first stage.
MAX1 | p.u. | | Highest output of the first stage.
MIN1 | p.u. | | Lowest output of the first stage.
K3 | p.u. | | Gain of the second stage.
A3 | - | | Constant term in the numerator of the second stage.
A4 | - | | Constant term in the denominator of the second stage.
T3 | s | | Time constant in the numerator of the second stage.
T4 | s | | Time constant in the denominator of the second stage.
MAX3 | p.u. | | Highest output of the second stage.
MIN3 | p.u. | | Lowest output of the second stage.
K5 | p.u. | | Gain of the third stage.
A5 | - | | Constant term in the numerator of the third stage.
A6 | - | | Constant term in the denominator of the third stage.
T5 | s | | Time constant in the numerator of the third stage.
T6 | s | | Time constant in the denominator of the third stage.
MAX5 | p.u. | | Highest output of the third stage.
MIN5 | p.u. | | Lowest output of the third stage.

[IEEEVC]
rc | p.u. | mZ | Resistance that compensates the terminal voltage for the current of the machine.
xc | p.u. | mZ | Reactance that compensates the terminal voltage for the current of the machine.

[COMP]
Xe | p.u. | mZ | Reactance that compensates the terminal voltage for the current of the machine.

[REMCMP]
JBUS | - | | Number of the bus whose voltage the exciter controls.

[MNLEX1 MNLEX2 MNLEX3]
KF2 | p.u. | | Gain of the rate feedback from the field voltage.
TF2 | s | | Time constant of the rate feedback.
KM | p.u. | | Gain of the limiter.
TM | s | | Time constant of the limiter.
MELMAX | p.u. | | Highest output of the limiter.

[MNLEX1]
K | p.u. | | Slope of the limit between the field current and the stator current.

[MNLEX2]
Q0 | p.u. | mP | Reactive power at the centre of the circle that is the limit, at rated voltage.
Radius | p.u. | mP | Radius of the circle that is the limit, at rated voltage.

[MNLEX3]
Q0 | p.u. | mP | Reactive power at which the straight line that is the limit starts, at rated voltage.
B | p.u. | | Slope of the straight line that is the limit.
"""

GOVERNORS = """
[group:TurbineGov]
Tn | MVA | | Rated power of the turbine. The rated power of the machine is used where it is 0.
wref0 | p.u. | | Speed reference.
R | p.u. | | Permanent droop: the speed change that moves the output by its rated power.
r | p.u. | | Temporary droop, which acts while the gate moves.
VMAX | p.u. | | Highest valve position.
VMIN | p.u. | | Lowest valve position.
pmax | p.u. | | Highest power of the turbine.
pmin | p.u. | | Lowest power of the turbine.
Dt | p.u. | | Damping of the turbine: the torque for a speed deviation of 1 p.u.
dbL | p.u. | | Lower end of the deadband on the speed deviation.
dbU | p.u. | | Upper end of the deadband on the speed deviation.
Tw | s | | Water starting time.
GMAX | p.u. | | Highest gate opening.
GMIN | p.u. | | Lowest gate opening.

[TGOV1 TGOV1DB TGOV1N TGOV1NDB TGOV1DU]
T1 | s | | Time constant of the steam valve.
T2 | s | | Lead time constant of the reheater.
T3 | s | | Lag time constant of the reheater.

[TGOV1DU]
DBH | p.u. | | Deadband above rated speed: the deviation it does not act on.
DBL | p.u. | | Deadband below rated speed: the deviation it does not act on, as a negative number.
TRATE | MW | | Rated power of the turbine. The rated power of the machine is used where it is 0.

[GAST]
KT | p.u. | | Gain of the loop that limits the exhaust temperature.
AT | p.u. | | Load limit at the ambient temperature.
T1 | s | | Time constant of the governor.
T2 | s | | Time constant of the combustion chamber.
T3 | s | | Time constant of the exhaust temperature measurement.

[TG2]
dbl | p.u. | | Lower end of the deadband on the speed deviation.
dbu | p.u. | | Upper end of the deadband on the speed deviation.
dbc | p.u. | | Output of the deadband while the deviation is inside it.
T1 | s | | Lead time constant of the governor.
T2 | s | | Lag time constant of the governor.

[HYGOV HYGOVDB]
R | p.u. | | Permanent droop: the speed change that moves the gate by its full stroke.
GMAX | p.u. | | Highest gate opening, in per unit of the full stroke.
GMIN | p.u. | | Lowest gate opening, in per unit of the full stroke.
VELM | p.u./s | | Highest speed of the gate, opening or closing, in full strokes a second.
qNL | p.u. | | Flow at no load and rated head, in per unit of the flow at full gate.
At | p.u. | tP | Gain of the turbine: the power for the flow above the one at no load.
Tf | s | | Time constant of the filter.
Tr | s | | Time constant of the temporary droop. ANDES does not use it.
Tg | s | | Time constant of the gate servomotor.

[HYGOV4]
At | p.u. | tP | Gain of the turbine: the power for the flow above the one at no load.
qNL | p.u. | | Flow at no load and rated head, in per unit of the flow at full gate.
Rperm | p.u. | | Permanent droop: the speed change that moves the gate by its full stroke.
Rtemp | p.u. | | Temporary droop, which acts while the gate moves.
UO | p.u./s | | Highest opening speed of the gate.
UC | p.u./s | | Highest closing speed of the gate, as a negative number.
PMAX | p.u. | | Highest gate opening.
PMIN | p.u. | | Lowest gate opening.
Tp | s | | Time constant of the pilot servomotor.
Tg | s | | Time constant of the gate servomotor.
Tr | s | | Time constant of the temporary droop.
Dturb | p.u. | | Damping of the turbine: the torque for a speed deviation of 1 p.u.
Hdam | p.u. | | Head at the dam, in per unit of the rated head.

[IEEEG1]
K | p.u. | | Gain of the governor, the inverse of the permanent droop.
T1 | s | | Lag time constant of the governor.
T2 | s | | Lead time constant of the governor.
T3 | s | | Time constant of the valve servomotor.
UO | p.u./s | tP | Highest opening speed of the valve.
UC | p.u./s | tP | Highest closing speed of the valve, as a negative number.
PMAX | p.u. | | Highest power of the turbine.
PMIN | p.u. | | Lowest power of the turbine.
T4 | s | | Time constant of the steam inlet.
T5 | s | | Time constant of the second boiler pass.
T6 | s | | Time constant of the third boiler pass.
T7 | s | | Time constant of the fourth boiler pass.
K1 | - | | Share of the power that the high-pressure shaft takes after the first boiler pass.
K2 | - | | Share of the power that the low-pressure shaft takes after the first boiler pass.
K3 | - | | Share of the power that the high-pressure shaft takes after the second boiler pass.
K4 | - | | Share of the power that the low-pressure shaft takes after the second boiler pass.
K5 | - | | Share of the power that the high-pressure shaft takes after the third boiler pass.
K6 | - | | Share of the power that the low-pressure shaft takes after the third boiler pass.
K7 | - | | Share of the power that the high-pressure shaft takes after the fourth boiler pass.
K8 | - | | Share of the power that the low-pressure shaft takes after the fourth boiler pass.

[IEESGO]
T1 | s | | Lag time constant of the controller.
T2 | s | | Lead time constant of the controller.
T3 | s | | Time constant of the governor.
T4 | s | | Time constant of the steam inlet.
T5 | s | | Time constant of the reheater.
T6 | s | | Time constant of the crossover pipe.
K1 | p.u. | tP | Gain of the governor, the inverse of the permanent droop.
K2 | - | | Share of the power that comes after the reheater.
K3 | - | | Share of the reheated power that comes after the crossover pipe.
PMAX | p.u. | | Highest power of the turbine.
PMIN | p.u. | | Lowest power of the turbine.

[DEGOV DEGOV1]
T1 | s | | First time constant of the electric control box.
T2 | s | | Second time constant of the electric control box.
T3 | s | | Lead time constant of the electric control box.
K | p.u. | mP | Gain of the actuator.
T4 | s | | Lead time constant of the actuator.
T5 | s | | First lag time constant of the actuator.
T6 | s | | Second lag time constant of the actuator.
TD | s | | Time from the fuel to the torque of the engine.
TMAX | p.u. | mP | Highest throttle position.
TMIN | p.u. | mP | Lowest throttle position.

[DEGOV1]
DROOP_CONTROL | - | | Signal of the droop: 0 for the throttle, 1 for the electrical power.
DROOP | p.u. | 1/mP | Permanent droop: the speed change that moves the output by its rated power.
TE | s | | Time constant of the power transducer.

[GGOV1]
RSELECT | - | | Signal of the droop: 1 electrical power, 0 none, -1 fuel valve stroke, -2 governor output.
FLAG | - | | Fuel supply: 0 independent of the speed, 1 in proportion to it.
R | p.u. | 1/tP | Permanent droop: the speed change that moves the output by its rated power.
TPELEC | s | | Time constant of the power transducer.
MAXERR | p.u. | | Highest speed error the governor takes.
MINERR | p.u. | | Lowest speed error the governor takes.
KPGOV | p.u. | | Proportional gain of the governor.
KIGOV | p.u./s | | Integral gain of the governor.
KDGOV | p.u. s | | Derivative gain of the governor.
TDGOV | s | | Time constant of the derivative channel.
VMAX | p.u. | | Highest valve position.
VMIN | p.u. | | Lowest valve position.
TACT | s | | Time constant of the actuator.
KTURB | p.u. | tP | Gain of the turbine, from the fuel flow to the power.
WFNL | p.u. | | Fuel flow at no load.
TB | s | | Lag time constant of the turbine.
TC | s | | Lead time constant of the turbine.
TENG | s | | Transport delay of the engine.
TFLOAD | s | | Time constant of the load limiter.
KPLOAD | p.u. | | Proportional gain of the load limiter.
KILOAD | p.u./s | | Integral gain of the load limiter.
LDREF | p.u. | tP | Reference of the load limiter.
DM | p.u. | tP | Damping of the turbine: the power for a speed deviation of 1 p.u.
ROPEN | p.u./s | | Highest opening speed of the valve.
RCLOSE | p.u./s | | Highest closing speed of the valve, as a negative number.
KIMW | p.u./s | | Integral gain of the slow controller that brings the power back to its set point.
ASET | p.u./s | | Acceleration at which its limiter starts to act.
KA | p.u. | | Gain of the acceleration limiter.
TA | s | | Time constant of the acceleration limiter.
TRATE | MW | | Rated power of the turbine. The rated power of the machine is used where it is 0.
DB | p.u. | | Deadband of the governor.
TSA | s | | Lead time constant of the temperature measurement.
TSB | s | | Lag time constant of the temperature measurement.
RUP | p.u./s | | Highest rate at which the load limit rises.
RDOWN | p.u./s | | Highest rate at which the load limit falls, as a negative number.

[HYGOV2]
KP | p.u. | | Proportional gain on the speed error.
KI | p.u./s | | Integral gain on the speed error.
KA | p.u. | | Gain of the governor.
T1 | s | | Lead time constant of the governor.
T2 | s | | Lead time constant of the gate speed.
T3 | s | | Lag time constant of the governor.
T4 | s | | Lag time constant of the gate speed.
T5 | s | | Lead time constant of the water column.
T6 | s | | Lag time constant of the water column.
TR | s | | Time constant of the temporary droop.
r | p.u. | | Temporary droop, which acts while the gate moves.
R | p.u. | | Permanent droop: the speed change that moves the gate by its full stroke.
VGMAX | p.u./s | | Highest speed of the gate, opening or closing.
PMAX | p.u. | mP | Power of the turbine at full gate.

[IEEEG2]
K | p.u. | mP | Gain of the governor, the inverse of the permanent droop.
T1 | s | | First lag time constant of the governor.
T2 | s | | Lead time constant of the governor.
T3 | s | | Second lag time constant of the governor.
PMAX | p.u. | mP | Highest power of the turbine.
PMIN | p.u. | mP | Lowest power of the turbine.
T4 | s | | Water starting time.

[IEEEG3]
TG | s | | Time constant of the gate servomotor.
TP | s | | Time constant of the pilot valve.
UO | p.u./s | | Highest opening speed of the gate.
UC | p.u./s | | Highest closing speed of the gate, as a negative number.
PMAX | p.u. | | Highest gate opening.
PMIN | p.u. | | Lowest gate opening.
SIGMA | p.u. | | Permanent droop: the speed change that moves the gate by its full stroke.
DELTA | p.u. | | Temporary droop, which acts while the gate moves.
TR | s | | Time constant of the temporary droop.
TW | s | | Water starting time.
A11 | p.u. | | Change of the turbine flow with the head.
A13 | p.u. | | Change of the turbine flow with the gate opening.
A21 | p.u. | mP | Change of the turbine power with the head.
A23 | p.u. | mP | Change of the turbine power with the gate opening.

[PIDGOV]
FEEDBACK | - | | Signal of the droop: 0 for the electrical power, 1 for the gate opening.
RPERM | p.u. | 1/mP | Permanent droop: the speed change that moves the output by its rated power.
TREG | s | | Time constant of the speed detector.
KP | p.u. | | Proportional gain of the governor.
KI | p.u./s | | Integral gain of the governor.
KD | p.u. s | | Derivative gain of the governor.
TA | s | | Time constant of the controller.
TB | s | | Time constant of the gate servomotor.
DTURB | p.u. | mP | Damping of the turbine: the torque for a speed deviation of 1 p.u.
G0 | p.u. | | Gate opening at no load.
G1 | p.u. | | Intermediate gate opening.
P1 | p.u. | mP | Power at the gate opening G1.
G2 | p.u. | | Second intermediate gate opening.
P2 | p.u. | mP | Power at the gate opening G2.
P3 | p.u. | mP | Power at full gate.
ATW | - | | Factor on the water starting time.
TW | s | | Water starting time.
VELMAX | p.u./s | | Highest opening speed of the gate.
VELMIN | p.u./s | | Highest closing speed of the gate, as a negative number.

[WPIDHY]
T_reg | s | | Time constant of the power transducer.
reg | p.u. | 1/mP | Permanent droop: the speed change that moves the output by its rated power.
Kp | p.u. | | Proportional gain of the governor.
Ki | p.u./s | | Integral gain of the governor.
Kd | p.u. s | | Derivative gain of the governor.
Ta | s | | Time constant of the controller.
Tb | s | | Time constant of the gate servomotor.
V_lim_2 | p.u./s | | Highest opening speed of the gate.
V_lim_1 | p.u./s | | Highest closing speed of the gate, as a negative number.
G_lim_2 | p.u. | | Highest gate opening.
G_lim_1 | p.u. | | Lowest gate opening.
P_lim_2 | p.u. | mP | Highest power of the turbine.
P_lim_1 | p.u. | mP | Lowest power of the turbine.
D | p.u. | mP | Damping of the turbine: the torque for a speed deviation of 1 p.u.
gate_openings_1 | p.u. | | Gate opening at no load.
gate_openings_2 | p.u. | | First intermediate gate opening.
gate_openings_3 | p.u. | | Second intermediate gate opening.
power_gate_openings_1 | p.u. | mP | Power at the first intermediate gate opening.
power_gate_openings_2 | p.u. | mP | Power at the second intermediate gate opening.
power_gate_openings_3 | p.u. | mP | Power at full gate.

[LCFB1]
FREQUENCY_BIAS_FLAG | - | | 1 when a speed deviation changes the power reference, 0 when it does not.
POWER_CONTROL_FLAG | - | | 1 when the power is controlled to its reference, 0 when it is not.
FB | p.u. | mP | Frequency bias: the power for a speed deviation of 1 p.u.
TPELEC | s | | Time constant of the power transducer.
DB | p.u. | mP | Deadband on the power error.
EMAX | p.u. | mP | Largest power error the controller takes.
KP | p.u. | | Proportional gain of the controller.
KI | p.u./s | | Integral gain of the controller.
LRMAX | p.u. | | Largest correction of the reference of the governor.
"""

RENEWABLES = """
[REGCA1 REGCP1]
Tg | s | | Time constant of the converter current control.
Rrpwr | p.u./s | mI | Highest rate at which the active current recovers after a voltage dip.
Brkpt | p.u. | | Voltage above which the active current is no longer limited by the low voltage logic.
Zerox | p.u. | | Voltage below which the low voltage logic takes the active current to zero.
Lvpl1 | p.u. | mI | Limit of the active current at the voltage Brkpt.
Volim | p.u. | | Terminal voltage above which the reactive current is cut back.
Lvpnt1 | p.u. | | Voltage above which the active current is delivered in full.
Lvpnt0 | p.u. | | Voltage below which no active current is delivered.
Iolim | p.u. | | Lowest reactive current at a high terminal voltage.
Tfltr | s | | Time constant of the voltage filter of the low voltage logic.
Khv | p.u. | mI | Gain that cuts back the reactive current at a high terminal voltage.
Iqrmax | p.u./s | mI | Highest rate at which the reactive current rises.
Iqrmin | p.u./s | mI | Highest rate at which the reactive current falls, as a negative number.
Accel | - | | Acceleration factor of the network solution, for the reactive current at a high voltage.

[REGCV1 REGCV2]
Tc | s | | Time constant of the switching of the converter.
kw | p.u. | mP | Power for a speed deviation of 1 p.u., the inverse of the droop.
kv | p.u. | 1/mP | Droop of the voltage on the reactive power.
M | s | | Starting time of the virtual machine, twice its inertia constant H.
D | p.u. | | Damping of the virtual machine: the power for a speed deviation of 1 p.u.
ra | p.u. | | Resistance between the converter and the bus.
xs | p.u. | | Reactance between the converter and the bus.
Kpvd | p.u. | | Proportional gain of the voltage controller in the d axis.
Kivd | p.u./s | | Integral gain of the voltage controller in the d axis.
Kpvq | p.u. | | Proportional gain of the voltage controller in the q axis.
Kivq | p.u./s | | Integral gain of the voltage controller in the q axis.

[REGCV1]
KpId | p.u. | 1/mI | Proportional gain of the current controller in the d axis.
KiId | p.u./s | 1/mI | Integral gain of the current controller in the d axis.
KpIq | p.u. | 1/mI | Proportional gain of the current controller in the q axis.
KiIq | p.u./s | 1/mI | Integral gain of the current controller in the q axis.

[REGCV2]
Tiq | s | | Time constant of the current control in the q axis.
Tid | s | | Time constant of the current control in the d axis.

[REGF1 REGF2 REGF3]
rf | p.u. | | Resistance between the converter and the bus.
xf | p.u. | | Reactance between the converter and the bus.
Vdip | p.u. | | Voltage below which the states of the controller are held.
Tfrz | s | | Time for which the states are still held after the voltage has recovered.
dwmax | rad/s | | Highest deviation of the frequency.
dwmin | rad/s | | Lowest deviation of the frequency.
wdrp | p.u. | 1/mP | Droop of the frequency on the active power.
Tr | s | | Time constant of the power transducers.
Te | s | | Time constant of the output voltage of the converter.
KPi | p.u. | 1/mI | Proportional gain of the current controller.
KIi | p.u./s | 1/mI | Integral gain of the current controller.
KPv | p.u. | mI | Proportional gain of the voltage controller.
KIv | p.u./s | mI | Integral gain of the voltage controller.
Pmax | p.u. | | Highest active power.
Pmin | p.u. | | Lowest active power.
KPplim | p.u. | | Proportional gain of the active power limiter.
KIplim | p.u./s | | Integral gain of the active power limiter.
Qmax | p.u. | | Highest reactive power.
Qmin | p.u. | | Lowest reactive power.
KPqlim | p.u. | | Proportional gain of the reactive power limiter.
KIqlim | p.u./s | | Integral gain of the reactive power limiter.
Tpm | s | | Time constant of the power references.

[REGF1 REGF2]
Qdrp | p.u. | 1/mP | Droop of the voltage on the reactive power.

[REGF3]
Qdrp | p.u. | | Droop of the voltage on the reactive power: how far the voltage falls at the rated reactive power.

[REGF2]
mf | s | mP | Inertia of the virtual machine.
dd | p.u. | mP | Damping of the virtual machine: the power for a frequency deviation of 1 p.u.

[REECA1 REECA1E REECA1G REECB1]
Vdip | p.u. | | Voltage below which extra reactive current is injected.
Vup | p.u. | | Voltage above which extra reactive current is absorbed.
Trv | s | | Time constant of the filter on the measured voltage.
dbd1 | p.u. | | Lower end of the deadband on the voltage error, 0 or negative.
dbd2 | p.u. | | Upper end of the deadband on the voltage error, 0 or positive.
Kqv | p.u. | mI | Gain from the voltage error to the extra reactive current.
Iqh1 | p.u. | mI | Highest extra reactive current.
Iql1 | p.u. | mI | Lowest extra reactive current.
Vref0 | p.u. | | Voltage reference of the extra reactive current. The voltage at the start is used where it is 0.
Tp | s | | Time constant of the filter on the measured active power.
QMax | p.u. | | Highest reference of the reactive power control.
QMin | p.u. | | Lowest reference of the reactive power control.
VMAX | p.u. | | Highest reference of the voltage control.
VMIN | p.u. | | Lowest reference of the voltage control.
Kqp | p.u. | 1/mP | Proportional gain of the reactive power control.
Kqi | p.u./s | 1/mP | Integral gain of the reactive power control.
Kvp | p.u. | mI | Proportional gain of the voltage control.
Kvi | p.u./s | mI | Integral gain of the voltage control.
Tiq | s | | Time constant of the reactive current reference when the voltage control is off.
dPmax | p.u./s | mP | Highest rate at which the active power reference rises.
dPmin | p.u./s | mP | Highest rate at which the active power reference falls, as a negative number.
PMAX | p.u. | | Highest active power reference.
PMIN | p.u. | | Lowest active power reference.
Imax | p.u. | | Highest current of the converter.
Tpord | s | | Time constant of the filter on the active power reference.

[REECA1 REECA1E REECA1G]
Iqfrz | p.u. | mI | Extra reactive current that is held for the time Thld after a voltage dip.
Thld | s | | Time for which the extra reactive current is held after a voltage dip. A negative value keeps it as during the dip for that long.
Thld2 | s | | Time for which the limit of the active current is held after a voltage dip.
Vref1 | p.u. | | Voltage reference of the inner control when VFLAG is 0.
Vq1 | p.u. | | Voltage of point 1 on the curve that limits the reactive current.
Iq1 | p.u. | | Reactive current of point 1 on that curve.
Vq2 | p.u. | | Voltage of point 2 on the curve that limits the reactive current.
Iq2 | p.u. | | Reactive current of point 2 on that curve.
Vq3 | p.u. | | Voltage of point 3 on the curve that limits the reactive current.
Iq3 | p.u. | | Reactive current of point 3 on that curve.
Vq4 | p.u. | | Voltage of point 4 on the curve that limits the reactive current.
Iq4 | p.u. | | Reactive current of point 4 on that curve.
Vp1 | p.u. | | Voltage of point 1 on the curve that limits the active current.
Ip1 | p.u. | | Active current of point 1 on that curve.
Vp2 | p.u. | | Voltage of point 2 on the curve that limits the active current.
Ip2 | p.u. | | Active current of point 2 on that curve.
Vp3 | p.u. | | Voltage of point 3 on the curve that limits the active current.
Ip3 | p.u. | | Active current of point 3 on that curve.
Vp4 | p.u. | | Voltage of point 4 on the curve that limits the active current.
Ip4 | p.u. | | Active current of point 4 on that curve.

[REECA1E REECA1G]
Kf | p.u. | mP | Gain from the frequency deviation to the active power reference.

[REECA1E]
Kdf | p.u. s | mP | Gain from the rate of change of the frequency to the active power reference.

[REPCA1]
Tfltr | s | | Time constant of the filter on the measured voltage or reactive power.
Kp | p.u. | | Proportional gain of the voltage or reactive power control. A reactive power is per unit of the power of the converter.
Ki | p.u./s | | Integral gain of the voltage or reactive power control. A reactive power is per unit of the power of the converter.
Tft | s | | Lead time constant of the reactive power command.
Tfv | s | | Lag time constant of the reactive power command.
Vfrz | p.u. | | Voltage below which the integral of the reactive power control is held.
Rc | p.u. | mZ | Resistance that compensates the voltage for the current of the line.
Xc | p.u. | mZ | Reactance that compensates the voltage for the current of the line.
Kc | p.u. | 1/mP | Droop of the voltage on the reactive power of the plant.
emax | p.u. | | Highest error of the voltage or reactive power control. A reactive power is per unit of the power of the converter.
emin | p.u. | | Lowest error of the voltage or reactive power control. A reactive power is per unit of the power of the converter.
dbd1 | p.u. | | Lower end of the deadband on the voltage or reactive power error. A reactive power is per unit of the power of the converter.
dbd2 | p.u. | | Upper end of the deadband on the voltage or reactive power error. A reactive power is per unit of the power of the converter.
Qmax | p.u. | | Highest reactive power command, or voltage command where the electrical control takes one. A reactive power is per unit of the power of the converter.
Qmin | p.u. | | Lowest reactive power command, or voltage command where the electrical control takes one. A reactive power is per unit of the power of the converter.
Kpg | p.u. | | Proportional gain of the active power control.
Kig | p.u./s | | Integral gain of the active power control.
Tp | s | | Time constant of the filter on the measured active power.
fdbd1 | p.u. | | Lower end of the deadband on the frequency error.
fdbd2 | p.u. | | Upper end of the deadband on the frequency error.
femax | p.u. | mP | Highest error of the active power control.
femin | p.u. | mP | Lowest error of the active power control.
Pmax | p.u. | mP | Highest active power command.
Pmin | p.u. | mP | Lowest active power command.
Tg | s | | Time constant of the active power command.
Ddn | p.u. | mP | Power for a frequency error of 1 p.u. when the frequency is high, the inverse of the droop.
Dup | p.u. | mP | Power for a frequency error of 1 p.u. when the frequency is low, the inverse of the droop.

[WTARA1]
Ka | p.u./deg | mP | Gain from the pitch angle to the mechanical power.
theta0 | deg | | Pitch angle at the start.

[WTARV1]
nblade | - | | Number of blades of a turbine.
ngen | - | | Number of turbines the model stands for.
npole | - | | Number of poles of the generator.
R | m | | Radius of the rotor.
ngb | - | | Ratio of the gear box.
rho | kg/m3 | | Density of the air.

[WTDS WTDTA1]
H | s | | Inertia constant of the turbine and the generator together.
w0 | p.u. | | Speed at the start, where no torque model sets it.

[WTDS]
D | p.u. | | Damping: the torque for a speed deviation of 1 p.u.

[WTDTA1]
DAMP | p.u. | | Damping of the generator: the torque for a speed deviation of 1 p.u.
Htfrac | - | | Share of the inertia that is in the turbine.
Freq1 | p.u. | | First torsional frequency of the shaft, in per unit of the rated frequency.
Dshaft | p.u. | | Damping of the shaft: the torque for a speed difference of 1 p.u.

[WTPTA1]
Kiw | deg/p.u./s | | Integral gain from the speed error to the pitch angle.
Kpw | deg/p.u. | | Proportional gain from the speed error to the pitch angle.
Kic | deg/p.u./s | 1/mP | Integral gain from the power error to the pitch angle.
Kpc | deg/p.u. | 1/mP | Proportional gain from the power error to the pitch angle.
Kcc | p.u. | 1/mP | Gain with which the power error is added to the speed error.
Tp | s | | Time constant of the blades.
thmax | deg | | Highest pitch angle.
thmin | deg | | Lowest pitch angle.
dthmax | deg/s | | Highest rate at which the pitch angle rises.
dthmin | deg/s | | Highest rate at which the pitch angle falls, as a negative number.

[WTTQA1]
Kip | p.u./s | | Integral gain of the torque control. The torque is per unit of the rating of the turbine.
Kpp | p.u. | | Proportional gain of the torque control. The torque is per unit of the rating of the turbine.
Tp | s | | Time constant of the filter on the measured power.
Twref | s | | Time constant of the speed reference.
Temax | p.u. | | Highest torque.
Temin | p.u. | | Lowest torque.
p1 | p.u. | | Power of point 1 on the curve from the power to the speed reference.
sp1 | p.u. | | Speed of point 1 on that curve.
p2 | p.u. | | Power of point 2 on the curve from the power to the speed reference.
sp2 | p.u. | | Speed of point 2 on that curve.
p3 | p.u. | | Power of point 3 on the curve from the power to the speed reference.
sp3 | p.u. | | Speed of point 3 on that curve.
p4 | p.u. | | Power of point 4 on the curve from the power to the speed reference.
sp4 | p.u. | | Speed of point 4 on that curve.
Tn | MVA | | Rated power of the turbine. The rated power of the converter is used where none is given.

[PVD1 ESD1 EV1 EV2]
xc | p.u. | | Reactance that compensates the voltage for the current of the device.
qmx | p.u. | | Highest reactive power.
qmn | p.u. | | Lowest reactive power.
pmx | p.u. | | Highest active power.
v0 | p.u. | | Voltage below which more reactive power is given.
v1 | p.u. | | Voltage above which reactive power is taken.
dqdv | p.u. | | Change of the reactive power with the voltage, as a negative number.
fdbd | Hz | | Deadband of the frequency droop, as a negative number.
ddn | p.u./Hz | | Power for each hertz of frequency deviation outside the deadband.
ialim | p.u. | | Highest current of the inverter.
vt0 | p.u. | | Voltage below which the output is zero.
vt1 | p.u. | | Voltage below which the output starts to be cut back.
vt2 | p.u. | | Voltage above which the output starts to be cut back.
vt3 | p.u. | | Voltage above which the output is zero.
vrflag | - | | Share of the output that comes back after a voltage trip, from 0 for none to 1 for all.
ft0 | Hz | | Frequency below which the output is zero.
ft1 | Hz | | Frequency below which the output starts to be cut back.
ft2 | Hz | | Frequency above which the output starts to be cut back.
ft3 | Hz | | Frequency above which the output is zero.
frflag | - | | Share of the output that comes back after a frequency trip, from 0 for none to 1 for all.
tip | s | | Time constant of the active current.
tiq | s | | Time constant of the reactive current.
recflag | - | | 1 when the output is cut back at an abnormal voltage or frequency, 0 when it is not.

[ESD1 EV1 EV2]
Tf | s | | Time constant of the integrator of the state of charge. It is 1 for a charge that follows the energy.
SOCmin | - | | Lowest state of charge, from 0 to 1.
SOCmax | - | | Highest state of charge, from 0 to 1.
SOCinit | - | | State of charge at the start, from 0 to 1.
En | MWh | | Energy the battery holds when it is full.
EtaC | - | | Efficiency while charging, from 0 to 1.
EtaD | - | | Efficiency while discharging, from 0 to 1.

[EV1 EV2]
pmn | p.u. | | Lowest active power, negative while charging.

[EV2]
pcap | - | | Factor on the power limit pmx, from -1 to 1.

[DGPRCT1 DGPRCTExt]
fen | - | | 1 when the frequency protection is on, 0 when it is off.
Ven | - | | 1 when the voltage protection is on, 0 when it is off.
fl1 | Hz | | First threshold of the underfrequency protection.
fl2 | Hz | | Second threshold of the underfrequency protection.
fl3 | Hz | | Third threshold of the underfrequency protection.
fu1 | Hz | | First threshold of the overfrequency protection.
fu2 | Hz | | Second threshold of the overfrequency protection.
fu3 | Hz | | Third threshold of the overfrequency protection.
Tfl1 | s | | Time the frequency can stay between fl2 and fl1 before the device trips.
Tfl2 | s | | Time the frequency can stay between fl3 and fl2 before the device trips.
Tfu1 | s | | Time the frequency can stay between fu1 and fu2 before the device trips.
Tfu2 | s | | Time the frequency can stay between fu2 and fu3 before the device trips.
vl1 | p.u. | | First threshold of the undervoltage protection.
vl2 | p.u. | | Second threshold of the undervoltage protection.
vl3 | p.u. | | Third threshold of the undervoltage protection.
vl4 | p.u. | | Fourth threshold of the undervoltage protection.
vu1 | p.u. | | First threshold of the overvoltage protection.
vu2 | p.u. | | Second threshold of the overvoltage protection.
vu3 | p.u. | | Third threshold of the overvoltage protection.
Tvl1 | s | | Time the voltage can stay between vl2 and vl1 before the device trips.
Tvl2 | s | | Time the voltage can stay between vl3 and vl2 before the device trips.
Tvl3 | s | | Time the voltage can stay between vl4 and vl3 before the device trips.
Tvu1 | s | | Time the voltage can stay between vu1 and vu2 before the device trips.
Tvu2 | s | | Time the voltage can stay between vu2 and vu3 before the device trips.
Tres | s | | Time after which the timers start again from zero.

[DERA1]
Pf_Flag | - | | 1 when the power factor is held, 0 when the reactive power is.
Freq_Flag | - | | 1 when the device answers the frequency, 0 when it does not.
PQ_Flag | - | | Which current comes first at the limit: 0 for the reactive, 1 for the active.
Gen_Flag | - | | 1 for a generator, 0 for storage, which can also take power.
Vtrip_Flag | - | | 1 when the voltage protection is on, 0 when it is off.
Ftrip_Flag | - | | 1 when the frequency protection is on, 0 when it is off.
T_rv | s | | Time constant of the filter on the measured voltage.
Trf | s | | Time constant of the filter on the measured frequency.
dbd_pnts_1 | p.u. | | Lower end of the deadband on the voltage error, 0 or negative.
dbd_pnts_2 | p.u. | | Upper end of the deadband on the voltage error, 0 or positive.
K_qv | p.u. | dI | Gain from the voltage error to the reactive current.
c12 | p.u. | | Voltage reference. The voltage at the start is used where it is 0.
Tp | s | | Time constant of the filter on the measured power.
T_iq | s | | Time constant of the reactive current reference.
D_dn | p.u. | dP | Power for a frequency error of 1 p.u. when the frequency is high, the inverse of the droop.
D_up | p.u. | dP | Power for a frequency error of 1 p.u. when the frequency is low, the inverse of the droop.
fdbd_pnts_1 | p.u. | | Lower end of the deadband on the frequency error.
fdbd_pnts_2 | p.u. | | Upper end of the deadband on the frequency error.
fe_lim_2 | p.u. | dP | Highest error of the active power control.
fe_lim_1 | p.u. | dP | Lowest error of the active power control.
P_lim_2 | p.u. | dP | Highest active power.
P_lim_1 | p.u. | dP | Lowest active power.
dP_lim_2 | p.u./s | dP | Highest rate at which the active power reference rises.
dP_lim_1 | p.u./s | dP | Highest rate at which the active power reference falls, as a negative number.
Tpord | s | | Time constant of the filter on the active power reference.
Kpg | p.u. | | Proportional gain of the active power control.
Kig | p.u./s | | Integral gain of the active power control.
I_max | p.u. | dI | Highest current of the converter.
vl_pnts_1 | p.u. | | Voltage below which all of the device has tripped.
vl_pnts_2 | p.u. | | Voltage below which the device starts to trip.
vh_pnts_1 | p.u. | | Voltage above which all of the device has tripped.
vh_pnts_2 | p.u. | | Voltage above which the device starts to trip.
c33 | s | | Time below the lower undervoltage point after which the trip is final.
c34 | s | | Time below the upper undervoltage point after which the trip is final.
c35 | s | | Time above the upper overvoltage point after which the trip is final.
c36 | s | | Time above the lower overvoltage point after which the trip is final.
Vrfrac | - | | Share of the device that comes back once the voltage has recovered, from 0 to 1.
fl | Hz | | Frequency below which the device trips.
fh | Hz | | Frequency above which the device trips.
tfl | s | | Time the frequency can stay below fl before the device trips.
tfh | s | | Time the frequency can stay above fh before the device trips.
Tg | s | | Time constant of the converter current control.
rrpwr | p.u./s | dI | Highest rate at which the active current recovers after a fault.
Tv | s | | Time constant with which the device trips and comes back.
Vpr | p.u. | | Voltage below which the frequency protection is held off.
Iq_lim_2 | p.u. | dI | Highest extra reactive current.
Iq_lim_1 | p.u. | dI | Lowest extra reactive current.
"""


@dataclass(frozen=True)
class Entry:
    """One line of a table."""

    section: str
    name: str
    #: The unit; ``""`` is a number without one, ``None`` is a unit that is not known.
    unit: str | None
    #: Whether the line is about a number. One that is not only says what a name stands for.
    number: bool
    base: str | None
    help: str


def _entries() -> Iterable[tuple[str, Entry]]:
    """Every line with the name it is for: a kind, ``group:`` and a group, or ``*``."""
    owners: list[str] = []
    for line in "\n".join((COMMON, MACHINES, EXCITERS, STABILISERS, GOVERNORS, RENEWABLES)).splitlines():
        if not line:
            continue
        if line.startswith("["):
            owners = line.strip("[]").split()
            continue
        name, unit, base, text = (part.strip() for part in line.split("|"))
        if base and base not in BASES:
            raise SystemExit(f"{owners} {name} has the base {base!r}, which is nothing")
        for owner in owners:
            yield owner, Entry(
                section=owner, name=name, number=unit != "~",
                unit=None if unit in ("?", "~") else "" if unit == "-" else unit,
                base=BASES.get(base), help=text,
            )  # fmt: skip


@cache
def tables() -> dict[tuple[str, str], Entry]:
    """Every line by the name it is for and the parameter. No parameter has two for one name."""
    held: dict[tuple[str, str], Entry] = {}
    for owner, entry in _entries():
        if (owner, entry.name) in held:
            raise SystemExit(f"[{owner}] {entry.name} is in the tables twice")
        held[owner, entry.name] = entry
    return held


def entry_of(kind: str, group: str | None, name: str) -> Entry | None:
    """What the tables say of a parameter: of the kind, else of its group, else of every kind."""
    found = (tables().get((owner, name)) for owner in (kind, f"group:{group}", "*"))
    return next((entry for entry in found if entry is not None), None)


__all__ = ["BASES", "Entry", "entry_of", "tables"]
