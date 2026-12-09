`default_nettype none

// AXI-Stream front-end (plan §2.10, step 19c): SAMP_NUM samples per beat,
// as RFSoC's ADC delivers them after its DDC, into the core's one sample
// per clock. From pynq_llrf's averager.
//
// - Sample k of a beat is s_axis_tdata[SAMP_DW*k +: SAMP_DW], signed.
// - data = (sum of the beat's samples) * 2^(OUT_DW - SAMP_DW) / SAMP_NUM,
//   rounded down (arithmetic shift): a full-scale input is full scale at
//   OUT_DW bits. pynq_llrf's averager and its <<< (KW - SAMP_DW) into
//   dsp_core make the same value.
// - One clock of latency; data and valid change only on a beat with
//   s_axis_tvalid, so data holds through gaps. s_axis_tready is always 1.
// SAMP_NUM is a power of 2.
module axis_averager #(
    parameter int SAMP_DW = 16,
    parameter int SAMP_NUM = 16,
    parameter int OUT_DW = 18
) (
    input wire                          clk,
    input wire [SAMP_DW*SAMP_NUM-1:0]   s_axis_tdata,
    input wire                          s_axis_tvalid,
    output logic                        s_axis_tready,
    output logic signed [OUT_DW-1:0]    data = '0,
    output logic                        valid = 1'b0   // a beat arrived at this clock
);

localparam int L = $clog2(SAMP_NUM);
localparam int SW = SAMP_DW + L;              // the sum's width
localparam int SHIFT = L - (OUT_DW - SAMP_DW);  // > 0: right, < 0: left

if (SAMP_NUM != 2 ** L) begin : bad_num
    initial $error("axis_averager: SAMP_NUM must be a power of 2");
end
if (OUT_DW < SAMP_DW) begin : bad_dw
    initial $error("axis_averager: OUT_DW must be at least SAMP_DW");
end

assign s_axis_tready = 1'b1;

logic signed [SW-1:0] sum;
always_comb begin
    sum = '0;
    for (int k = 0; k < SAMP_NUM; k++)
        sum += SW'($signed(s_axis_tdata[SAMP_DW*k +: SAMP_DW]));
end

// SW - SHIFT == OUT_DW: the shift fits the sum exactly into data
logic signed [OUT_DW-1:0] scaled;
if (SHIFT >= 0) begin : right
    assign scaled = OUT_DW'(sum >>> SHIFT);
end else begin : left
    assign scaled = OUT_DW'(sum) <<< (-SHIFT);
end

always_ff @(posedge clk) begin
    valid <= s_axis_tvalid;
    if (s_axis_tvalid) data <= scaled;
end

endmodule

`default_nettype wire
