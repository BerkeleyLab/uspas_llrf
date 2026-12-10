`default_nettype none

// AXI-Stream back-end (plan §2.10, step 19c): the core's one I/Q pair per
// clock out as SAMP_NUM samples per beat, I and Q interleaved, as RFSoC's
// DAC takes them before its DUC. From pynq_llrf's interpolator and the
// I/Q interleaving of its llrf_dsp.
//
// - N = SAMP_NUM/2 pairs per beat, a power of 2: I of pair k at slot 2k, Q
//   at slot 2k+1 (m_axis_tdata[SAMP_DW*slot +: SAMP_DW]).
// - The beat registered at a clock ramps linearly from the previous input
//   to the input at that clock: pair k is prev + (cur - prev) * k / N,
//   times 2^-(IN_DW - SAMP_DW), rounded down (a full-scale input is full
//   scale at SAMP_DW bits, as pynq_llrf's >>> (KW - SAMP_DW) out of
//   dsp_core). A ramp between two values stays between them, so it does
//   not overflow. A step at the input starts the beat registered at the
//   same clock (pairs 1..N-1) and is reached at pair 0 of the next beat.
// - m_axis_tvalid is 1 from the clock after reset is released; nothing in
//   the stream may stall (a DAC), so m_axis_tready is not used.
module axis_interpolator #(
    parameter int IN_DW = 18,
    parameter int SAMP_DW = 16,
    parameter int SAMP_NUM = 16
) (
    input wire                              clk,
    input wire                              reset,   // synchronous: output 0, tvalid low
    input wire signed [IN_DW-1:0]           i_in,
    input wire signed [IN_DW-1:0]           q_in,
    output logic [SAMP_DW*SAMP_NUM-1:0]     m_axis_tdata = '0,
    output logic                            m_axis_tvalid = 1'b0,
    input wire                              m_axis_tready   // not used
);

localparam int N = SAMP_NUM / 2;
localparam int L = $clog2(N);
localparam int G = IN_DW - SAMP_DW;
localparam int PW = IN_DW + L + 2;  // prev*N + (cur - prev)*k, k < N

if (N != 2 ** L || SAMP_NUM != 2 * N) begin : bad_num
    initial $error("axis_interpolator: SAMP_NUM/2 must be a power of 2");
end
if (G < 0) begin : bad_dw
    initial $error("axis_interpolator: IN_DW must be at least SAMP_DW");
end

logic signed [IN_DW-1:0] prev_i = '0, prev_q = '0;

function automatic logic [SAMP_DW-1:0] ramp(logic signed [IN_DW-1:0] p, logic signed [IN_DW-1:0] c, int k);
    logic signed [PW-1:0] acc = (PW'(p) <<< L) + (PW'(c) - PW'(p)) * PW'(k);
    return SAMP_DW'(acc >>> (L + G));
endfunction

always_ff @(posedge clk) begin
    prev_i <= i_in;
    prev_q <= q_in;
    for (int k = 0; k < N; k++) begin
        m_axis_tdata[SAMP_DW*(2*k) +: SAMP_DW] <= ramp(prev_i, i_in, k);
        m_axis_tdata[SAMP_DW*(2*k+1) +: SAMP_DW] <= ramp(prev_q, q_in, k);
    end
    m_axis_tvalid <= 1'b1;
    if (reset) begin
        prev_i <= '0;
        prev_q <= '0;
        m_axis_tdata <= '0;
        m_axis_tvalid <= 1'b0;
    end
end

endmodule

`default_nettype wire
