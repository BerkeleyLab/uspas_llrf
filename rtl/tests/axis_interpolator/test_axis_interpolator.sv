// axis_interpolator from llrf_core's 18-bit drive into 16-bit samples, 16
// per beat (pynq_llrf's DAC stream: 8 I/Q pairs) and 4 (2 pairs)
module test_axis_interpolator #(
    parameter int IN_DW = 18,
    parameter int SAMP_DW = 16
) (
    input clk,
    input reset,
    input signed [IN_DW-1:0] i_in,
    input signed [IN_DW-1:0] q_in,
    input tready,
    output [SAMP_DW*16-1:0] tdata16,
    output tvalid16,
    output [SAMP_DW*4-1:0] tdata4,
    output tvalid4
);
axis_interpolator #(.IN_DW(IN_DW), .SAMP_DW(SAMP_DW), .SAMP_NUM(16)) interp16 (
    .clk(clk), .reset(reset), .i_in(i_in), .q_in(q_in),
    .m_axis_tdata(tdata16), .m_axis_tvalid(tvalid16), .m_axis_tready(tready));
axis_interpolator #(.IN_DW(IN_DW), .SAMP_DW(SAMP_DW), .SAMP_NUM(4)) interp4 (
    .clk(clk), .reset(reset), .i_in(i_in), .q_in(q_in),
    .m_axis_tdata(tdata4), .m_axis_tvalid(tvalid4), .m_axis_tready(tready));
endmodule
