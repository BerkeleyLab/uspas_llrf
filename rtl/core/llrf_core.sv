`default_nettype none

// Portable LLRF core (plan §2.10, step 19a): the generated register file,
// the feedback loops (loops), the diagnostics with the RF power and ARC
// interlocks (diag), the trigger selection and delay, and the permits. It
// takes baseband I/Q per receive channel and gives the drive I/Q per loop;
// the platform supplies the signal chains (Zest: rx_chain, tx_chain), the
// EVR receiver and the design hooks (llrf_shell.sv). Registers, status words
// and readback windows: uspas_llrf_core/regmap.py.
module llrf_core
    import llrf_core_pkg::*;
    import llrf_shell_regmap_pkg::*;
#(
    parameter integer CBUF_DW = 24,
    parameter integer CBUF_AW = MAP_CBUF_AW,  // circle buffer depth; at most the map's window (sim: less)
    parameter integer SIG_BUF_AW = MAP_SIG_BUF_AW,  // buffer depth; at most the map's windows (sim: less)
    parameter integer LB_RD_PIPE = 0,  // read cycles the readback mux adds (D46): READ_DELAY 3 + LB_RD_PIPE
    localparam integer CIC_SHIFT_BASE = 7,
    localparam integer INLK_SHIFT_BASE = 11, // near 2*np.log2(CIC_BASE_PERIOD) + 2
    localparam integer MON_RW = 44           // must <= 44, see ccfilt.v:51
) (
    // Localbus interface: the register file's segment
    input wire           lb_clk,
    input wire lb_req_t  lb_req,          // write, read, rvalid, prefill, addr, wdata
    output logic [LB_DW-1:0]   lb_rdata,

    // Register copies for the platform's blocks (the register file's dac
    // and evr domains): the TX chain's and the EVR receiver's registers
    input wire           dac_clk,
    input wire           evr_clk,
    output cfg_dsp_t     cfg_dsp,         // dsp_clk: also dsp_reset and the RX chain's
    output cfg_dac_t     cfg_dac,
    output cfg_evr_t     cfg_evr,
    // the platform's lb_clk status words; the core sets its own fields
    input wire status_lb_t     status_lb_platform,

    // Signals, dsp_clk domain
    input wire           dsp_clk,
    input wire adc_t     adc [N_ADC],     // raw samples, to the ADC buffers
    input wire bb_t      sig_i [N_ADC],   // baseband, to the loops
    input wire bb_t      sig_q [N_ADC],
    input wire bb_t      mon_i [N_ADC],   // baseband or DC, to the signal buffers and interlocks
    input wire bb_t      mon_q [N_ADC],
    output bb_t          drive_i [N_DRIVE],
    output bb_t          drive_q [N_DRIVE],

    // Triggers, dsp_clk domain
    input wire           ext_trigger,     // level, synchronized by the platform
    input wire           evr_trig,        // strobe
    input wire [31:0]    evr_trig_delay,  // added to trigger_delay when the EVR trigger is selected
    input wire [63:0]    evr_timestamp,
    output logic         wave_trig,       // the master trigger, after its delay

    // Permits
    input wire permit_in_t     permit_in,   // asynchronous
    output permit_out_t        permit_out,
    input wire [N_DRIVE-1:0]   drive_arm,   // per loop, the design's arm, ANDed with soft_driveN_enable
                                            // and the permits (tie high if the design has none)

    // Design hooks into the loops
    input wire bb_t            phs_offset [N_DRIVE],  // added to the phase setpoint
    output logic [N_DRIVE-1:0] pulse_dval,
    output logic [PULSE_AW-1:0] pulse_cycle [N_DRIVE] // dsp clocks into the pulse
);

// the buffer reads its low CBUF_AW address bits: a deeper buffer than the
// map's window would be read only in part
if (CBUF_AW > MAP_CBUF_AW) begin : bad_cbuf_aw
    initial $error("llrf_core: CBUF_AW exceeds the map's circle_data window (MAP_CBUF_AW)");
end

// the typed ports under the names the body uses
wire [LB_ADW-1:0] lb_addr = lb_req.addr;
wire              lb_write = lb_req.write;
wire              lb_read = lb_req.read;
wire [LB_DW-1:0]  lb_wdata = lb_req.wdata;
wire              lb_prefill = lb_req.prefill;

// ---------------------
// Registers, status and readback
// ---------------------
cfg_lb_t cfg_lb;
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
wire [31:0] rd_amp_ff [N_DRIVE];    // feed-forward tables (loop_ctrl)
wire [31:0] rd_phs_ff [N_DRIVE];
wire [N_DRIVE-1:0] wr_amp_ff, wr_phs_ff;

llrf_shell_regs #(.LB_RD_PIPE(LB_RD_PIPE)) regs (
    .lb_clk(lb_clk), .lb_addr(lb_addr), .lb_write(lb_write), .lb_read(lb_read),
    .lb_wdata(lb_wdata), .lb_prefill(lb_prefill), .lb_rdata(lb_rdata), .lb_addr_d1(lb_addr_d1),
    .dsp_clk(dsp_clk), .dac_clk(dac_clk), .gt_rxclk(evr_clk),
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
    .rd_amp_mod(rd_amp_mod), .rd_phs_mod(rd_phs_mod), .wr_amp_mod(wr_amp_mod), .wr_phs_mod(wr_phs_mod),
    .rd_amp_ff(rd_amp_ff), .rd_phs_ff(rd_phs_ff), .wr_amp_ff(wr_amp_ff), .wr_phs_ff(wr_phs_ff)
);

wire dsp_reset = cfg_dsp.dsp_reset;

// signal buffer channels: the receive channels (monitor path), then the drives
bb_t sig_i_data [N_CH];
bb_t sig_q_data [N_CH];
genvar ch;
generate for (ch = 0; ch < N_ADC; ch = ch + 1) begin: gen_rx
    assign sig_i_data[ch] = mon_i[ch];
    assign sig_q_data[ch] = mon_q[ch];
end endgenerate

// ---------------------
// Permits
// ---------------------
wire [0:0] drive_permit_sync;
wire [0:0] slow_permit_sync;
reg_tech_cdc drive_permit_cdc (.C(dsp_clk), .I(permit_in.drive_permit), .O(drive_permit_sync));
reg_tech_cdc slow_permit_cdc  (.C(dsp_clk), .I(permit_in.slow_permit), .O(slow_permit_sync));

wire external_permit_in;    // external permit input
wire internal_permit_out;   // internal generated permit output
wire [0:0] inlk_arc_permit; // internal permit from power and arc protection
logic hpa_osc_permit = 1'b1;  // internal permit from HPA oscillation detection, XXX TODO
logic [0:0] hpa_permit_out;
logic [2:0] arc_test_out;
logic arc_reset_out;

assign external_permit_in = cfg_dsp.ext_permit_bypass ? 1'b1 : (drive_permit_sync && slow_permit_sync);
assign hpa_permit_out = hpa_osc_permit;
assign internal_permit_out = hpa_osc_permit && inlk_arc_permit;

wire [N_DRIVE-1:0] soft_drive_enable = {cfg_dsp.soft_drive1_enable, cfg_dsp.soft_drive0_enable};
wire [N_DRIVE-1:0] drv_pulse_mode = {cfg_dsp.drv1_pulse_mode, cfg_dsp.drv0_pulse_mode};
// The permits are registered once after the interlock and permit logic
// (D46): a trip turns the drive off one dsp_clk later, and the gating they
// fan out to (the loops' drive, the waveform recorders, the guest's DAC
// path) starts at a register. Each loop's drive enable gates its drive
// (D40, D41). They boot 0, as the interlock latch does.
logic [0:0] fast_permit = 1'b0, sum_drive_enable = 1'b0;
logic [N_DRIVE-1:0] drive_enable = '0;
always_ff @(posedge dsp_clk) begin
    fast_permit <= internal_permit_out;
    sum_drive_enable <= internal_permit_out && external_permit_in;
    drive_enable <= soft_drive_enable & drive_arm & {N_DRIVE{internal_permit_out && external_permit_in}};
end
assign permit_out = '{fast_permit: fast_permit,  // to RF drive control and the PLC
                      drive_enable: drive_enable, hpa_permit: hpa_permit_out,
                      arc_test: arc_test_out, arc_reset: arc_reset_out};

// ---------------------
// Triggering logic
// ---------------------
wire int_trig, ext_trig;  // dsp_clk domain
logic [31:0] trig_count = 0;

// external trigger, rising edge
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

// trigger delay: trigger_delay for every source, plus evr_trig_delay for
// the EVR trigger (LEMP: its mode delay; 0 elsewhere)
wire [31:0] trigger_delay = 32'(cfg_dsp.trigger_delay);  // zero-extended (24-bit register)
wire [31:0] trig_delay = trigger_delay + ((cfg_dsp.wave_trig_sel == WAVE_TRIG_EVR) ? evr_trig_delay : 32'd0);
pulse_gen #(.AW(32)) trig_delay_gen (
    .clk        (dsp_clk),
    .trigger    (wave_trig_i),
    .start      (trig_delay),
    .high_len   (32'd1),
    .stb_in     (1'b1),
    .res        (4'd0),
    .pulse_dval (wave_trig),
    .pulse_last (),
    .pulse_idx  (),
    .pulse_cycle ()
);

// Periodically pass the status to the lb_clk domain
logic [2:0] xcnt = 0;
wire dsp_tick = &xcnt;
always_ff @(posedge dsp_clk) xcnt <= xcnt + 1'b1;

// ---------------------
// Diagnostics: signal buffers, cic_waves, RF power and ARC interlocks
// ---------------------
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
    .evr_timestamp         (evr_timestamp),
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
    .arc_permit_in         (permit_in.arc_permit),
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
// Feedback loops with pulse modulation
// ---------------------
// XXX network analyzer setpoints bypassed for now
bb_t amp_setpoint_mod [N_DRIVE], phs_setpoint_mod [N_DRIVE];  // status: setpoints after the modulation
wire signed [14:0] err_out_amp_lb [N_DRIVE];
wire signed [14:0] err_out_phs_lb [N_DRIVE];
generate for (ch = 0; ch < N_DRIVE; ch = ch + 1) begin: gen_drive
    // base-band loop output for IQ waveform monitoring
    assign sig_i_data[N_ADC+ch] = drive_i[ch];
    assign sig_q_data[N_ADC+ch] = drive_q[ch];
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
    .drive_permit    (drive_enable),
    .phs_offset      (phs_offset),
    .sig_i           (sig_i),
    .sig_q           (sig_q),
    .drive_i         (drive_i),
    .drive_q         (drive_q),
    .pulse_dval      (pulse_dval),
    .pulse_idx       (),
    .pulse_cycle     (pulse_cycle),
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
    .rd_phs_mod      (rd_phs_mod),
    .wr_amp_ff       (wr_amp_ff),
    .wr_phs_ff       (wr_phs_ff),
    .rd_amp_ff       (rd_amp_ff),
    .rd_phs_ff       (rd_phs_ff)
);

// ---------------------
// Status words
// ---------------------
// lb_clk: the platform's fields (EVR receiver, design extras) with the core's own
always_comb begin
    status_lb = status_lb_platform;
    status_lb.rf_pwr_hi = inlk_hi_lb;
    status_lb.rf_pwr_lo = inlk_lo_lb;
    status_lb.rf_pwr_status = inlk_status_lb;
    status_lb.rf_pwr_first_fault_status = first_fault_status_lb;
    status_lb.rf_pwr_latch = inlk_latch_lb;
    status_lb.rf_pwr_permit_sum = inlk_permit_out_lb;
    status_lb.arc_permit_raw = arc_permit_raw_lb;
    status_lb.arc_permit_latch = arc_permit_latch_lb;
    status_lb.arc_permit_sum = arc_permit_sum_lb;
    status_lb.loop0_amp_err = err_out_amp_lb[0];
    status_lb.loop0_phs_err = err_out_phs_lb[0];
    status_lb.loop1_amp_err = err_out_amp_lb[1];
    status_lb.loop1_phs_err = err_out_phs_lb[1];
    status_lb.arc_testing = arc_testing_lb;
end

// dsp_clk: all the core's. Self-consistent readout of all 64 bits of
// evr_timestamp: the high word is latched when the dsp_clk status bank is
// snapshot (evr_live_ts_lo slot 0)
logic [31:0] evr_live_ts_hi = 0;
always_ff @(posedge dsp_clk) if (xfer_snap) evr_live_ts_hi <= evr_timestamp[63:32];
assign status_dsp.evr_live_ts_lo = evr_timestamp[31:0];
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
assign status_dsp.drv0_enable_out = drive_enable[0];
assign status_dsp.hpa_permit_out = hpa_permit_out;
assign status_dsp.drive_permit_out = sum_drive_enable;
assign status_dsp.drv1_enable_out = drive_enable[1];

endmodule

`default_nettype wire
