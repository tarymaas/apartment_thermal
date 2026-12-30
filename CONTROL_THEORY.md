# Apartment thermal control: model and proposed design

**Implementation status:** The numerical model, validation, furnace policy,
rounding utility, Home Assistant setup, config/options flows, entities and
hardware coordination loop are implemented. Configuration uses a two-step
Home Assistant form with native entity, number, boolean and object selectors;
see the README for the field layout. The SciPy numerical dependency must be
available in Home Assistant, and live commissioning is still required before
connecting the controller to heating equipment.

## Scope and assumptions

Each of the `n` rooms has a room-air temperature `T_i`, an unmeasured radiator
temperature `T_r,i`, and a separate, independently adjustable valve. The
outdoor temperature `T_out` is a measured disturbance. Air nodes exchange heat
through walls or doors; wall capacitances are ignored.

Normalized heater input `u_i` is a **model of heat flow**, not necessarily the
physical valve opening. Mapping a 0-100% opening directly to 0-1 heat flow is
an approximation: real heat delivery depends on water temperature, pressure,
flow, valve characteristics and whether the furnace is operating. A radiator
can also continue releasing stored heat after the furnace stops.

## Continuous-time thermal model

The independent time variable below is in hours:

```
C_i dT_i/dt = (T_r,i - T_i)/R_r
            + (T_out - T_i)/R_i
            + sum_j g_ij (T_j - T_i)

C_r dT_r,i/dt = u_i - (T_r,i - T_i)/R_r
```

For normalized input, resistances have units K per unit normalized heat flow,
and capacitances have units normalized-heat-flow hours/K. They are effective,
power-normalized parameters, not directly K/W and J/K. If the same known
reference heater power `P` watts applies to all rooms, convert normalized
resistance `R` to K/W by dividing by `P`; convert normalized capacitance `C`
to J/K by multiplying by `3600*P`. Physical systems with different heater
powers require a different input-gain matrix and must not use that common
conversion unchanged.

Each `R_i,C_i` is room-specific; `R_r,C_r` are shared radiator parameters. For
a configured wall connection `g_ij = 1/R_w`, a door connection
`g_ij = 1/(alpha*R_w)` with `0 < alpha < 1`, and no connection `g_ij = 0`.
Connections are undirected. Construct the Laplacian `L` as
`L_ii = sum_j g_ij` and `L_ij = -g_ij` for `i != j`.

With `C = diag(C_i)`, `G = diag(1/R_i)`, `G_r = I/R_r`, and
`x = [T_1,...,T_n,T_r,1,...,T_r,n]'`:

```
dx/dt = A x + B u + E T_out                 y = H x

A = [ -C^-1 (G + G_r + L)   C^-1 G_r ]
    [      G_r/C_r             -G_r/C_r ]

B = [    0    ]     E = [ C^-1 G 1 ]     H = [ I  0 ]
    [ I/C_r   ]         [    0     ]
```

Because each room is measured and its radiator has a finite positive
conductance to the room, the ideal model is observable. With an independent
heat input for every radiator it is controllable in the unconstrained linear
sense. These properties do not imply that physical temperature targets are
achievable with bounded, heat-only actuators.

## Discrete model

For a control period `h` in hours and inputs held constant for that period:

```
x[k+1] = A_d x[k] + B_d u[k] + E_d T_out[k]
A_d = exp(A h)
B_d = integral_0^h exp(A t) B dt
E_d = integral_0^h exp(A t) E dt
```

The numerical core computes these matrices together using a block matrix
exponential, avoiding an inverse of `A`. This is exact for zero-order-held
inputs. Actual switching between samples and uncertain valve-to-heat mapping
are model errors.

## State observer

Room temperatures are measured, whereas radiator temperatures are estimated.
For a known or inferred applied heater input `u_applied`, use prediction and
measurement correction:

```
x_hat_minus[k+1] = A_d x_hat[k] + B_d u_applied[k] + E_d T_out[k]
x_hat[k+1] = x_hat_minus[k+1] + L_o (y[k+1] - H x_hat_minus[k+1])
```

With an exact model and known inputs, the estimation error evolves according
to `(I - L_o H) A_d`. The gain in the numerical core is designed by
multi-input pole placement on the dual pair `(A_d', (H A_d)')`. Its desired
continuous poles are four times the chosen controller poles and then mapped
to the discrete plane. Faster observer poles are not automatically better:
noise, unmodeled heat sources and wrong actuator feedback can make estimates
unreliable.

The observer must use the **applied** heat estimate, not the unconstrained
feedback request. When the furnace is off, active heat input should be modeled
as zero even if valves remain open. When a valve entity reports a requested
opening rather than a measured physical opening, it is only a proxy. Handling
unavailable inputs and asynchronous furnace/valve transitions is required
before the observer is safe to use in Home Assistant.

## Equilibrium and feedback

For a requested room-temperature vector `r` and current outside temperature:

```
u_star = G (r - 1*T_out) + L r
x_star = [ r ; r + R_r u_star ]
u_raw  = u_star - K (x_hat - x_star)
```

The equilibrium satisfies `A*x_star + B*u_star + E*T_out = 0`. Negative
components of `u_star` mean the target would require cooling; components above
1 require more heat than the model permits. Either makes the equilibrium
infeasible for a normalized heat-only actuator.

For damping ratio `zeta` in `(0,1)` and natural frequency `omega` in rad/hour,
the core chooses `n` copies of each continuous pole
`-zeta*omega +/- j*omega*sqrt(1-zeta^2)`, maps them with `exp(p*h)`, and
computes the MIMO gain `K` by pole placement for `(A_d,B_d)`. This is not
Ackermann's single-input formula. Repeated poles and poor parameter scaling
can make the numerical design sensitive; successful placement is not evidence
of robustness. The selected poles describe only the unsaturated, exact model.

The initial design uses equilibrium feedforward and feedback without integral
action. Model errors can therefore cause steady-state offset. Changing targets
or outside temperature changes the equilibrium.

## Bounded and rounded commands

The intended actuator layer clips `u_raw` to `[0,1]`, converts it to a
percentage, and optionally rounds to the nearest configured integer step in
percentage points. Since arbitrary steps may not divide 100, both 0 and 100
are always allowed; a tie selects the larger value. A step of zero disables
rounding. The existing independent utility implements this calculation.

Clipping and rounding are nonlinear. In particular, they can prevent a
requested equilibrium or desired pole response from being achieved. A
controller must also ensure the entity's permitted range and step support the
resulting commands; successful service calls do not prove physical movement.

## Furnace coordination and safety

The furnace request compares the sum of **rounded desired** valve
positions, in percentage points, strictly against the configured threshold.
The sum can exceed 100 with multiple rooms. With reduced valve actuation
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
