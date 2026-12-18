`default_nettype none

// Localbus readback mux over N windows. Window i covers
// [BASE[i], BASE[i] + 2^WAW[i]); an address in no window reads 32'hfaceface.
// The read address is registered with lb_read, with the window it selects,
// and the data one read cycle later, as the sources (dpram, status banks)
// need one lb_clk to produce it: together with the system.sv read path this
// keeps READ_DELAY = 3. PIPE adds that many read cycles (READ_DELAY =
// 3 + PIPE), for a fast lb_clk (D46): the first registers the sources' data
// before the select, so a block RAM's output drives one register, not the
// select; any further ones register the selected word on its way to
// lb_rdata (synthesis may retime them into the select).
// The windows do not overlap (regmap.py), so the registered select is
// one-hot and the data path is one AND-OR.
module lb_rd_mux #(
    parameter int N = 1,
    parameter int LB_ADW = 18,
    parameter logic [N*LB_ADW-1:0] BASE = '0,
    parameter logic [N*5-1:0] WAW = '0,
    parameter int PIPE = 0
) (
    input wire                lb_clk,
    input wire                lb_read,
    input wire   [LB_ADW-1:0] lb_addr,
    input wire   [31:0]       rdata [N],
    output logic [LB_ADW-1:0] lb_addr_d1 = '0,  // for sources selected after the dpram
    output logic [31:0]       lb_rdata = '0
);

if (PIPE < 0) begin : bad_pipe
    initial $error("lb_rd_mux: PIPE must be 0 or more");
end

function automatic logic hit(logic [LB_ADW-1:0] a, int i);
    logic [LB_ADW-1:0] base = BASE[i*LB_ADW +: LB_ADW];
    logic [4:0] waw = WAW[i*5 +: 5];
    return (a >> waw) == (base >> waw);
endfunction

// the address and its window, the first read cycle
logic [N-1:0] sel_d1 = '0;
always_ff @(posedge lb_clk) if (lb_read) begin
    lb_addr_d1 <= lb_addr;
    for (int i = 0; i < N; i++) sel_d1[i] <= hit(lb_addr, i);
end

// the sources' data, registered for PIPE >= 1
logic [N-1:0] sel;
logic [31:0] data [N];
if (PIPE >= 1) begin : pipe
    logic [N-1:0] sel_d2 = '0;
    logic [31:0] data_d2 [N] = '{default: '0};
    always_ff @(posedge lb_clk) if (lb_read) begin
        sel_d2 <= sel_d1;
        data_d2 <= rdata;
    end
    assign sel = sel_d2;
    assign data = data_d2;
end else begin : direct
    assign sel = sel_d1;
    assign data = rdata;
end

logic [31:0] rdata_sel;
always_comb begin
    rdata_sel = (|sel) ? 32'h0 : 32'hfaceface;
    for (int i = 0; i < N; i++) rdata_sel |= {32{sel[i]}} & data[i];
end

// the selected word, through PIPE - 1 more registers for PIPE >= 2
if (PIPE >= 2) begin : post
    logic [31:0] q [PIPE-1] = '{default: '0};
    always_ff @(posedge lb_clk) if (lb_read) begin
        q[0] <= rdata_sel;
        for (int k = 1; k < PIPE - 1; k++) q[k] <= q[k-1];
        lb_rdata <= q[PIPE-2];
    end
end else begin : post
    always_ff @(posedge lb_clk) if (lb_read) lb_rdata <= rdata_sel;
end

endmodule

`default_nettype wire
