`default_nettype none

// Types and constants of the portable LLRF core (llrf_core.sv, plan §2.10):
// channel counts, widths, the block config structs, the trigger encoding and
// the permits. The platform's own types (the Zest's DAC samples and LO) are
// in llrf_shell_pkg.sv; the register map types are generated separately
// (designs/<d>/_gen/llrf_shell_regmap_pkg.sv). The configuration, the
// channel counts and the raw ADC buffers, is generated with the register map
// (_gen/llrf_core_cfg_pkg.sv, uspas_llrf_core/regmap.py).
package llrf_core_pkg;
    localparam int N_ADC = llrf_core_cfg_pkg::N_ADC;      // receive channels
    localparam int N_DRIVE = llrf_core_cfg_pkg::N_DRIVE;  // feedback loops
    localparam int N_CH = N_ADC + N_DRIVE;
    localparam bit RAW_ADC_BUF = llrf_core_cfg_pkg::RAW_ADC_BUF;  // raw ADC buffers in diag
    localparam int DW = 16;      // raw ADC sample width
    localparam int DWBB = 18;    // baseband width
    localparam int LB_ADW = localbus_pkg::LB_ADW;
    localparam int LB_DW = localbus_pkg::LB_DW;

    typedef logic signed [DW-1:0] adc_t;
    typedef logic signed [DWBB-1:0] bb_t;

    // the core's localbus segment request (localbus_pkg.sv: write, read,
    // rvalid, prefill, addr, wdata); lb_clk and lb_rdata are separate ports
    typedef localbus_pkg::lb_req_t lb_req_t;

    // wave_trig_sel encoding (uspas_llrf_core.regmap.WaveTrigSel)
    localparam logic [2:0] WAVE_TRIG_INT    = 3'd0,  // internal trigger
                           WAVE_TRIG_EXT    = 3'd1,  // external trigger
                           WAVE_TRIG_SOFT   = 3'd2,  // software trigger
                           WAVE_TRIG_EVR    = 3'd3,  // EVR trigger
                           WAVE_TRIG_ALWAYS = 3'd4,  // internal trigger, cbuf continuous
                           WAVE_TRIG_MIXED  = 3'd5;  // external or software trigger

    // Register configs of the blocks (plan §2.2): uspas_llrf_core/regmap.py puts
    // the registers of instance <inst> (Reg(inst=<inst>)) into the field
    // cfg_<domain>.<inst> of type <inst>_cfg_t, one member per register,
    // named without the '<inst>_' prefix (indexed: '<inst><n>_'). `// strobe`
    // members are high for one cycle after the write; signed registers are
    // signed members.
    localparam int INLK_AW = 4;  // monitor_inlk tables: amp_lo, amp_hi, inlk_mode
    localparam int PULSE_AW = 32;  // loop_ctrl pulse counter
    localparam int PULSE_RW = 4;   // loop_ctrl pulse resolution shift
    localparam int MOD_AW = 14;    // loop_ctrl modulation table depth 2^MOD_AW
    localparam int FF_AW = 12;     // loop_ctrl feed-forward table depth 2^FF_AW (D45)

    // cic_waves' control registers, built by the core from registers that
    // keep their own names (wave_samp_per, chan_keep, cic_base_period,
    // cic_wave_shift, inlk_wave_shift, cbuf_post_delay, dsp_tag)
    typedef struct packed {
        logic [6:0]      wave_samp_per;
        logic [N_CH-1:0] chan_keep;
        logic [6:0]      base_period;
        logic [3:0]      wave_shift;
        logic [3:0]      inlk_wave_shift;
        logic [15:0]     post_delay;
        logic [7:0]      dsp_tag;
    } cic_cfg_t;                   // cic_waves

    typedef struct packed {
        logic       reset_inlk;    // strobe
        logic [9:0] permit_mask;
    } inlk_cfg_t;                  // monitor_inlk

    typedef struct packed {
        logic       reset_latch;   // strobe
        logic       reset_arc_dev; // strobe
        logic [7:0] permit_mask;
        logic [7:0] test_mask;
        logic       test_stb;      // strobe
    } arc_cfg_t;                   // arc_inlk

    typedef struct packed {
        logic        [2:0]  adc_chan;          // field: ADC channel
        logic signed [17:0] amp_setpoint;
        logic signed [17:0] max_amp_setpoint;
        logic signed [17:0] phs_setpoint;
        logic signed [17:0] Kp_amp;
        logic signed [17:0] Kp_phs;
        logic signed [17:0] Ki_amp;
        logic signed [17:0] Ki_phs;
        logic               amp_enable;
        logic               phs_enable;
        logic               amp_reset;
        logic               phs_reset;
        logic        [PULSE_AW-1:0] pulse_start;
        logic        [PULSE_AW-1:0] pulse_high_len;
        logic        [PULSE_RW-1:0] pulse_res_shift;  // 2^pulse_res_shift clocks per table entry
        logic        [MOD_AW:0]     mod_len;          // table entries used, saturated to 2^MOD_AW
        logic               amp_mod_enable;
        logic               phs_mod_enable;
        // sinusoidal modulation (CW: not gated by the pulse, free-running), dds with DWH 32
        logic               amp_sin_enable;
        logic               phs_sin_enable;
        logic        [17:0] sin_amplitude;
        logic        [11:0] sin_modulo;
        logic        [31:0] sin_phase_step_h;
        logic        [11:0] sin_phase_step_l;
    } loop_cfg_t;                  // loop_ctrl (loops): cfg_dsp.loop[n], registers loopN_*

    // the core's external permits and ARC detector I/O, which a design with
    // the hardware carries in its design_in/design_out (design_pkg's
    // to_permits and from_permits; ALSU: designs/alsu/design_pkg.sv)
    typedef struct packed {
        logic       drive_permit;  // from RF drive control
        logic       slow_permit;   // from the master interlock PLC
        logic [2:0] arc_permit;    // from the ARC detectors
    } permit_in_t;

    typedef struct packed {
        logic       fast_permit;   // to RF drive control and the master interlock PLC
        logic [N_DRIVE-1:0] drive_enable;  // per loop: soft_driveN_enable & drive_arm & the permits (ALSU: to the EVG)
        logic       hpa_permit;    // to the HPA (oscillation protection)
        logic [2:0] arc_test;      // to the ARC detectors: self-test
        logic       arc_reset;     //   and remote reset
    } permit_out_t;
endpackage

`default_nettype wire
