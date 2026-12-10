// axil_lb_bridge on llrf_core's register file, with the core-only register
// map (uspas_llrf_core/designs/core_only.py): the AXI4-Lite slave ports at the
// top, the core's signal inputs at rest, the EVR timestamp from the test
module test_axil_lb_bridge
    import llrf_core_pkg::*;
    import llrf_shell_regmap_pkg::*;
#(
    parameter int CBUF_AW = 6,
    parameter int SIG_BUF_AW = 6,
    parameter int AXI_AW = 32  // the upper bits are not decoded
) (
    input lb_clk,
    input dsp_clk,
    input s_axi_aresetn,
    input [AXI_AW-1:0] s_axi_awaddr,
    input s_axi_awvalid,
    output s_axi_awready,
    input [31:0] s_axi_wdata,
    input [3:0] s_axi_wstrb,
    input s_axi_wvalid,
    output s_axi_wready,
    output [1:0] s_axi_bresp,
    output s_axi_bvalid,
    input s_axi_bready,
    input [AXI_AW-1:0] s_axi_araddr,
    input s_axi_arvalid,
    output s_axi_arready,
    output [31:0] s_axi_rdata,
    output [1:0] s_axi_rresp,
    output s_axi_rvalid,
    input s_axi_rready,
    input [63:0] evr_timestamp,
    // the segment, for the test's checks
    output lb_write,
    output lb_read,
    output lb_prefill,
    output [LB_ADW-1:0] lb_addr
);

lb_req_t lb_req;
wire [LB_DW-1:0] lb_rdata;
assign lb_write = lb_req.write;
assign lb_read = lb_req.read;
assign lb_prefill = lb_req.prefill;
assign lb_addr = lb_req.addr;

axil_lb_bridge #(.AXI_AW(AXI_AW), .PREFILL_ADDR(MAP_DSP_STATUS_ADDR)) bridge (
    .s_axi_aclk(lb_clk), .s_axi_aresetn(s_axi_aresetn),
    .s_axi_awaddr(s_axi_awaddr), .s_axi_awvalid(s_axi_awvalid), .s_axi_awready(s_axi_awready),
    .s_axi_wdata(s_axi_wdata), .s_axi_wstrb(s_axi_wstrb), .s_axi_wvalid(s_axi_wvalid), .s_axi_wready(s_axi_wready),
    .s_axi_bresp(s_axi_bresp), .s_axi_bvalid(s_axi_bvalid), .s_axi_bready(s_axi_bready),
    .s_axi_araddr(s_axi_araddr), .s_axi_arvalid(s_axi_arvalid), .s_axi_arready(s_axi_arready),
    .s_axi_rdata(s_axi_rdata), .s_axi_rresp(s_axi_rresp), .s_axi_rvalid(s_axi_rvalid), .s_axi_rready(s_axi_rready),
    .lb_req(lb_req), .lb_rdata(lb_rdata));

adc_t adc [N_ADC];
bb_t sig [N_ADC];
bb_t drive_i [N_DRIVE], drive_q [N_DRIVE], phs_offset [N_DRIVE];
logic [PULSE_AW-1:0] pulse_cycle [N_DRIVE];
always_comb begin
    adc = '{default: '0};
    sig = '{default: '0};
    phs_offset = '{default: '0};
end

llrf_core #(.CBUF_AW(CBUF_AW), .SIG_BUF_AW(SIG_BUF_AW)) core (
    .lb_clk(lb_clk), .lb_req(lb_req), .lb_rdata(lb_rdata),
    .dac_clk(dsp_clk), .evr_clk(dsp_clk), .cfg_dsp(), .cfg_dac(), .cfg_evr(),
    .status_lb_platform('0),
    .dsp_clk(dsp_clk), .adc(adc), .sig_i(sig), .sig_q(sig), .mon_i(sig), .mon_q(sig),
    .drive_i(drive_i), .drive_q(drive_q),
    .ext_trigger(1'b0), .evr_trig(1'b0), .evr_trig_delay(32'd0), .evr_timestamp(evr_timestamp), .wave_trig(),
    .permit_in('0), .permit_out(), .drive_arm('0),
    .phs_offset(phs_offset), .pulse_dval(), .pulse_cycle(pulse_cycle));

endmodule
