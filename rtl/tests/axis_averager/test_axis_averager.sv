// axis_averager with 16 samples per beat (pynq_llrf's ADC streams: a right
// shift of 2) and with 2 (a left shift of 1), into 18 bits as llrf_core's bb_t
module test_axis_averager #(
    parameter int SAMP_DW = 16,
    parameter int OUT_DW = 18
) (
    input clk,
    input [SAMP_DW*16-1:0] tdata16,
    input tvalid16,
    output tready16,
    output signed [OUT_DW-1:0] data16,
    output valid16,
    input [SAMP_DW*2-1:0] tdata2,
    input tvalid2,
    output tready2,
    output signed [OUT_DW-1:0] data2,
    output valid2
);
axis_averager #(.SAMP_DW(SAMP_DW), .SAMP_NUM(16), .OUT_DW(OUT_DW)) avg16 (
    .clk(clk), .s_axis_tdata(tdata16), .s_axis_tvalid(tvalid16), .s_axis_tready(tready16),
    .data(data16), .valid(valid16));
axis_averager #(.SAMP_DW(SAMP_DW), .SAMP_NUM(2), .OUT_DW(OUT_DW)) avg2 (
    .clk(clk), .s_axis_tdata(tdata2), .s_axis_tvalid(tvalid2), .s_axis_tready(tready2),
    .data(data2), .valid(valid2));
endmodule
