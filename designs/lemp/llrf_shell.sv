`default_nettype none

// LEMP llrf_shell (plan step 9c, §2.10): the portable core (llrf_core) with
// rx_chain (the beam voltage and current channels as DC), tx_chain, and the
// LEMP features of the LEMP branch (2e25cd9), with one master trigger
// (LEMP review of plan 9c): wave_trig_sel EVR selects timing_core_local's
// EVR trigger (accelerate or standby, after its mode delay); wave_trig
// restarts the four PMOD triggers and re-arms the DAC permit latch. Also
// the per-loop phase shift and SSSB control. Registers, status words and readback
// windows: uspas_llrf_core/regmap.py with designs/lemp/design.py.
module llrf_shell
    import llrf_core_pkg::*;
    import llrf_shell_pkg::*;
    import llrf_shell_regmap_pkg::*;
#(
    parameter integer CBUF_DW = 24,
    parameter integer CBUF_AW = MAP_CBUF_AW,  // circle buffer depth; at most the map's window (sim: less)
    parameter integer SIG_BUF_AW = MAP_SIG_BUF_AW,  // buffer depth; at most the map's windows (sim: less)
    parameter integer DSP_EV1 = 151,    // EVR event codes to dsp_clk: ACCL
    parameter integer DSP_EV2 = 152,    //   STBY
    parameter integer DSP_EV3 = 1,      //   fiducial
    parameter integer DSP_EV4 = 10,     //   TS1&4
    parameter integer EVR_TRIG_WINDOW = 23800  // dsp clocks to collect ACCL/STBY after a fiducial (sim: less)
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

    // Design I/O (design_pkg): interlock_wrapper, PMOD triggers, SSSB, EVR
    // events, connected in designs/lemp/marble/design_mid.vh
    input wire design_pkg::design_in_t    design_in,
    output design_pkg::design_out_t       design_out
);

wire [DW*N_ADC-1:0] adc_data_in = adc_in;  // the same bits, ADC 0 in the LSBs
logic [DW-1:0] dac_data_a_out, dac_data_b_out;
assign dac_out = {dac_data_b_out, dac_data_a_out};

// no external permits or ARC detectors on LEMP (its interlocks are
// interlock_wrapper's, design_in.intlk_latch): the permits are held on and the
// ARC inputs off, as the base shell's design_pkg holds them
localparam permit_in_t PERMIT_IN = '{drive_permit: 1'b1, slow_permit: 1'b1, arc_permit: 3'b000};
localparam int NI = design_pkg::NI;
wire [NI-1:0]     intlk_latch_in = design_in.intlk_latch;
wire              sssb_alarm = design_in.sssb_alarm;
wire              sssb_rf_status = design_in.sssb_rf_status;
logic             dds_reset_out;
logic [DWLO-1:0]  dds_cos, dds_sin;
logic [3:0]       pmod_trigs;
logic             sssb_rf_switch_out, sssb_rst_out;
logic [3:0]       evr_events;
assign design_out = '{dds_reset: dds_reset_out, dds_cos: dds_cos, dds_sin: dds_sin,
                      pmod_trigs: pmod_trigs, sssb_rf_switch: sssb_rf_switch_out,
                      sssb_rst: sssb_rst_out, evr_events: evr_events};

// ---------------------
// Core
// ---------------------
cfg_dsp_t cfg_dsp;
cfg_dac_t cfg_dac;
status_lb_t status_lb_platform;
adc_t adc [N_ADC];
bb_t rx_i [N_ADC], rx_q [N_ADC], mon_i [N_ADC], mon_q [N_ADC];
bb_t drive_i [N_DRIVE], drive_q [N_DRIVE];
bb_t phs_offset [N_DRIVE];
wire [N_DRIVE-1:0] pulse_dval;
wire [PULSE_AW-1:0] pulse_cycle [N_DRIVE];
logic [N_DRIVE-1:0] dac_permit = '0;
logic evr_trig = 0;
logic [31:0] evr_trig_delay = 0;
wire [63:0] evr_live_ts_dsp;
wire wave_trig;
assign trig_out = wave_trig;

llrf_core #(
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
    .cfg_evr            (),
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
    .evr_trig_delay     (evr_trig_delay),
    .evr_timestamp      (evr_live_ts_dsp),
    .wave_trig          (wave_trig),
    .permit_in          (PERMIT_IN),
    .permit_out         (),
    .drive_arm          (dac_permit),
    .phs_offset         (phs_offset),
    .pulse_dval         (pulse_dval),
    .pulse_cycle        (pulse_cycle)
);

wire dsp_reset = cfg_dsp.dsp_reset;

// ---------------------
// RX
// ---------------------
// ADC 6 and 7 are the beam voltage and current: DC on the monitor path (L1)
rx_chain #(.DC_CH_MASK(8'b1100_0000)) rx_chain (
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
    .lo_cos          (dds_cos),
    .lo_sin          (dds_sin)
);
// reset with the RX DDS, so interlock_wrapper's DDC restarts with the LO (LEMP review)
assign dds_reset_out = dsp_reset;

// ---------------------
// Timing module with EVR (LEMP: timing_core_local, four event codes)
// ---------------------
// EVR trigger: after each fiducial event, accelerate or standby per
// event_sel, with its delay trig_acc_delay or trig_stb_delay; both
// registered, as the LEMP branch's fiducial and global_delay were
wire [3:0] evr_events_dsp;
wire evr_trig_i;
wire [31:0] evr_delay;
wire [27:0] acc_cycles, stb_cycles;  // lb_clk
always_ff @(posedge dsp_clk) begin
    evr_trig <= evr_trig_i;
    evr_trig_delay <= evr_delay;
end

wire [15:0] evr_evcnt_lb;
wire [0:0]  evr_ts_valid_lb;
wire [28*4-1:0] evr_frequency_events_flat;  // lb_clk; [27:0] is DSP_EV1
timing_core_local #(
    .DSP_EV1 (DSP_EV1), .DSP_EV2 (DSP_EV2), .DSP_EV3 (DSP_EV3), .DSP_EV4 (DSP_EV4),
    .EVR_TRIG_WINDOW (EVR_TRIG_WINDOW)
) timing_evr (
    .lb_clk                (lb_clk),
    .evr_clk               (gt_rxclk),
    .evr_rxd               (gt_rxdata),
    .evr_rxk               (gt_rxcharisk),
    .evr_evcnt             (evr_evcnt_lb),
    .evr_timestamp_valid   (evr_ts_valid_lb),
    .dsp_clk               (dsp_clk),
    .dsp_live_ts           (evr_live_ts_dsp),
    .dsp_pps_marker        (),
    .dsp_hb_marker         (),
    .evr_event1            (),
    .dsp_event1            (evr_events_dsp[0]),  // ACCL
    .dsp_event2            (evr_events_dsp[1]),  // STBY
    .dsp_event3            (evr_events_dsp[2]),  // fiducial
    .dsp_event4            (evr_events_dsp[3]),  // TS1&4
    .frequency_events_flat (evr_frequency_events_flat),
    .event_sel             (cfg_dsp.event_sel),
    .trig_acc_delay        (cfg_dsp.trig_acc_delay),
    .trig_stb_delay        (cfg_dsp.trig_stb_delay),
    .evr_trig              (evr_trig_i),
    .evr_delay             (evr_delay),
    .acc_cycles            (acc_cycles),
    .stb_cycles            (stb_cycles)
);
assign evr_events = evr_events_dsp;

// ---------------------
// DAC permit: any latched interlock clears both drives; with none latched,
// wave_trig re-arms them from soft_driveN_enable. The core also ANDs the
// live soft_driveN_enable, so clearing it turns the drive off at once.
// ---------------------
always_ff @(posedge dsp_clk) begin
    if (|intlk_latch_in) dac_permit <= '0;
    else if (wave_trig) dac_permit <= {cfg_dsp.soft_drive1_enable, cfg_dsp.soft_drive0_enable};
end

// ---------------------
// Per-loop phase shift, from pulse clock loopN_phs_shift_delay to the pulse
// end (L5: no underflow when the delay exceeds the pulse); pulse_cycle counts
// dsp clocks into the pulse whatever pulse_res_shift is (LEMP review)
// ---------------------
wire signed [DWBB-1:0] phs_shift [N_DRIVE];
wire [31:0] phs_shift_delay [N_DRIVE];
assign phs_shift[0] = cfg_dsp.loop0_phs_shift;
assign phs_shift[1] = cfg_dsp.loop1_phs_shift;
assign phs_shift_delay[0] = cfg_dsp.loop0_phs_shift_delay;
assign phs_shift_delay[1] = cfg_dsp.loop1_phs_shift_delay;
genvar ch;
generate for (ch = 0; ch < N_DRIVE; ch = ch + 1) begin: gen_drive
    assign phs_offset[ch] = (pulse_dval[ch] && pulse_cycle[ch] >= phs_shift_delay[ch]) ? phs_shift[ch] : '0;
end endgenerate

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
// PMOD triggers: restarted by wave_trig, trig_N_delay after it; an
// interlock latch stops the modulator trigger (0)
// ---------------------
wire [3:0] trig_enable = {cfg_dsp.trig_enables[3:1], cfg_dsp.trig_enables[0] & ~|intlk_latch_in};
generate for (ch = 0; ch < 4; ch = ch + 1) begin: gen_trig
    triggers trig (
        .clk          (dsp_clk),
        .rst_n        (~wave_trig),
        .enable       (trig_enable[ch]),
        .cfg          (cfg_dsp.trig[ch]),
        .pmod_trigs   (pmod_trigs[ch])
    );
end endgenerate

// SSSB control, active low
assign sssb_rf_switch_out = ~cfg_dsp.sssb_rf_switch;
assign sssb_rst_out = ~cfg_dsp.sssb_rst;

wire [27:0] dsp_clk_frequency;  // lb_clk
freq_count #(.refcnt_width(24), .freq_width(28)) fcnt_dsp_clk (
    .sysclk    (lb_clk),
    .f_in      (dsp_clk),
    .frequency (dsp_clk_frequency),
    .freq_strobe (), .diff_stream (), .diff_stream_strobe (), .glitch_catcher ()
);

// ---------------------
// Status words: the platform's (the core sets its own)
// ---------------------
always_comb begin
    status_lb_platform = '0;
    status_lb_platform.evr_evcnt = evr_evcnt_lb;
    status_lb_platform.evr_ts_valid = evr_ts_valid_lb;
    status_lb_platform.dsp_clk_frequency = dsp_clk_frequency;
    status_lb_platform.sssb_alarm = sssb_alarm;
    status_lb_platform.sssb_rf_status = sssb_rf_status;
    status_lb_platform.evr_frequency_event1 = evr_frequency_events_flat[27:0];
    status_lb_platform.evr_frequency_event2 = evr_frequency_events_flat[55:28];
    status_lb_platform.evr_frequency_event3 = evr_frequency_events_flat[83:56];
    status_lb_platform.evr_frequency_event4 = evr_frequency_events_flat[111:84];
    status_lb_platform.acc_cycles = acc_cycles;
    status_lb_platform.stb_cycles = stb_cycles;
end

endmodule

`default_nettype wire
