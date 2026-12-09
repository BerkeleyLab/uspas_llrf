`default_nettype none

// AXI4-Lite slave to a localbus segment (plan §2.10, step 19c), for a guest
// without a localbus master: the register file of llrf_core stays
// localbus-native. One transaction at a time; the bus clock is the
// segment's lb_clk.
//
// - Address: the byte address's word bits, s_axi_*addr[LB_ADW+1:2]; the
//   bits above are not decoded (the interconnect decodes the base).
// - Write: one lb_write cycle, then WRITE_GAP lb_clk cycles before the next
//   transaction, as lb_xdomain crosses each write into the dsp, dac and evr
//   domains with a toggle flag (badger spaces writes 8 cycles apart). A
//   write with partial byte strobes is not made (the localbus has no byte
//   lanes) and answers SLVERR.
// - Read: lb_read held READ_DELAY lb_clk cycles (lb_rd_mux registers the
//   address, then the data), then lb_rdata is sampled, with lb_req.rvalid.
//   A read of PREFILL_ADDR, slot 0 of the dsp status bank, first prefills
//   it (jit_rad_gateway snapshots the bank's 16 words) and waits
//   PREFILL_WAIT lb_clk cycles; reads of the other slots return that
//   snapshot. So software reads slot 0 first to take a consistent
//   multi-word snapshot (the 64-bit evr_live_ts_lo/hi).
// Responses are OKAY otherwise; an address in no window reads 32'hfaceface.
module axil_lb_bridge
    import localbus_pkg::*;
#(
    parameter int AXI_AW = LB_ADW + 2,     // byte address width, at least LB_ADW + 2
    parameter int READ_DELAY = 3,          // lb_clk cycles with lb_read held before lb_rdata is sampled
    parameter int WRITE_GAP = 8,           // lb_clk cycles from one write to the next transaction
    parameter logic [LB_ADW-1:0] PREFILL_ADDR = 18'h00020,  // llrf_shell_regmap_pkg::MAP_DSP_STATUS_ADDR
    // jit_rad_gateway's fill: the prefill flag into dsp_clk (3 cycles), 17
    // dsp_clk cycles of copy and its end back into lb_clk (2 cycles); 32 is
    // enough when dsp_clk is not slower than lb_clk
    parameter int PREFILL_WAIT = 32
) (
    input wire                  s_axi_aclk,     // the segment's lb_clk
    input wire                  s_axi_aresetn,
    input wire [AXI_AW-1:0]     s_axi_awaddr,
    input wire                  s_axi_awvalid,
    output logic                s_axi_awready,
    input wire [LB_DW-1:0]      s_axi_wdata,
    input wire [LB_DW/8-1:0]    s_axi_wstrb,
    input wire                  s_axi_wvalid,
    output logic                s_axi_wready,
    output logic [1:0]          s_axi_bresp = 2'b00,
    output logic                s_axi_bvalid = 1'b0,
    input wire                  s_axi_bready,
    input wire [AXI_AW-1:0]     s_axi_araddr,
    input wire                  s_axi_arvalid,
    output logic                s_axi_arready,
    output logic [LB_DW-1:0]    s_axi_rdata = '0,
    output logic [1:0]          s_axi_rresp = 2'b00,
    output logic                s_axi_rvalid = 1'b0,
    input wire                  s_axi_rready,

    output lb_req_t             lb_req = '0,
    input wire [LB_DW-1:0]      lb_rdata
);

localparam logic [1:0] OKAY = 2'b00, SLVERR = 2'b10;
localparam int CW = $clog2(PREFILL_WAIT + READ_DELAY + WRITE_GAP + 1);

if (AXI_AW < LB_ADW + 2) begin : bad_aw
    initial $error("axil_lb_bridge: AXI_AW must be at least LB_ADW + 2");
end

typedef enum logic [2:0] {IDLE, WRITE, WRITE_GAP_S, PREFILL, READ, READ_SAMPLE} state_t;
state_t state = IDLE;
logic [CW-1:0] count = '0;

// the address and write channels, each held until its transaction is made
logic aw_full = 1'b0, w_full = 1'b0, ar_full = 1'b0;
logic [LB_ADW-1:0] waddr = '0, raddr = '0;
logic [LB_DW-1:0] wdata = '0;
logic wstrb_full = 1'b0;
logic last_write = 1'b0;  // the previous transaction was a write: a read goes first

assign s_axi_awready = !aw_full;
assign s_axi_wready = !w_full;
assign s_axi_arready = !ar_full;

wire write_go = aw_full && w_full && !s_axi_bvalid;
wire read_go = ar_full && !s_axi_rvalid;
wire pick_read = read_go && (!write_go || last_write);

always_ff @(posedge s_axi_aclk) begin
    lb_req.write <= 1'b0;
    lb_req.prefill <= 1'b0;
    lb_req.rvalid <= 1'b0;
    if (s_axi_awvalid && s_axi_awready) begin
        aw_full <= 1'b1;
        waddr <= s_axi_awaddr[LB_ADW+1:2];
    end
    if (s_axi_wvalid && s_axi_wready) begin
        w_full <= 1'b1;
        wdata <= s_axi_wdata;
        wstrb_full <= &s_axi_wstrb;
    end
    if (s_axi_arvalid && s_axi_arready) begin
        ar_full <= 1'b1;
        raddr <= s_axi_araddr[LB_ADW+1:2];
    end
    if (s_axi_bvalid && s_axi_bready) s_axi_bvalid <= 1'b0;
    if (s_axi_rvalid && s_axi_rready) s_axi_rvalid <= 1'b0;
    count <= count + 1'b1;
    case (state)
        IDLE: begin
            count <= '0;
            if (pick_read) begin
                last_write <= 1'b0;
                lb_req.addr <= raddr;
                if (raddr == PREFILL_ADDR) begin
                    lb_req.prefill <= 1'b1;
                    state <= PREFILL;
                end else begin
                    lb_req.read <= 1'b1;
                    state <= READ;
                end
            end else if (write_go) begin
                last_write <= 1'b1;
                lb_req.addr <= waddr;
                lb_req.wdata <= wdata;
                lb_req.write <= wstrb_full;
                state <= WRITE;
            end
        end
        WRITE: begin
            aw_full <= 1'b0;
            w_full <= 1'b0;
            s_axi_bvalid <= 1'b1;
            s_axi_bresp <= wstrb_full ? OKAY : SLVERR;
            state <= WRITE_GAP_S;
        end
        WRITE_GAP_S: if (count >= CW'(WRITE_GAP - 1)) state <= IDLE;
        PREFILL: if (count >= CW'(PREFILL_WAIT - 1)) begin
            count <= '0;
            lb_req.read <= 1'b1;
            state <= READ;
        end
        READ: if (count >= CW'(READ_DELAY - 1)) begin
            lb_req.read <= 1'b0;
            lb_req.rvalid <= 1'b1;
            state <= READ_SAMPLE;
        end
        READ_SAMPLE: begin
            ar_full <= 1'b0;
            s_axi_rvalid <= 1'b1;
            s_axi_rdata <= lb_rdata;
            s_axi_rresp <= OKAY;
            state <= IDLE;
        end
        default: state <= IDLE;
    endcase
    if (!s_axi_aresetn) begin
        state <= IDLE;
        aw_full <= 1'b0;
        w_full <= 1'b0;
        ar_full <= 1'b0;
        s_axi_bvalid <= 1'b0;
        s_axi_rvalid <= 1'b0;
        lb_req.read <= 1'b0;
        lb_req.write <= 1'b0;
        lb_req.prefill <= 1'b0;
        lb_req.rvalid <= 1'b0;
    end
end

endmodule

`default_nettype wire
