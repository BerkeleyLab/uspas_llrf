`default_nettype none

// ALSU design I/O of the base shell (platform/marble_zest/llrf_shell.sv, plan 14c): the
// external permits from and to the FO board (PMOD2) and the ARC detectors
// (PMOD1), connected in designs/alsu/marble/design_mid.vh.
package design_pkg;
    typedef llrf_core_pkg::permit_in_t design_in_t;
    typedef llrf_core_pkg::permit_out_t design_out_t;

    function automatic llrf_core_pkg::permit_in_t to_permits(design_in_t d);
        return d;
    endfunction

    function automatic design_out_t from_permits(llrf_core_pkg::permit_out_t p);
        return p;
    endfunction
endpackage

`default_nettype wire
