// pi_scalar as dsp_core instantiates it (KW 18, EW 15): the amplitude loop
// (WRAP 0) and the phase loop (WRAP 1) on the same inputs
module test_pi_scalar #(
    parameter int KW = 18,
    parameter int EW = 15
) (
    input clk,
    input reset,
    input enable,
    input signed [KW-1:0] kp,
    input signed [KW-1:0] ki,
    input signed [KW-1:0] setpoint,
    input signed [KW-1:0] measured,
    input signed [KW-1:0] max_out,
    input signed [KW-1:0] ff,
    output signed [KW-1:0] drive_amp,
    output signed [KW-1:0] drive_phs,
    output signed [EW-1:0] err_amp,
    output signed [EW-1:0] err_phs
);
pi_scalar #(.KW(KW), .EW(EW), .WRAP(0)) pi_amp (
    .clk(clk), .reset(reset), .enable(enable), .Kp(kp), .Ki(ki),
    .setpoint(setpoint), .measured(measured), .max_out(max_out), .ff(ff), .err_out(err_amp), .drive(drive_amp));
pi_scalar #(.KW(KW), .EW(EW), .WRAP(1)) pi_phs (
    .clk(clk), .reset(reset), .enable(enable), .Kp(kp), .Ki(ki),
    .setpoint(setpoint), .measured(measured), .max_out(max_out), .ff(ff), .err_out(err_phs), .drive(drive_phs));
endmodule
