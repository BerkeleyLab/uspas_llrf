// USPAS chassis I/O (designs/README.md, Chassis I/O), included at the end of
// marble_zest_mid.vh. Pins not assigned here stay undriven.
assign design_in = '0;  // the base shell has no design I/O

// Marble PMOD1 (J12): trigger input on [0], the shell's trigger output on [1]
reg_tech_cdc ext_trigger_sync (.I(PMOD1[0]), .C(dsp_clk), .O(ext_trigger));
assign PMOD1[1] = trig_out;
