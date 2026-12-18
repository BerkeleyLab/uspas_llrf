`timescale 1ns / 1ns

// PI controller of one polar coordinate (dsp_core: amplitude, WRAP 0;
// phase, WRAP 1).
//   enable 1: drive = (Kp err + Ki sum(err)) >> EW + ff
//   enable 0: drive = setpoint + ff (open loop), the state cleared
// ff (feed-forward) reaches the drive one clock after it enters, through
// the proportional term's output register.
// reset (or enable 0) clears the state; loop_ctrl also holds it in reset
// while the drive is gated off, so each pulse starts from zero.
// The amplitude drive (WRAP 0), feed-forward included, is clamped to
// +-max_out (>= 0), in open and closed loop. While the clamp holds it, the integrator stops when its next
// step would push the drive further out (anti-windup, decided on the
// clock's clamp state, one clock late), and it saturates rather than wraps.
// The phase (WRAP 1) wraps: its integrator and sum are taken modulo 2 pi.
module pi_scalar #(
    parameter KW = 18,  // signal width
    parameter EW = 12,  // error width (saturated)
    parameter WRAP = 0  // enable phase wrapping
) (
    input clk,
    input reset,
    input enable,
    input signed [KW-1:0] Kp,
    input signed [KW-1:0] Ki,
    input signed [KW-1:0] setpoint,
    input signed [KW-1:0] measured,
    input signed [KW-1:0] max_out,  // WRAP 0: drive limit, >= 0
    input signed [KW-1:0] ff,       // feed-forward, added to the drive
    output signed [EW-1:0] err_out,
    output signed [KW-1:0] drive
);

localparam [KW:0] full = (1<<KW);
localparam [KW:0] half = full >> 1;  // 180 deg
localparam IW = KW + EW;  // integrator width

`define SAT(x,old,new) ((~|x[old:new] | &x[old:new]) ? x[new:0] : {x[old],{new{~x[old]}}})

reg signed [KW:0] err=0;
reg signed [EW-1:0] err_clip=0;
wire reset_all = reset | ~enable; // forget old states when relocking

wire signed [KW:0] err_raw = setpoint - measured;

always @(posedge clk) begin
    if (reset_all) begin
        err <= 0;
        err_clip <= 0;
    end else begin
        err <= WRAP ? (err_raw + half) % full - half : err_raw; // wrap phase error
        err_clip <= `SAT(err, KW, EW-1); // clip to EW bits
    end
end
assign err_out = err_clip;

// Proportional, and the feed-forward added to its output register (only
// its top KW bits reach the drive)
reg signed [IW-1:0] prop=0;
reg signed [KW:0] prop_ff=0;
wire signed [KW-1:0] prop_top = reset_all ? {KW{1'b0}} : prop[IW-1:EW];
always @(posedge clk) begin
    if (reset_all)
        prop <= 0;
    else
        prop <= err_clip * Kp;
    prop_ff <= prop_top + ff;
end

// Proportional + integral, and (WRAP 0) the clamp
reg signed [IW-1:0] intg=0;
reg signed [IW-1:0] intg_out=0;
wire signed [KW-1:0] intg_top = intg_out[IW-1:EW];
wire signed [KW+1:0] pi_sum = intg_top + prop_ff;  // two bits wider: no wrap before the clamp
wire signed [KW+1:0] base = enable ? pi_sum : setpoint + prop_ff;
wire signed [KW+1:0] max_x = max_out;
wire clamp_hi = WRAP ? 1'b0 : base > max_x;
wire clamp_lo = WRAP ? 1'b0 : base < -max_x;
assign drive = WRAP ? base[KW-1:0] :
               clamp_hi ? max_out : clamp_lo ? -max_out : base[KW-1:0];

// Integral
reg held_hi=0, held_lo=0;  // the clamp held the drive on the last clock
wire signed [IW:0] intg_next = intg + intg_out;
wire hold = (held_hi && !intg[IW-1] && |intg) || (held_lo && intg[IW-1]);
always @ (posedge clk) begin
    if (reset_all) begin
        intg <= 0;
        intg_out <= 0;
        held_hi <= 0;
        held_lo <= 0;
    end else begin
        intg <= err_clip * Ki;
        held_hi <= clamp_hi;
        held_lo <= clamp_lo;
        if (WRAP)
            intg_out <= intg_next[IW-1:0];
        else if (!hold)
            intg_out <= `SAT(intg_next, IW, IW-1);
    end
end

`undef SAT

endmodule
