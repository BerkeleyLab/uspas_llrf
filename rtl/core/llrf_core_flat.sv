`default_nettype none

// llrf_core with flat ports, for a guest's IP boundary (plan §2.10, step
// 19d). `uspas-llrf-core gen` writes a Verilog-2001 top over it
// (llrf_core_ip.v), which exposes one register bus and one signal I/O and
// splits the streams into named AXI-Stream interfaces; a block design takes
// that top as a module reference, which can take neither a SystemVerilog top
// nor packed-struct ports.
//
// - Register bus: AXI4-Lite through axil_lb_bridge (BUS_AXIL = 1), or the
//   localbus segment itself (0). The bus clock is lb_clk.
// - Signals in, dsp_clk: N_IN receive channels (at most N_ADC; the others
//   read 0). AXIS = 0: baseband bb_i/bb_q, one sample per clock, to the loops,
//   the buffers and the interlocks alike. AXIS = 1: per channel an I and a Q
//   stream of SAMP_IN samples per beat, averaged by axis_averager. The raw
//   ADC samples (adc) feed the raw buffers of a map with RAW_ADC_BUF.
// - Drive out, dsp_clk: per loop drive_i/drive_q (AXIS = 0), or one stream
//   of SAMP_OUT samples per beat, I and Q interleaved (axis_interpolator).
// - The permits and ARC detector I/O as plain bits; the triggers; dac_clk
//   and evr_clk are dsp_clk (a guest has no TX chain or EVR receiver in the
//   core's map); no platform status words.
module llrf_core_flat
    import llrf_core_pkg::*;
#(
    parameter integer CBUF_AW = llrf_shell_regmap_pkg::MAP_CBUF_AW,
    parameter integer SIG_BUF_AW = llrf_shell_regmap_pkg::MAP_SIG_BUF_AW,
    parameter integer BUS_AXIL = 1,
    parameter integer LB_RD_PIPE = 0,   // read cycles the readback mux adds (fast lb_clk, D46); READ_DELAY 3 + LB_RD_PIPE, the bridge's or the localbus master's
    parameter integer AXI_AW = LB_ADW + 2,
    parameter integer N_IN = N_ADC,
    parameter integer AXIS = 0,
    parameter integer SAMP_IN = 2,      // samples per beat in (power of 2)
    parameter integer SAMP_OUT = 4      // samples per beat out, I/Q interleaved (twice a power of 2)
) (
    // register bus, lb_clk (AXI4-Lite: s_axi_aclk)
    input wire                      lb_clk,
    input wire                      s_axi_aresetn,
    input wire [AXI_AW-1:0]         s_axi_awaddr,
    input wire                      s_axi_awvalid,
    output wire                     s_axi_awready,
    input wire [LB_DW-1:0]          s_axi_wdata,
    input wire [LB_DW/8-1:0]        s_axi_wstrb,
    input wire                      s_axi_wvalid,
    output wire                     s_axi_wready,
    output wire [1:0]               s_axi_bresp,
    output wire                     s_axi_bvalid,
    input wire                      s_axi_bready,
    input wire [AXI_AW-1:0]         s_axi_araddr,
    input wire                      s_axi_arvalid,
    output wire                     s_axi_arready,
    output wire [LB_DW-1:0]         s_axi_rdata,
    output wire [1:0]               s_axi_rresp,
    output wire                     s_axi_rvalid,
    input wire                      s_axi_rready,
    input wire                      lb_write,
    input wire                      lb_read,
    input wire                      lb_rvalid,
    input wire                      lb_prefill,
    input wire [LB_ADW-1:0]         lb_addr,
    input wire [LB_DW-1:0]          lb_wdata,
    output wire [LB_DW-1:0]         lb_rdata,

    // signals, dsp_clk
    input wire                      dsp_clk,
    input wire [N_IN*DWBB-1:0]      bb_i,
    input wire [N_IN*DWBB-1:0]      bb_q,
    input wire [N_IN*DW-1:0]        adc,
    input wire [N_IN*SAMP_IN*DW-1:0] s_axis_i_tdata,
    input wire [N_IN-1:0]           s_axis_i_tvalid,
    output wire [N_IN-1:0]          s_axis_i_tready,
    input wire [N_IN*SAMP_IN*DW-1:0] s_axis_q_tdata,
    input wire [N_IN-1:0]           s_axis_q_tvalid,
    output wire [N_IN-1:0]          s_axis_q_tready,
    output wire [N_DRIVE*DWBB-1:0]  drive_i,
    output wire [N_DRIVE*DWBB-1:0]  drive_q,
    output wire [N_DRIVE*SAMP_OUT*DW-1:0] m_axis_tdata,
    output wire [N_DRIVE-1:0]       m_axis_tvalid,
    input wire [N_DRIVE-1:0]        m_axis_tready,

    // triggers, dsp_clk
    input wire                      ext_trigger,
    input wire                      evr_trig,
    input wire [63:0]               evr_timestamp,
    output wire                     wave_trig,

    // permits (asynchronous in) and ARC detector I/O
    input wire                      drive_permit,
    input wire                      slow_permit,
    input wire [2:0]                arc_permit,
    output wire                     fast_permit,
    output wire [N_DRIVE-1:0]       drive_enable,   // per loop: soft_driveN_enable & drive_arm & the permits
    output wire                     hpa_permit,
    output wire [2:0]               arc_test,
    output wire                     arc_reset,
    input wire [N_DRIVE-1:0]        drive_arm,      // ANDed with soft_driveN_enable; tie high if unused
    output wire [N_DRIVE-1:0]       pulse_dval
);

if (N_IN < 1 || N_IN > N_ADC) begin : bad_n_in
    initial $error("llrf_core_flat: N_IN must be 1 to N_ADC");
end

// register bus
lb_req_t lb_req;
wire [LB_DW-1:0] core_rdata;
assign lb_rdata = core_rdata;
if (BUS_AXIL != 0) begin : axil
    axil_lb_bridge #(.AXI_AW(AXI_AW), .READ_DELAY(3 + LB_RD_PIPE),
        .PREFILL_ADDR(llrf_shell_regmap_pkg::MAP_DSP_STATUS_ADDR)) bridge (
        .s_axi_aclk(lb_clk), .s_axi_aresetn(s_axi_aresetn),
        .s_axi_awaddr(s_axi_awaddr), .s_axi_awvalid(s_axi_awvalid), .s_axi_awready(s_axi_awready),
        .s_axi_wdata(s_axi_wdata), .s_axi_wstrb(s_axi_wstrb), .s_axi_wvalid(s_axi_wvalid),
        .s_axi_wready(s_axi_wready),
        .s_axi_bresp(s_axi_bresp), .s_axi_bvalid(s_axi_bvalid), .s_axi_bready(s_axi_bready),
        .s_axi_araddr(s_axi_araddr), .s_axi_arvalid(s_axi_arvalid), .s_axi_arready(s_axi_arready),
        .s_axi_rdata(s_axi_rdata), .s_axi_rresp(s_axi_rresp), .s_axi_rvalid(s_axi_rvalid),
        .s_axi_rready(s_axi_rready),
        .lb_req(lb_req), .lb_rdata(core_rdata));
end else begin : lb
    assign lb_req = '{write: lb_write, read: lb_read, rvalid: lb_rvalid, prefill: lb_prefill,
                      addr: lb_addr, wdata: lb_wdata};
    assign {s_axi_awready, s_axi_wready, s_axi_bvalid, s_axi_arready, s_axi_rvalid} = '0;
    assign {s_axi_bresp, s_axi_rresp, s_axi_rdata} = '0;
end

// receive channels: baseband, or the streams averaged to one sample per clock
bb_t sig_i [N_ADC], sig_q [N_ADC];
adc_t adc_in [N_ADC];
for (genvar k = 0; k < N_ADC; k++) begin : rx
    if (k >= N_IN) begin : unused
        assign sig_i[k] = '0;
        assign sig_q[k] = '0;
        assign adc_in[k] = '0;
    end else begin : used
        assign adc_in[k] = adc[DW*k +: DW];
        if (AXIS != 0) begin : axis
            axis_averager #(.SAMP_DW(DW), .SAMP_NUM(SAMP_IN), .OUT_DW(DWBB)) avg_i (
                .clk(dsp_clk), .s_axis_tdata(s_axis_i_tdata[SAMP_IN*DW*k +: SAMP_IN*DW]),
                .s_axis_tvalid(s_axis_i_tvalid[k]), .s_axis_tready(s_axis_i_tready[k]),
                .data(sig_i[k]), .valid());
            axis_averager #(.SAMP_DW(DW), .SAMP_NUM(SAMP_IN), .OUT_DW(DWBB)) avg_q (
                .clk(dsp_clk), .s_axis_tdata(s_axis_q_tdata[SAMP_IN*DW*k +: SAMP_IN*DW]),
                .s_axis_tvalid(s_axis_q_tvalid[k]), .s_axis_tready(s_axis_q_tready[k]),
                .data(sig_q[k]), .valid());
        end else begin : plain
            assign sig_i[k] = bb_i[DWBB*k +: DWBB];
            assign sig_q[k] = bb_q[DWBB*k +: DWBB];
            assign s_axis_i_tready[k] = 1'b0;
            assign s_axis_q_tready[k] = 1'b0;
        end
    end
end

// drive out: baseband, or interpolated to SAMP_OUT samples per beat
bb_t drv_i [N_DRIVE], drv_q [N_DRIVE];
for (genvar n = 0; n < N_DRIVE; n++) begin : tx
    assign drive_i[DWBB*n +: DWBB] = drv_i[n];
    assign drive_q[DWBB*n +: DWBB] = drv_q[n];
    if (AXIS != 0) begin : axis
        axis_interpolator #(.IN_DW(DWBB), .SAMP_DW(DW), .SAMP_NUM(SAMP_OUT)) interp (
            .clk(dsp_clk), .reset(1'b0), .i_in(drv_i[n]), .q_in(drv_q[n]),
            .m_axis_tdata(m_axis_tdata[SAMP_OUT*DW*n +: SAMP_OUT*DW]), .m_axis_tvalid(m_axis_tvalid[n]),
            .m_axis_tready(m_axis_tready[n]));
    end else begin : plain
        assign m_axis_tdata[SAMP_OUT*DW*n +: SAMP_OUT*DW] = '0;
        assign m_axis_tvalid[n] = 1'b0;
    end
end

// permits
permit_in_t permit_in;
permit_out_t permit_out;
assign permit_in = '{drive_permit: drive_permit, slow_permit: slow_permit, arc_permit: arc_permit};
assign {fast_permit, drive_enable, hpa_permit, arc_test, arc_reset} =
    {permit_out.fast_permit, permit_out.drive_enable, permit_out.hpa_permit, permit_out.arc_test, permit_out.arc_reset};

bb_t phs_offset [N_DRIVE];
logic [PULSE_AW-1:0] pulse_cycle [N_DRIVE];
always_comb phs_offset = '{default: '0};

llrf_core #(.CBUF_AW(CBUF_AW), .SIG_BUF_AW(SIG_BUF_AW), .LB_RD_PIPE(LB_RD_PIPE)) core (
    .lb_clk(lb_clk), .lb_req(lb_req), .lb_rdata(core_rdata),
    .dac_clk(dsp_clk), .evr_clk(dsp_clk), .cfg_dsp(), .cfg_dac(), .cfg_evr(),
    .status_lb_platform('0),
    .dsp_clk(dsp_clk), .adc(adc_in), .sig_i(sig_i), .sig_q(sig_q), .mon_i(sig_i), .mon_q(sig_q),
    .drive_i(drv_i), .drive_q(drv_q),
    .ext_trigger(ext_trigger), .evr_trig(evr_trig), .evr_trig_delay(32'd0), .evr_timestamp(evr_timestamp),
    .wave_trig(wave_trig),
    .permit_in(permit_in), .permit_out(permit_out), .drive_arm(drive_arm),
    .phs_offset(phs_offset), .pulse_dval(pulse_dval), .pulse_cycle(pulse_cycle));

endmodule

`default_nettype wire
