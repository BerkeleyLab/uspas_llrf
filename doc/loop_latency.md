# Loop latency and settling

The feedback loops' settling time is limited by the loop's total delay: the
core's own pipeline plus everything outside it (converters, their filters,
cables, amplifier, cavity). This note measures the core's part, shows how the
settling scales with the delay, and estimates what a guest's clock rate buys.
It is the basis for choosing `dsp_clk` for an intra-pulse loop, such as a
sub-harmonic buncher with RF pulses of about 30 µs (intra-pulse feedback:
work item #23).

## The core's delay: 45 clocks

From a change at a receive channel's baseband input to the first move of the
loop's drive, `llrf_core` takes **45 dsp clocks**:

| Part | Clocks |
|---|---|
| `rx_cordic` in `dsp_core.v`, rectangular to polar (`cordicg_b22`, 20 stages) | 21 |
| PI loops (`pi_scalar`, amplitude and phase) | 3 |
| `tx_cordic`, polar to rectangular | 21 |
| **Total** | **45** |

In time:

| `dsp_clk` | Core delay |
|---|---|
| 115 MHz (8.7 ns, the Marble USPAS configuration) | 391 ns |
| 125 MHz | 360 ns |
| 250 MHz | 180 ns |

## Settling against delay

`test_loop_settling` in the core's testbench (`uspas_llrf_core/tb/test_llrf_core.py`,
run by `uspas-llrf-core test`) closes loop 0 on the testbench's loopback (the
drive fed back to the receive channel, with `loop_delay` extra clocks) at
`test_close_loop`'s gains (`Kp_amp` 2000, `Kp_phs` 5000, `Ki_amp` 100,
`Ki_phs` 500) and at 4 times those. It records the feedback channel every
clock for a step (the integrators released with the loop closed) and for a
disturbance (10 % of the amplitude added in quadrature to the looped-back
drive), and logs the settling to 0.1 %:

| Extra delay | Gains | Step, 0.1 % | Disturbance, 0.1 % | Result |
|---|---|---|---|---|
| 0 | ×1 | 967 clk | 272 clk | settles (8.4 µs and 2.4 µs at 8.7 ns) |
| 0 | ×4 | — | — | oscillates, ±23 %, period about 146 clk |
| 45 clk | ×1 | 3219 clk | 2187 clk | settles, 3.3× slower |
| 45 clk | ×4 | — | — | oscillates |
| 90 clk | ×1 | — | — | oscillates, period about 500 clk |

The testbench's gains are already near the limit the core's own 45 clocks
set: four times the gains oscillates, and twice the delay at the same gains
settles three times slower. The loop is delay-limited, not gain-limited.

In clocks these results do not depend on the clock rate: the loop's
behaviour is a function of its delay and gains counted in clocks. At a given
gain margin the settling time is therefore proportional to the total delay
in time; at the testbench's margin, about **21 times the total delay** to
0.1 %.

Caveats:

- The testbench's plant is flat (a unity loopback, no cavity), and its gains
  were chosen for the testbench, not for any cavity. A loop tuned on a real
  cavity has another proportionality factor, but scales the same way with
  delay.
- `pi_scalar` integrates every clock, so the integral gain in 1/s follows
  the clock: the same `Ki` at twice the clock integrates twice as fast. Gains
  are retuned when the clock changes.
- With the loop closed, `pi_scalar`'s drive is the PI output
  (`Ki·∫err + Kp·err`) plus the feed-forward table's entry (D45, empty at
  boot); the setpoint drives the output only with the loop open. In the step
  the integrator builds the whole drive up from zero, which is the slow
  part. The disturbance response is the loop correcting a
  residual around a drive it already has. In pulse mode every pulse is a
  step: the PI is held in reset while the drive is gated off, so each pulse
  starts from a cleared integrator (D44), and the amplitude drive is clamped
  to ±`max_amp_setpoint` with anti-windup. The reset is released when the
  pulse's modulated setpoints arrive, 4 clocks after the drive gate.

## What the clock rate buys

With an external delay E (fixed in time), the total is 45 clocks + E. For a
guest on an RFSoC at 5 GS/s, the `pynq_llrf` MIMO overlay's measured
end-to-end latency is 190 ns at decimation 1; the decimation and
interpolation filters the core's baseband streams need add to it, and the
overlay's own fabric path (which the core replaces) is part of it. Taking
E ≈ 190 ns:

| `dsp_clk` | Core delay | Total delay | Settling to 0.1 % (≈ 21 × total) |
|---|---|---|---|
| 125 MHz | 360 ns | 550 ns | about 11.6 µs |
| 250 MHz | 180 ns | 370 ns | about 7.8 µs |
| 250 MHz, without the two CORDICs (a PI on I/Q, about 3 clocks) | about 12 ns | about 200 ns | about 4.3 µs |

For a 30 µs pulse, 250 MHz moves the end of the settling from about 40 % to
about 25 % of the pulse.

## Levers

1. **The clock rate.** It halves the core's share at 250 MHz. The core is
   being brought to 250 MHz for this: the setpoint and readback paths are
   pipelined (D42 in [the plan](llrf_shell_unification_plan.md)), and a guest
   can shorten the circle buffer (`gen --cbuf-aw`, D43).
2. **The CORDICs.** At 250 MHz they are about half of the remaining total
   delay (168 of 370 ns). Fewer CORDIC stages, or the PI on I and Q instead
   of amplitude and phase, would cut most of the core's delay at any clock.
   Either is a design change of the loops.
3. **Feed-forward.** Each loop has two tables, amplitude and phase, 4K
   entries, played during the pulse at the modulation tables' index and
   added to the PI's output (D45). A table that holds the drive the loop
   needs leaves the loop only the residual to correct: the disturbance
   figures, not the step figures, apply. In the testbench, with the tables
   holding the drive the loop reaches in CW, a pulse is settled to 0.1 % as
   soon as its field arrives (entry to drive in 24 clocks, plus the loop
   delay: 25 clocks at a loop delay of 0, 70 at 45), against 1041 clocks
   without them at a loop delay of 0 and longer than the 3600-clock pulse
   at 45 (`test_loop_feedforward`). The PI integrates the error from the
   moment it is released, so the setpoint profile (the modulation tables)
   should hold the setpoints at what is measured with no field until the
   table's field reaches the receive side; the test does that.
4. **Tuning on the real plant**, which sets the proportionality factor
   above.

## Reproducing

```
uspas-llrf-core test -o llrf_core_tb
```

runs `test_loop_settling` among the core's tests; each case logs its
measurement (`loop settling, loop_delay ..., gain x...`): the latency, the step
and disturbance settling in clocks (None if it does not settle) and the peak
error after the disturbance. The cases that settle are asserted against
bounds (the core's delay of 45 clocks, and the settling times above with
some margin), so a change to the loop's delay shows up there. `test_loop_feedforward` measures the feed-forward
pulses (`pulse feed-forward, loop_delay ...`).
