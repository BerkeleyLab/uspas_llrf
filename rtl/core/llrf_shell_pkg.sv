`default_nettype none

// Types of the Marble llrf_shell's platform side (plan §2.10): the Zest's
// DAC samples and LO, and the LEMP triggers' registers. The portable core's
// types (channel counts, widths, block configs, permits) are in
// llrf_core_pkg.sv; the register map types are generated separately
// (designs/<d>/_gen/llrf_shell_regmap_pkg.sv).
package llrf_shell_pkg;
    import llrf_core_pkg::DW;
    localparam int DWLO = 18;    // LO width

    typedef logic [DW-1:0] dac_t;

    typedef struct packed {
        logic [31:0] width;        // dsp clocks high
        logic [31:0] delay;        // dsp clocks after global_delay
    } trig_cfg_t;                  // triggers (LEMP): cfg_dsp.trig[n], registers trig_N_*
endpackage

`default_nettype wire
