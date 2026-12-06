`default_nettype none

// Base llrf_shell (plan §2.1): the generated register file, the shared
// blocks (rx_chain, diag, loops, tx_chain), and the design-owned permits,
// trigger selection, network analyzer and EVR timing.
// Registers, status words and readback windows: uspas_llrf/regmap.py.
module llrf_shell
    import llrf_shell_pkg::*;
    import llrf_shell_regmap_pkg::*;
#(
    parameter integer F_DSP_HZ = 125_000_000,  // dsp_clk frequency, sets the arc_inlk 0.5 s pulse
    parameter integer CBUF_DW = 24,
    parameter integer CBUF_AW = 16,
    parameter integer SIG_BUF_AW = MAP_SIG_BUF_AW,  // buffer depth; at most the map's windows (sim: less)
    localparam integer CIC_SHIFT_BASE = 7,
    localparam integer INLK_SHIFT_BASE = 11, // near 2*np.log2(CIC_BASE_PERIOD) + 2
    localparam integer MON_RW = 44           // must <= 44, see ccfilt.v:51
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

// the typed ports under the names the body uses
wire [LB_ADW-1:0] lb_addr = lb_req.addr;
wire              lb_write = lb_req.write;
wire              lb_read = lb_req.read;
wire              lb_rvalid = lb_req.rvalid;
wire [LB_DW-1:0]  lb_wdata = lb_req.wdata;
wire              lb_prefill = lb_req.prefill;
wire [DW*N_ADC-1:0] adc_data_in = adc_in;  // the same bits, ADC 0 in the LSBs
logic [DW-1:0] dac_data_a_out, dac_data_b_out;
assign dac_out = {dac_data_b_out, dac_data_a_out};

// the external permits and ARC detector I/O, through the design's I/O
permit_in_t permit_in;
permit_out_t permit_out;
assign permit_in = design_pkg::to_permits(design_in);
assign design_out = design_pkg::from_permits(permit_out);
wire drive_permit_in = permit_in.drive_permit;
wire slow_permit_in = permit_in.slow_permit;
wire [2:0] arc_permit_in = permit_in.arc_permit;
logic fast_permit_out;
logic [0:0] evg_permit_out, hpa_permit_out;
logic [2:0] arc_test_out;
logic arc_reset_out;
assign permit_out = '{fast_permit: fast_permit_out, evg_permit: evg_permit_out,
                      hpa_permit: hpa_permit_out, arc_test: arc_test_out, arc_reset: arc_reset_out};

// ---------------------
// Registers, status and readback
// ---------------------
cfg_lb_t cfg_lb;
cfg_dsp_t cfg_dsp;
cfg_dac_t cfg_dac;
cfg_evr_t cfg_evr;
status_lb_t status_lb;
status_dsp_t status_dsp;
wire [LB_ADW-1:0] lb_addr_d1;
wire xfer_snap;
wire [INLK_AW-1:0] inlk_amp_lo_addr, inlk_amp_hi_addr, inlk_inlk_mode_addr;
wire [15:0] inlk_amp_lo, inlk_amp_hi;
wire [1:0] inlk_inlk_mode;
wire [31:0] rd_circle_ready, rd_sig_buf_ready, rd_sig_iq_buf_ready, rd_slow;
wire [31:0] rd_mon_amp, rd_mon_phs, rd_fault_amp, rd_cbuf;
wire [31:0] rd_adc_buf [N_ADC];
wire [31:0] rd_sig_i_buf [N_CH];
wire [31:0] rd_sig_q_buf [N_CH];
wire [31:0] rd_amp_mod [N_DRIVE];   // modulation tables (loop_ctrl)
wire [31:0] rd_phs_mod [N_DRIVE];
wire [N_DRIVE-1:0] wr_amp_mod, wr_phs_mod;

llrf_shell_regs regs (
    .lb_clk(lb_clk), .lb_addr(lb_addr), .lb_write(lb_write), .lb_read(lb_read),
    .lb_wdata(lb_wdata), .lb_prefill(lb_prefill), .lb_rdata(lb_rdata), .lb_addr_d1(lb_addr_d1),
    .dsp_clk(dsp_clk), .dac_clk(dac_clk), .gt_rxclk(gt_rxclk),
    .cfg_lb(cfg_lb), .cfg_dsp(cfg_dsp), .cfg_dac(cfg_dac), .cfg_evr(cfg_evr),
    .inlk_amp_lo_addr(inlk_amp_lo_addr), .inlk_amp_lo(inlk_amp_lo),
    .inlk_amp_hi_addr(inlk_amp_hi_addr), .inlk_amp_hi(inlk_amp_hi),
    .inlk_inlk_mode_addr(inlk_inlk_mode_addr), .inlk_inlk_mode(inlk_inlk_mode),
    .status_lb(status_lb), .status_dsp(status_dsp), .xfer_snap(xfer_snap),
    .rd_circle_ready(rd_circle_ready), .rd_sig_buf_ready(rd_sig_buf_ready),
    .rd_sig_iq_buf_ready(rd_sig_iq_buf_ready), .rd_slow(rd_slow),
    .rd_mon_amp(rd_mon_amp), .rd_mon_phs(rd_mon_phs), .rd_fault_amp(rd_fault_amp),
    .rd_adc_buf(rd_adc_buf), .rd_sig_i_buf(rd_sig_i_buf), .rd_sig_q_buf(rd_sig_q_buf),
    .rd_cbuf(rd_cbuf),
    .rd_amp_mod(rd_amp_mod), .rd_phs_mod(rd_phs_mod), .wr_amp_mod(wr_amp_mod), .wr_phs_mod(wr_phs_mod)
);

wire dsp_reset = cfg_dsp.dsp_reset;

// ---------------------
// RX
// ---------------------
adc_t adc [N_ADC];
bb_t sig_i_data [N_CH];  // to diag: ADC channels (monitor path), then drives
bb_t sig_q_data [N_CH];
bb_t rx_i [N_ADC], rx_q [N_ADC], mon_i [N_ADC], mon_q [N_ADC];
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

genvar ch;
generate for (ch = 0; ch < N_ADC; ch = ch + 1) begin: gen_rx
    assign sig_i_data[ch] = mon_i[ch];
    assign sig_q_data[ch] = mon_q[ch];
end endgenerate

// ---------------------
// Interlock IO
// ---------------------
wire [0:0] drive_permit_sync;
wire [0:0] slow_permit_sync;
reg_tech_cdc drive_permit_cdc (.C(dsp_clk), .I(drive_permit_in), .O(drive_permit_sync));
reg_tech_cdc slow_permit_cdc  (.C(dsp_clk), .I(slow_permit_in), .O(slow_permit_sync));

wire external_permit_in;    // external permit input
wire internal_permit_out;   // internal generated permit output
wire [0:0] inlk_arc_permit; // internal permit from power and arc protection
logic hpa_osc_permit = 1'b1;  // internal permit from HPA oscillation detection, XXX TODO

assign external_permit_in = cfg_dsp.ext_permit_bypass ? 1'b1 : (drive_permit_sync && slow_permit_sync);
assign hpa_permit_out = hpa_osc_permit;
assign internal_permit_out = hpa_osc_permit && inlk_arc_permit;
wire [0:0] sum_drive_enable = internal_permit_out && external_permit_in;

assign fast_permit_out = internal_permit_out;  // to RF drive control and the PLC
// per-drive registers, to the loops block
wire [N_DRIVE-1:0] soft_drive_enable = {cfg_dsp.soft_drive1_enable, cfg_dsp.soft_drive0_enable};
wire [N_DRIVE-1:0] drv_pulse_mode = {cfg_dsp.drv1_pulse_mode, cfg_dsp.drv0_pulse_mode};
assign evg_permit_out = soft_drive_enable[0] && sum_drive_enable;  // XXX ALSU specific

// ---------------------
// Triggering logic
// ---------------------
wire wave_trig;
wire int_trig, evr_trig, ext_trig;  // dsp_clk domain
logic [31:0] trig_count = 0;

// external trigger (synchronized in the SoC), rising edge
logic ext_trigger1 = 0;
always_ff @(posedge dsp_clk) ext_trigger1 <= ext_trigger;
assign ext_trig = ext_trigger & ~ext_trigger1;

// internal trigger, every int_trigger_period clocks; >= so that a shorter
// period written during a count fires on the next clock instead of after
// the counter wraps (2^32 clocks)
logic [31:0] int_trig_cnt = 0;
assign int_trig = (int_trig_cnt >= cfg_dsp.int_trigger_period - 1);
always_ff @(posedge dsp_clk) begin
    int_trig_cnt <= (dsp_reset || int_trig) ? 0 : int_trig_cnt + 1'b1;
    trig_count <= dsp_reset ? 0 : trig_count + wave_trig;
end

wire cbuf_sync;
logic wave_trig_i = 0;
always_ff @(posedge dsp_clk) begin
    case (cfg_dsp.wave_trig_sel)
        WAVE_TRIG_INT:   wave_trig_i <= int_trig;
        WAVE_TRIG_EXT:   wave_trig_i <= ext_trig;
        WAVE_TRIG_SOFT:  wave_trig_i <= cfg_dsp.soft_trigger;
        WAVE_TRIG_EVR:   wave_trig_i <= evr_trig;
        WAVE_TRIG_MIXED: wave_trig_i <= ext_trig | cfg_dsp.soft_trigger;
        default:         wave_trig_i <= cbuf_sync;
    endcase
end

// add trigger delay
pulse_gen #(.AW(24)) trig_delay_gen (
    .clk        (dsp_clk),
    .trigger    (wave_trig_i),
    .start      (cfg_dsp.trigger_delay),
    .high_len   (24'd1),
    .stb_in     (1'b1),
    .res        (4'd0),
    .pulse_dval (wave_trig),
    .pulse_last (),
    .pulse_idx  (),
    .pulse_clk  ()
);
assign trig_out = wave_trig;

// Periodically pass the status to the lb_clk domain
logic [2:0] xcnt = 0;
wire dsp_tick = &xcnt;
always_ff @(posedge dsp_clk) xcnt <= xcnt + 1'b1;

// ---------------------
// Diagnostics: signal buffers, cic_waves, RF power and ARC interlocks
// ---------------------
wire [63:0] evr_live_ts_dsp;
wire [31:0] sig_buf_count;
wire [N_CH-1:0] inlk_hi_lb, inlk_lo_lb, inlk_status_lb, first_fault_status_lb, inlk_latch_lb;
wire [0:0] inlk_permit_out_lb, arc_permit_sum_lb, arc_testing_lb;
wire [2:0] arc_permit_raw_lb, arc_permit_latch_lb;
logic [DWBB:0] sin_phase [N_DRIVE];  // each loop's sinusoid phase (loops), into the slow data
// cic_waves' registers (their names are the register map's)
cic_cfg_t cic_cfg;
assign cic_cfg = '{
    wave_samp_per:   cfg_dsp.wave_samp_per,
    chan_keep:       cfg_dsp.chan_keep,
    base_period:     cfg_dsp.cic_base_period,
    wave_shift:      cfg_dsp.cic_wave_shift,
    inlk_wave_shift: cfg_dsp.inlk_wave_shift,
    post_delay:      cfg_dsp.cbuf_post_delay,
    dsp_tag:         cfg_dsp.dsp_tag
};
diag #(
    .F_DSP_HZ        (F_DSP_HZ),
    .CBUF_DW         (CBUF_DW),
    .CBUF_AW         (CBUF_AW),
    .SIG_BUF_AW      (SIG_BUF_AW),
    .CIC_SHIFT_BASE  (CIC_SHIFT_BASE),
    .INLK_SHIFT_BASE (INLK_SHIFT_BASE),
    .MON_RW          (MON_RW)
) diag (
    .dsp_clk               (dsp_clk),
    .dsp_reset             (dsp_reset),
    .dsp_tick              (dsp_tick),
    .adc                   (adc),
    .sig_i                 (sig_i_data),
    .sig_q                 (sig_q_data),
    .wave_trig             (wave_trig),
    .buf_delay             (cfg_dsp.buf_delay),
    .cbuf_free_run         (cfg_dsp.wave_trig_sel == WAVE_TRIG_ALWAYS),
    .record_en             (sum_drive_enable),
    .evr_timestamp         (evr_live_ts_dsp),
    .sin_phase             (sin_phase),
    .cic_cfg               (cic_cfg),
    .slow_snap_cic         (cfg_dsp.slow_snap_cic),
    .inlk_cfg              (cfg_dsp.inlk),
    .arc_cfg               (cfg_dsp.arc),
    .inlk_amp_lo           (inlk_amp_lo),
    .inlk_amp_lo_addr      (inlk_amp_lo_addr),
    .inlk_amp_hi           (inlk_amp_hi),
    .inlk_amp_hi_addr      (inlk_amp_hi_addr),
    .inlk_inlk_mode        (inlk_inlk_mode),
    .inlk_inlk_mode_addr   (inlk_inlk_mode_addr),
    .arc_permit_in         (arc_permit_in),
    .arc_test_out          (arc_test_out),
    .arc_reset_out         (arc_reset_out),
    .cbuf_sync             (cbuf_sync),
    .inlk_arc_permit       (inlk_arc_permit),
    .sig_buf_count         (sig_buf_count),
    .lb_clk                (lb_clk),
    .lb_read               (lb_read),
    .lb_addr               (lb_addr),
    .lb_addr_d1            (lb_addr_d1),
    .sig_buf_flip          (cfg_lb.sig_buf_flip),
    .circle_buf_flip       (cfg_lb.circle_buf_flip),
    .rd_circle_ready       (rd_circle_ready),
    .rd_sig_buf_ready      (rd_sig_buf_ready),
    .rd_sig_iq_buf_ready   (rd_sig_iq_buf_ready),
    .rd_slow               (rd_slow),
    .rd_mon_amp            (rd_mon_amp),
    .rd_mon_phs            (rd_mon_phs),
    .rd_fault_amp          (rd_fault_amp),
    .rd_adc_buf            (rd_adc_buf),
    .rd_sig_i_buf          (rd_sig_i_buf),
    .rd_sig_q_buf          (rd_sig_q_buf),
    .rd_cbuf               (rd_cbuf),
    .inlk_hi_lb            (inlk_hi_lb),
    .inlk_lo_lb            (inlk_lo_lb),
    .inlk_status_lb        (inlk_status_lb),
    .first_fault_status_lb (first_fault_status_lb),
    .inlk_latch_lb         (inlk_latch_lb),
    .inlk_permit_out_lb    (inlk_permit_out_lb),
    .arc_permit_raw_lb     (arc_permit_raw_lb),
    .arc_permit_latch_lb   (arc_permit_latch_lb),
    .arc_permit_sum_lb     (arc_permit_sum_lb),
    .arc_testing_lb        (arc_testing_lb)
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
// Feedback loops with pulse modulation
// ---------------------
// XXX network analyzer setpoints bypassed for now
bb_t amp_setpoint_mod [N_DRIVE], phs_setpoint_mod [N_DRIVE];  // status: setpoints after the modulation

bb_t drive_i_out [N_DRIVE];
bb_t drive_q_out [N_DRIVE];
bb_t phs_offset [N_DRIVE];
wire signed [14:0] err_out_amp_lb [N_DRIVE];
wire signed [14:0] err_out_phs_lb [N_DRIVE];
generate for (ch = 0; ch < N_DRIVE; ch = ch + 1) begin: gen_drive
    assign phs_offset[ch] = '0;
    // base-band loop output for IQ waveform monitoring
    assign sig_i_data[N_ADC+ch] = drive_i_out[ch];
    assign sig_q_data[N_ADC+ch] = drive_q_out[ch];
end endgenerate

loops loops (
    .dsp_clk         (dsp_clk),
    .dsp_reset       (dsp_reset),
    .dsp_tick        (dsp_tick),
    .cfg             (cfg_dsp.loop),
    .rx_phase_offset (cfg_dsp.rx_phase_offset),
    .tx_phase_offset (cfg_dsp.tx_phase_offset),
    .trig            (wave_trig),
    .pulse_mode      (drv_pulse_mode),
    .drive_permit    (soft_drive_enable & {N_DRIVE{sum_drive_enable}}),
    .phs_offset      (phs_offset),
    .sig_i           (rx_i),
    .sig_q           (rx_q),
    .drive_i         (drive_i_out),
    .drive_q         (drive_q_out),
    .pulse_dval      (),
    .pulse_idx       (),
    .pulse_clk       (),
    .err_amp_lb      (err_out_amp_lb),
    .err_phs_lb      (err_out_phs_lb),
    .amp_setpoint_mod (amp_setpoint_mod),
    .phs_setpoint_mod (phs_setpoint_mod),
    .sin_phase        (sin_phase),
    .lb_clk          (lb_clk),
    .lb_addr         (lb_addr[MAP_MOD_AW-1:0]),
    .lb_wdata        (lb_wdata[DWBB-1:0]),
    .wr_amp_mod      (wr_amp_mod),
    .wr_phs_mod      (wr_phs_mod),
    .rd_amp_mod      (rd_amp_mod),
    .rd_phs_mod      (rd_phs_mod)
);

// ---------------------
// TX
// ---------------------
tx_chain tx_chain (
    .dsp_clk              (dsp_clk),
    .dsp_reset            (dsp_reset),
    .drive_i              (drive_i_out),
    .drive_q              (drive_q_out),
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
// Status words
// ---------------------
assign status_lb.rf_pwr_hi = inlk_hi_lb;
assign status_lb.rf_pwr_lo = inlk_lo_lb;
assign status_lb.rf_pwr_status = inlk_status_lb;
assign status_lb.rf_pwr_first_fault_status = first_fault_status_lb;
assign status_lb.rf_pwr_latch = inlk_latch_lb;
assign status_lb.rf_pwr_permit_sum = inlk_permit_out_lb;
assign status_lb.arc_permit_raw = arc_permit_raw_lb;
assign status_lb.arc_permit_latch = arc_permit_latch_lb;
assign status_lb.arc_permit_sum = arc_permit_sum_lb;
assign status_lb.loop0_amp_err = err_out_amp_lb[0];
assign status_lb.loop0_phs_err = err_out_phs_lb[0];
assign status_lb.loop1_amp_err = err_out_amp_lb[1];
assign status_lb.loop1_phs_err = err_out_phs_lb[1];
assign status_lb.evr_evcnt = evr_evcnt_lb;
assign status_lb.evr_ts_valid = evr_ts_valid_lb;
assign status_lb.evr_hb_valid = hb_valid_lb;
assign status_lb.evr_pps_valid = pps_valid_lb;
assign status_lb.evr_oc_valid = oc_valid_lb;
assign status_lb.evr_oc_frequency = oc_evr_frequency;
assign status_lb.arc_testing = arc_testing_lb;

// Self-consistent readout of all 64 bits of evr_live_ts_dsp: the high word
// is latched when the dsp_clk status bank is snapshot (evr_live_ts_lo slot 0)
logic [31:0] evr_live_ts_hi = 0;
always_ff @(posedge dsp_clk) if (xfer_snap) evr_live_ts_hi <= evr_live_ts_dsp[63:32];
assign status_dsp.evr_live_ts_lo = evr_live_ts_dsp[31:0];
assign status_dsp.evr_live_ts_hi = evr_live_ts_hi;
assign status_dsp.loop0_amp_setpoint_mod = amp_setpoint_mod[0];
assign status_dsp.loop0_phs_setpoint_mod = phs_setpoint_mod[0];
assign status_dsp.sig_buf_count = sig_buf_count;
assign status_dsp.loop1_amp_setpoint_mod = amp_setpoint_mod[1];
assign status_dsp.loop1_phs_setpoint_mod = phs_setpoint_mod[1];
assign status_dsp.trig_count = trig_count;
assign status_dsp.fast_permit_out = inlk_arc_permit;
assign status_dsp.drive_permit_in = drive_permit_sync;
assign status_dsp.slow_permit_in = slow_permit_sync;
assign status_dsp.evg_permit_out = evg_permit_out;
assign status_dsp.hpa_permit_out = hpa_permit_out;
assign status_dsp.drive_permit_out = sum_drive_enable;

endmodule

`default_nettype wire
