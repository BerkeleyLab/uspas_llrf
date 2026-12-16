`default_nettype none

// Design I/O of the base shell (platform/marble_zest/llrf_shell.sv): its design_in and
// design_out ports, typed per design (plan 14c). A design with its own I/O has
// its own design_pkg (designs/alsu/design_pkg.sv with the base shell,
// designs/lemp/design_pkg.sv with its own shell); the top
// (platform/marble_zest/marble_zest_mid.vh) connects them, and the design's
// design_mid.vh drives design_in and uses design_out. This design has no
// design I/O: one unused bit each (a packed struct cannot be empty).
package design_pkg;
    import llrf_core_pkg::permit_in_t;
    import llrf_core_pkg::permit_out_t;

    typedef struct packed {
        logic unused;
    } design_in_t;

    typedef struct packed {
        logic unused;
    } design_out_t;

    // the base shell's permit and ARC I/O (llrf_core_pkg): none here, so the
    // external permits are held on and the ARC inputs off, and the outputs go
    // nowhere
    function automatic permit_in_t to_permits(design_in_t d);
        return '{drive_permit: 1'b1, slow_permit: 1'b1, arc_permit: 3'b000};
    endfunction

    function automatic design_out_t from_permits(permit_out_t p);
        return '0;
    endfunction
endpackage

`default_nettype wire
