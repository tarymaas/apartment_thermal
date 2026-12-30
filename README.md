# Apartment Thermal Control

A Home Assistant integration for multi-room apartment heating control using a
room-and-radiator thermal model, a discrete-time state observer, and state
feedback with furnace and TRV coordination.

**Implementation status:** The numerical model, validation, furnace policy,
rounding utility, Home Assistant setup, config/options flows, entities and
hardware coordination loop are implemented. Configuration uses a two-step
Home Assistant form with native entity, number, boolean and object selectors.
The SciPy numerical dependency must be available in Home Assistant, and live
commissioning is still required before connecting the controller to heating
equipment.

## Configuration

Setup and the later **Configure** dialog use the same two steps.

1. **Rooms and devices.** Pick the rooms as Home Assistant areas, then the
   room thermometers (temperature sensors), the radiator valves (number
   entities in percent), the outside thermometer and the furnace switch with
   entity pickers. The area name becomes the room name used in entity names.
   The three per-room lists must be the same length and in the same order:
   the first area, thermometer and valve describe the same room.
2. **Thermal model, controller and furnace.** Enter the per-room resistances
   and capacitances (one list entry per room, in the order of step 1), the
   shared radiator and wall parameters, the controller damping ratio and
   natural frequency, the sample time in seconds, the valve rounding step and
   demand threshold in percent, and the furnace minimum on, maximum on and
   minimum off times in minutes. Room connections are a list of entries, each
   naming two rooms and whether they share a wall or a door; unlisted pairs
   are not connected and the field is hidden when there is only one room.
   Preset targets are entered as text: room targets separated by commas, the
   five presets (home, eco, away, sleep, comfort) separated by semicolons.

Every field label states its unit in parentheses. Invalid combinations, such
as mismatched list lengths or a room connected to itself, are reported on the
form and the entered values are kept for correction.

## Scope and assumptions

Each of the $n$ rooms has a room-air temperature $T_i$, an unmeasured radiator
temperature $T_{r,i}$, and a separate, independently adjustable valve. The
outdoor temperature $T_{\mathrm{out}}$ is a measured disturbance. Air nodes
exchange heat through walls or doors; wall capacitances are ignored.

Normalized heater input $u_i$ is a model of heat flow, not necessarily the
physical valve opening. Mapping a 0-100% opening directly to 0-1 heat flow is
an approximation: real heat delivery depends on water temperature, pressure,
flow, valve characteristics and whether the furnace is operating. A radiator
can also continue releasing stored heat after the furnace stops.

## Continuous-time thermal model

The independent time variable below is in hours:

```math
\begin{aligned}
C_i\frac{\mathrm{d}T_i}{\mathrm{d}t}
&=\frac{T_{r,i}-T_i}{R_r}
+\frac{T_{\mathrm{out}}-T_i}{R_i}
+\sum_j g_{ij}(T_j-T_i) \\
C_r\frac{\mathrm{d}T_{r,i}}{\mathrm{d}t}
&=u_i-\frac{T_{r,i}-T_i}{R_r}
\end{aligned}
```

For normalized input, resistances have units $K$ per unit normalized heat flow,
and capacitances have units normalized-heat-flow hours/$K$. They are effective,
power-normalized parameters, not directly $K/W$ and $J/K$. If the same known
reference heater power $P$ watts applies to all rooms, convert normalized
resistance $R$ to $K/W$ by dividing by $P$, and convert normalized capacitance
$C$ to $J/K$ by multiplying by $3600P$. Physical systems with different heater
powers require a different input-gain matrix and must not use that common
conversion unchanged.

Each $R_i,C_i$ is room-specific; $R_r,C_r$ are shared radiator parameters. For
a configured wall connection

$$
g_{ij}=\frac{1}{R_w},
$$

a door connection is

$$
g_{ij}=\frac{1}{\alpha R_w},
\qquad 0<\alpha<1,
$$

and no connection has $g_{ij}=0$. Connections are undirected. The graph
Laplacian $L$ is

$$
L_{ii}=\sum_j g_{ij},
\qquad
L_{ij}=-g_{ij}\quad(i\ne j).
$$

Let

$$
C=\mathrm{diag}(C_i),\qquad
G=\mathrm{diag}(1/R_i),\qquad
G_r=\frac{I}{R_r},
$$

and define the complete state and output as

$$
x=
\begin{bmatrix}
T_1 & \cdots & T_n &
T_{r,1} & \cdots & T_{r,n}
\end{bmatrix}^{T},
\qquad
y=Hx.
$$

The continuous-time state-space equations are

$$
\dot{x}=Ax+Bu+ET_{\mathrm{out}},
\qquad y=Hx,
$$

with

$$
A=
\begin{bmatrix}
-C^{-1}(G+G_r+L) & C^{-1}G_r \\
\dfrac{G_r}{C_r} & -\dfrac{G_r}{C_r}
\end{bmatrix},
$$

$$
B=
\begin{bmatrix}
0 \\
\dfrac{I}{C_r}
\end{bmatrix},
\qquad
E=
\begin{bmatrix}
C^{-1}G\mathbf{1} \\
0
\end{bmatrix},
\qquad
H=
\begin{bmatrix}
I & 0
\end{bmatrix}.
$$

Because each room is measured and its radiator has a finite positive
conductance to the room, the ideal model is observable. With an independent
heat input for every radiator it is controllable in the unconstrained linear
sense. These properties do not imply that physical temperature targets are
achievable with bounded, heat-only actuators.

## Discrete model

For a control period $h$ in hours and inputs held constant for that period:

$$
x[k+1]=A_d x[k]+B_d u[k]+E_d T_{\mathrm{out}}[k].
$$

The discrete matrices are

$$
A_d=e^{Ah},
$$

$$
B_d=\int_0^h e^{At}B\,dt,
\qquad
E_d=\int_0^h e^{At}E\,dt.
$$

The numerical core computes these matrices together using a block matrix
exponential, avoiding an inverse of $A$. This is exact for zero-order-held
inputs. Actual switching between samples and uncertain valve-to-heat mapping
are model errors.

## State observer

Room temperatures are measured, whereas radiator temperatures are estimated.
For a known or inferred applied heater input $u_{\mathrm{applied}}$, use
prediction and measurement correction:

$$
\hat{x}^{-}[k+1]
=A_d\hat{x}[k]
+B_d u_{\mathrm{applied}}[k]
+E_dT_{\mathrm{out}}[k],
$$

$$
\hat{x}[k+1]
=\hat{x}^{-}[k+1]
+L_o\left(y[k+1]-H\hat{x}^{-}[k+1]\right).
$$

With an exact model and known inputs, the estimation error evolves according
to

$$
(I-L_oH)A_d.
$$

The gain in the numerical core is designed by multi-input pole placement on
the dual pair $\left(A_d^T,(HA_d)^T\right)$. Its desired continuous poles are
four times the chosen controller poles and then mapped to the discrete plane.
Faster observer poles are not automatically better: noise, unmodeled heat
sources and wrong actuator feedback can make estimates unreliable.

The observer must use the applied heat estimate, not the unconstrained
feedback request. When the furnace is off, active heat input should be modeled
as zero even if valves remain open. When a valve entity reports a requested
opening rather than a measured physical opening, it is only a proxy. Handling
unavailable inputs and asynchronous furnace/valve transitions is required
before the observer is safe to use in Home Assistant.

## Equilibrium and feedback

For a requested room-temperature vector $r$ and current outside temperature:

$$
u_{\star}=G(r-\mathbf{1}T_{\mathrm{out}})+Lr,
$$

$$
x_{\star}
=
\begin{bmatrix}
r \\
r+R_ru_{\star}
\end{bmatrix},
$$

$$
u_{\mathrm{raw}}
=u_{\star}-K(\hat{x}-x_{\star}).
$$

The equilibrium satisfies

$$
Ax_{\star}+Bu_{\star}+ET_{\mathrm{out}}=0.
$$

Negative components of $u_{\star}$ mean the target would require cooling;
components above $1$ require more heat than the model permits. Either makes
the equilibrium infeasible for a normalized heat-only actuator.

For damping ratio $\zeta\in(0,1)$ and natural frequency $\omega$ in rad/hour,
the core chooses $n$ copies of each continuous pole

$$
p=-\zeta\omega
\pm j\omega\sqrt{1-\zeta^2},
$$

maps them with $e^{ph}$, and computes the MIMO gain $K$ by pole placement for
$(A_d,B_d)$. This is not Ackermann's single-input formula. Repeated poles and
poor parameter scaling can make the numerical design sensitive; successful
placement is not evidence of robustness. The selected poles describe only the
unsaturated, exact model.

The initial design uses equilibrium feedforward and feedback without integral
action. Model errors can therefore cause steady-state offset. Changing targets
or outside temperature changes the equilibrium.

## Bounded and rounded commands

The actuator layer clips $u_{\mathrm{raw}}$ to $[0,1]$, converts it to a
percentage, and optionally rounds to the nearest configured integer step in
percentage points:

$$
u_{\mathrm{percent}}
=100\,\mathrm{clip}(u_{\mathrm{raw}},0,1).
$$

Since arbitrary steps may not divide $100$, both $0$ and $100$ are always
allowed; a tie selects the larger value. A step of zero disables rounding. The
existing independent utility implements this calculation.

Clipping and rounding are nonlinear. In particular, they can prevent a
requested equilibrium or desired pole response from being achieved. A
controller must also ensure the entity's permitted range and step support the
resulting commands; successful service calls do not prove physical movement.

## Furnace coordination and safety

The furnace request compares the sum of **rounded desired** valve positions,
in percentage points, strictly against the configured threshold:

$$
\sum_i u_{\mathrm{percent},i}>\mathrm{threshold}.
$$

The sum can exceed $100$ with multiple rooms. With reduced valve actuation
enabled, existing valve positions may remain unchanged while the furnace is
off; desired positions still determine the request.

The runtime prepares valve positions before furnace startup when feedback
shows that they differ. It observes furnace feedback; a service call alone does
not prove it started. It enforces minimum on-time, maximum continuous on-time,
and minimum off-time. Safety faults override minimum on-time and request
furnace off. If a hardware command or feedback fails, software cannot guarantee
actual shutdown; it surfaces the fault and requests shutdown.

The hardware-enable switch defaults to off. Disabling it stops issuing
commands immediately; it does **not** itself turn an already-running furnace
off. Use independent furnace safety limits and protections. The controller
requires live entity validation, fault testing and commissioning before use on
heating equipment.
