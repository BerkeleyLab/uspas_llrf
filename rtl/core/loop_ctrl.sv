`default_nettype none

// One feedback loop with pulse and sinusoidal modulation (plan §1.2, steps 5
// and 13).
//
// A single pulse_gen counter gates the drive (pulse_mode) and indexes an
// amplitude and a phase modulation table (dpram, localbus port on lb_clk).
// While the pulse is on and idx < mod_len, the enabled table entries are added
// to the setpoints. A dds (32 + 12-bit phase step) adds a sinusoid when
// enabled, independent of the pulse: the CW excitation for measuring the
// loop's transfer function (Bode plot, stability margins). It runs free
// (reset only by dsp_reset), a continuous excitation, so the loop reaches its
// steady-state response; a restart on the trigger would jump its phase and
// disturb the loop. The phase reference comes from the recorded drive and
// field (plant = field / drive at the excitation frequency).
//   amp_sp = sat(amp_setpoint + amp_mod + sin)        then the open-loop max clamp
//   phs_sp = phs_setpoint + phs_mod + sin + phs_offset    (wraps)
// phs_offset is a design hook (0 in the base shell). The modulated setpoints
// follow pulse_idx/pulse_dval by 4 clocks: the table read, the table's
// output register, the sum and the output register (saturate and clamp),
// so the path from the table meets timing at 250 MHz; the sinusoid enters
// the sum the clock it leaves the dds, 2 clocks before the setpoint.
// dsp_core closes the loop on field_i/q. Its PI controllers are held in
// reset while the drive is gated off (drive_on low: between pulses, or
// without the permit), so each pulse starts from a cleared integrator
// instead of one wound up on the error while nothing was driven. The reset
// is released 4 clocks after drive_on rises, when the pulse's modulated
// setpoints reach dsp_core, so the PI never integrates the error against
// the setpoint from before the pulse; and the
// amplitude drive is clamped to +-max_amp_setpoint in closed loop as in
// open loop (pi_scalar, with anti-windup).
// Two feed-forward tables (amplitude, phase; FF_AW deep, D45), read at the
// same pulse_idx while the pulse is on and idx < 2^FF_AW, are added to the
// PI controllers' outputs in open and closed loop (a table of zeros, the
// boot state, adds nothing). Entry k reaches drive_i/q 24 dsp clocks after
// pulse_idx = k: the table read, its output register, pi_scalar's sum
// register and tx_cordic (21). err_amp/err_phs are exported
// for design hooks such as ALSU's phase_ramp. The registers come as one
// loop_cfg_t (cfg_dsp.loop[n]); cfg.adc_chan selects field_i/q outside.
module loop_ctrl
    import llrf_core_pkg::*;
#(
    parameter EW = 15         // dsp_core error width
) (
    input wire dsp_clk,
    input wire dsp_reset,
    input wire loop_cfg_t cfg,           // registers loopN_*

    input wire trig,                     // pulse start
    input wire pulse_mode,               // 1: drive only while the pulse is on
    input wire drive_permit,             // drive enable and permits, from the shell
    input wire signed [DWBB-1:0] phs_offset,  // design hook, added to the phase setpoint
    input wire [DWBB:0] rx_phase_offset,
    input wire [DWBB:0] tx_phase_offset,

    // field in, drive out
    input wire signed [DWBB-1:0] field_i,
    input wire signed [DWBB-1:0] field_q,
    output logic signed [DWBB-1:0] drive_i,
    output logic signed [DWBB-1:0] drive_q,
    output logic drive_on,

    // status and design hooks
    output logic signed [DWBB-1:0] amp_measured,
    output logic signed [DWBB-1:0] phs_measured,
    output logic signed [EW-1:0] err_amp,
    output logic signed [EW-1:0] err_phs,
    output logic pulse_dval,
    output logic pulse_last,
    output logic [PULSE_AW-1:0] pulse_idx,
    output logic [PULSE_AW-1:0] pulse_cycle,   // dsp clocks into the pulse (any res_shift)
    output logic signed [DWBB-1:0] amp_setpoint_mod,  // setpoints after modulation
    output logic signed [DWBB-1:0] phs_setpoint_mod,  // (and clamp), into dsp_core
    output logic [DWBB:0] sin_phase,                  // the sinusoid's dds phase (slow data, step 13b)

    // modulation table localbus port
    input wire lb_clk,
    input wire [MOD_AW-1:0] lb_addr,
    input wire [DWBB-1:0] lb_wdata,
    input wire lb_write_amp_mod,
    input wire lb_write_phs_mod,
    output logic [DWBB-1:0] lb_rdata_amp_mod,
    output logic [DWBB-1:0] lb_rdata_phs_mod,
    // feed-forward table localbus port (same address and data)
    input wire lb_write_amp_ff,
    input wire lb_write_phs_ff,
    output logic [DWBB-1:0] lb_rdata_amp_ff,
    output logic [DWBB-1:0] lb_rdata_phs_ff
);

// ---------------------------------------------------------------------------
// Pulse counter: drive gate and modulation table index
// ---------------------------------------------------------------------------
pulse_gen #(.AW(PULSE_AW), .RW(PULSE_RW)) pulse_gen (
    .clk        (dsp_clk),
    .trigger    (trig),
    .start      (cfg.pulse_start),
    .high_len   (cfg.pulse_high_len),
    .stb_in     (1'b1),
    .res        (cfg.pulse_res_shift),
    .pulse_last (pulse_last),
    .pulse_dval (pulse_dval),
    .pulse_idx  (pulse_idx),
    .pulse_cycle (pulse_cycle)
);

// ---------------------------------------------------------------------------
// Modulation tables
// ---------------------------------------------------------------------------
localparam [MOD_AW:0] MOD_SIZE = 1 << MOD_AW;
wire [MOD_AW:0] mod_len_sat = (cfg.mod_len > MOD_SIZE) ? MOD_SIZE : cfg.mod_len;
wire in_mod = pulse_dval && (pulse_idx < mod_len_sat);

wire signed [DWBB-1:0] amp_mod, phs_mod;
dpram #(.aw(MOD_AW), .dw(DWBB)) amp_mod_ram (
    .clka (lb_clk), .addra (lb_addr), .dina (lb_wdata), .wena (lb_write_amp_mod),
    .douta (lb_rdata_amp_mod),
    .clkb (dsp_clk), .addrb (pulse_idx[MOD_AW-1:0]), .doutb (amp_mod)
);
dpram #(.aw(MOD_AW), .dw(DWBB)) phs_mod_ram (
    .clka (lb_clk), .addra (lb_addr), .dina (lb_wdata), .wena (lb_write_phs_mod),
    .douta (lb_rdata_phs_mod),
    .clkb (dsp_clk), .addrb (pulse_idx[MOD_AW-1:0]), .doutb (phs_mod)
);

// ---------------------------------------------------------------------------
// Feed-forward tables
// ---------------------------------------------------------------------------
localparam [FF_AW:0] FF_SIZE = 1 << FF_AW;
wire in_ff = pulse_dval && (pulse_idx < FF_SIZE);

wire signed [DWBB-1:0] amp_ff, phs_ff;
dpram #(.aw(FF_AW), .dw(DWBB)) amp_ff_ram (
    .clka (lb_clk), .addra (lb_addr[FF_AW-1:0]), .dina (lb_wdata), .wena (lb_write_amp_ff),
    .douta (lb_rdata_amp_ff),
    .clkb (dsp_clk), .addrb (pulse_idx[FF_AW-1:0]), .doutb (amp_ff)
);
dpram #(.aw(FF_AW), .dw(DWBB)) phs_ff_ram (
    .clka (lb_clk), .addra (lb_addr[FF_AW-1:0]), .dina (lb_wdata), .wena (lb_write_phs_ff),
    .douta (lb_rdata_phs_ff),
    .clkb (dsp_clk), .addrb (pulse_idx[FF_AW-1:0]), .doutb (phs_ff)
);

// the read data registered (the BRAM's output register) and gated: zero
// outside the pulse and past the table
logic [1:0] ff_gate = '0;
logic signed [DWBB-1:0] amp_ff_r = 0, phs_ff_r = 0;
always_ff @(posedge dsp_clk) begin
    ff_gate <= {ff_gate[0], in_ff};
    amp_ff_r <= ff_gate[0] ? amp_ff : '0;
    phs_ff_r <= ff_gate[0] ? phs_ff : '0;
end

// ---------------------------------------------------------------------------
// Sinusoidal modulation
// ---------------------------------------------------------------------------
wire signed [DWBB-1:0] sin_mod;
dds #(.DWLO(DWBB), .DWH(32)) sin_dds (
    .clk          (dsp_clk),
    .reset        (dsp_reset),
    .amplitude    (cfg.sin_amplitude),
    .phase_shift  ({(DWBB+1){1'b0}}),
    .phase_step_h (cfg.sin_phase_step_h),
    .phase_step_l (cfg.sin_phase_step_l),
    .modulo       (cfg.sin_modulo),
    .cos_out      (sin_mod),
    .sin_out      (),
    .phase_out    (sin_phase)
);

// the table read data registered (the BRAM's output register), and the
// gates aligned with it (2 clocks after the index)
logic signed [DWBB-1:0] amp_mod_r = 0, phs_mod_r = 0;
logic [1:0] amp_mod_gate = '0, phs_mod_gate = '0;
always_ff @(posedge dsp_clk) begin
    amp_mod_r <= amp_mod;
    phs_mod_r <= phs_mod;
    amp_mod_gate <= {amp_mod_gate[0], in_mod && cfg.amp_mod_enable};
    phs_mod_gate <= {phs_mod_gate[0], in_mod && cfg.phs_mod_enable};
end

// ---------------------------------------------------------------------------
// Modulated setpoints
// ---------------------------------------------------------------------------
localparam signed [DWBB-1:0] SAT_MAX = {1'b0, {(DWBB-1){1'b1}}};
localparam signed [DWBB-1:0] SAT_MIN = {1'b1, {(DWBB-1){1'b0}}};
localparam signed [DWBB-1:0] ZERO = 0;  // keeps the conditionals below signed

// amplitude sum two bits wider (three terms), operands sign-extended,
// registered, then saturated and clamped
localparam signed [DWBB+1:0] SUM_MAX = {{2{1'b0}}, SAT_MAX};
localparam signed [DWBB+1:0] SUM_MIN = {{2{1'b1}}, SAT_MIN};
wire signed [DWBB+1:0] amp_sp_x = {{2{cfg.amp_setpoint[DWBB-1]}}, cfg.amp_setpoint};
wire signed [DWBB+1:0] amp_mod_x = amp_mod_gate[1] ? {{2{amp_mod_r[DWBB-1]}}, amp_mod_r} : {(DWBB+2){1'b0}};
wire signed [DWBB+1:0] amp_sin_x = cfg.amp_sin_enable ? {{2{sin_mod[DWBB-1]}}, sin_mod} : {(DWBB+2){1'b0}};
logic signed [DWBB+1:0] amp_sum = 0;
logic signed [DWBB-1:0] phs_sum = 0;
always_ff @(posedge dsp_clk) begin
    amp_sum <= amp_sp_x + amp_mod_x + amp_sin_x;
    phs_sum <= cfg.phs_setpoint + (phs_mod_gate[1] ? phs_mod_r : ZERO)
               + (cfg.phs_sin_enable ? sin_mod : ZERO) + phs_offset;
end
wire signed [DWBB-1:0] amp_sat = (amp_sum > SUM_MAX) ? SAT_MAX :
                                 (amp_sum < SUM_MIN) ? SAT_MIN : amp_sum[DWBB-1:0];
// open loop: clamp to max_amp_setpoint to avoid DAC saturation;
// closed loop: the setpoint is compared with the measurement, no clamp
wire signed [DWBB-1:0] amp_clamped = cfg.amp_enable ? amp_sat :
    (amp_sat > cfg.max_amp_setpoint ? cfg.max_amp_setpoint : amp_sat);

logic signed [DWBB-1:0] amp_sp = 0, phs_sp = 0;
always_ff @(posedge dsp_clk) begin
    amp_sp <= amp_clamped;
    phs_sp <= phs_sum;
end
assign amp_setpoint_mod = amp_sp;
assign phs_setpoint_mod = phs_sp;

// ---------------------------------------------------------------------------
// Feedback controller in baseband
// ---------------------------------------------------------------------------
wire signed [DWBB-1:0] drive_i_ctl, drive_q_ctl;
// drive_on as the modulated setpoints see it (4 clocks later): the PI runs
// while both are high
logic [3:0] drive_on_d = '0;
always_ff @(posedge dsp_clk) drive_on_d <= {drive_on_d[2:0], drive_on};
wire pi_hold = ~drive_on | ~drive_on_d[3];
dsp_core #(.KW(DWBB), .EW(EW)) feedback (
    .clk              (dsp_clk),
    .reset            (dsp_reset),
    .field_i          (field_i),
    .field_q          (field_q),
    .drive_i          (drive_i_ctl),
    .drive_q          (drive_q_ctl),
    .rx_phase_offset  (rx_phase_offset),
    .tx_phase_offset  (tx_phase_offset),
    .amp_measured     (amp_measured),
    .phs_measured     (phs_measured),
    .amp_setpoint     (amp_sp),
    .phs_setpoint     (phs_sp),
    .Kp_amp           (cfg.Kp_amp),
    .Kp_phs           (cfg.Kp_phs),
    .Ki_amp           (cfg.Ki_amp),
    .Ki_phs           (cfg.Ki_phs),
    .max_amp          (cfg.max_amp_setpoint),
    .amp_ff           (amp_ff_r),
    .phs_ff           (phs_ff_r),
    .amp_loop_enable  (cfg.amp_enable),
    .phs_loop_enable  (cfg.phs_enable),
    .amp_loop_reset   (cfg.amp_reset | pi_hold),
    .phs_loop_reset   (cfg.phs_reset | pi_hold),
    .err_out_amp      (err_amp),
    .err_out_phs      (err_phs)
);

// drive gate: modulation is independent of pulse_mode (P7)
assign drive_on = drive_permit && (pulse_mode ? pulse_dval : 1'b1);
assign drive_i = drive_on ? drive_i_ctl : ZERO;
assign drive_q = drive_on ? drive_q_ctl : ZERO;

endmodule

`default_nettype wire
