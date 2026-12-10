`default_nettype none

// Base llrf_shell (plan §2.1, §2.10): the portable core (llrf_core: the
// register file, loops, diagnostics, triggers, permits) with the Zest
// platform's blocks: the signal chains (rx_chain, tx_chain), the EVR
// receiver (timing_core) and the external permit I/O.
// Registers, status words and readback windows: uspas_llrf_core/regmap.py.
module llrf_shell
    import llrf_core_pkg::*;
    import llrf_shell_pkg::*;
    import llrf_shell_regmap_pkg::*;
#(
    parameter integer F_DSP_HZ = 125_000_000,  // dsp_clk frequency, sets the arc_inlk 0.5 s pulse
    parameter integer CBUF_DW = 24,
    parameter integer CBUF_AW = 16,
    parameter integer SIG_BUF_AW = MAP_SIG_BUF_AW  // buffer depth; at most the map's windows (sim: less)
) (
    // Localbus interface
    input wire           lb_clk,
    input wire lb_req_t  lb_req,          // write, read, rvalid, prefill, addr, wdata
    output logic [LB_DW-1:0]   lb_rdata,

    // Digitizer interface
    input wire           dsp_clk,
    input wire adc_t [N_ADC-1:0] adc_in,     // ADC n in adc_in[n]
    input wire           dac_clk,
    output dac_t [1:0]         dac_out,       // DAC A in dac_out[0], B in dac_out[1]

    output logic         trig_out,
    // GT transceiver interface
    input wire           gt_rxclk,
    input wire [15:0]         gt_rxdata,
    input wire [1:0]          gt_rxcharisk,

    // External trigger interface: dsp_clk domain (the design synchronizes
    // its trigger pin, designs/<d>/marble/design_mid.vh)
    input wire           ext_trigger,

    // Design I/O (design_pkg): the external permits and ARC detectors where
    // the design has them (to_permits, from_permits)
    input wire design_pkg::design_in_t    design_in,
    output design_pkg::design_out_t       design_out
);

wire [DW*N_ADC-1:0] adc_data_in = adc_in;  // the same bits, ADC 0 in the LSBs
logic [DW-1:0] dac_data_a_out, dac_data_b_out;
assign dac_out = {dac_data_b_out, dac_data_a_out};

// the external permits and ARC detector I/O, through the design's I/O
permit_in_t permit_in;
permit_out_t permit_out;
assign permit_in = design_pkg::to_permits(design_in);
assign design_out = design_pkg::from_permits(permit_out);

// ---------------------
// Core
// ---------------------
cfg_dsp_t cfg_dsp;
cfg_dac_t cfg_dac;
cfg_evr_t cfg_evr;
status_lb_t status_lb_platform;
adc_t adc [N_ADC];
bb_t rx_i [N_ADC], rx_q [N_ADC], mon_i [N_ADC], mon_q [N_ADC];
bb_t drive_i [N_DRIVE], drive_q [N_DRIVE];
bb_t phs_offset [N_DRIVE];
wire evr_trig;
wire [63:0] evr_live_ts_dsp;
wire wave_trig;
assign trig_out = wave_trig;

genvar ch;
generate for (ch = 0; ch < N_DRIVE; ch = ch + 1) begin: gen_drive
    assign phs_offset[ch] = '0;
end endgenerate

llrf_core #(
    .F_DSP_HZ   (F_DSP_HZ),
    .CBUF_DW    (CBUF_DW),
    .CBUF_AW    (CBUF_AW),
    .SIG_BUF_AW (SIG_BUF_AW)
) core (
    .lb_clk             (lb_clk),
    .lb_req             (lb_req),
    .lb_rdata           (lb_rdata),
    .dac_clk            (dac_clk),
    .evr_clk            (gt_rxclk),
    .cfg_dsp            (cfg_dsp),
    .cfg_dac            (cfg_dac),
    .cfg_evr            (cfg_evr),
    .status_lb_platform (status_lb_platform),
    .dsp_clk            (dsp_clk),
    .adc                (adc),
    .sig_i              (rx_i),
    .sig_q              (rx_q),
    .mon_i              (mon_i),
    .mon_q              (mon_q),
    .drive_i            (drive_i),
    .drive_q            (drive_q),
    .ext_trigger        (ext_trigger),
    .evr_trig           (evr_trig),
    .evr_trig_delay     (32'd0),
    .evr_timestamp      (evr_live_ts_dsp),
    .wave_trig          (wave_trig),
    .permit_in          (permit_in),
    .permit_out         (permit_out),
    .drive_arm          ({cfg_dsp.soft_drive1_enable, cfg_dsp.soft_drive0_enable}),
    .phs_offset         (phs_offset),
    .pulse_dval         (),
    .pulse_cycle        ()
);

wire dsp_reset = cfg_dsp.dsp_reset;

// ---------------------
// RX
// ---------------------
rx_chain rx_chain (
    .dsp_clk         (dsp_clk),
    .dsp_reset       (dsp_reset),
    .adc_data_in     (adc_data_in),
    .dds_amplitude   (cfg_dsp.rx_dds_amplitude),
    .dds_phase_shift (cfg_dsp.rx_dds_phase_shift),
    .dds_phase_step  (cfg_dsp.rx_dds_phase_step),
    .dds_modulo      (cfg_dsp.rx_dds_modulo),
    .adc             (adc),
    .sig_i           (rx_i),
    .sig_q           (rx_q),
    .mon_i           (mon_i),
    .mon_q           (mon_q),
    .lo_cos          (),
    .lo_sin          ()
);

// ---------------------
// Timing module with EVR
// ---------------------
wire [31:0] evr_evcnt_lb;
wire [0:0]  evr_ts_valid_lb;
wire [0:0]  hb_valid_lb;
wire [0:0]  pps_valid_lb;
wire [0:0]  oc_valid_lb;
wire [27:0] oc_evr_frequency;
// XXX should be used for trigger
wire evr_oc_trig_dsp;
wire [63:0] evr_oc_ts_dsp;
timing_core timing_evr (
    .evr_clk             (gt_rxclk),
    .evr_rxd             (gt_rxdata),
    .evr_rxk             (gt_rxcharisk),
    .evcode_evr          (cfg_evr.evcode),
    .event_evr           (),
    .oc_delay_evr        (cfg_evr.evr_oc_delay),

    .sys_clk             (lb_clk),
    .event1_cnt_sys      (evr_evcnt_lb),
    .ts_valid_sys        (evr_ts_valid_lb),
    .live_ts_sys         (),
    .hb_valid_sys        (hb_valid_lb),
    .pps_valid_sys       (pps_valid_lb),
    .oc_valid_sys        (oc_valid_lb),
    .oc_evr_frequency    (oc_evr_frequency),

    .dsp_clk             (dsp_clk),
    .live_ts_dsp         (evr_live_ts_dsp),
    .pps_strobe_dsp      (),
    .hb_strobe_dsp       (),
    .event_dsp           (evr_trig),
    .oc_trig_dsp         (evr_oc_trig_dsp),
    .oc_ts_dsp           (evr_oc_ts_dsp)
);

// ---------------------
// TX
// ---------------------
tx_chain tx_chain (
    .dsp_clk              (dsp_clk),
    .dsp_reset            (dsp_reset),
    .drive_i              (drive_i),
    .drive_q              (drive_q),
    .dac_clk              (dac_clk),
    .dds_amplitude        (cfg_dac.tx_dds_amplitude),
    .dds_phase_shift      (cfg_dac.tx_dds_phase_shift),
    .dds_phase_step       (cfg_dac.tx_dds_phase_step),
    .dds_modulo           (cfg_dac.tx_dds_modulo),
    .duc_spectral_flip    (cfg_dac.duc_spectral_flip),
    .tx_afe_spectral_flip (cfg_dac.tx_afe_spectral_flip),
    .dac_drive_sel        (cfg_dac.dac_drive_sel),
    .dac_data_a_out       (dac_data_a_out),
    .dac_data_b_out       (dac_data_b_out)
);

// ---------------------
// Status words: the platform's (the core sets its own)
// ---------------------
always_comb begin
    status_lb_platform = '0;
    status_lb_platform.evr_evcnt = evr_evcnt_lb;
    status_lb_platform.evr_ts_valid = evr_ts_valid_lb;
    status_lb_platform.evr_hb_valid = hb_valid_lb;
    status_lb_platform.evr_pps_valid = pps_valid_lb;
    status_lb_platform.evr_oc_valid = oc_valid_lb;
    status_lb_platform.evr_oc_frequency = oc_evr_frequency;
end

endmodule

`default_nettype wire
