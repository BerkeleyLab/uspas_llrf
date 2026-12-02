// AWA chassis I/O (designs/README.md, Chassis I/O), included at the end of
// marble_zest_mid.vh. Pins not assigned here stay undriven.
assign design_in = '0;  // the base shell has no design I/O

// Zest PMOD2 (J18): trigger input on [1]
reg_tech_cdc ext_trigger_sync (.I(ZEST_PMOD2[1]), .C(dsp_clk), .O(ext_trigger));

// Zest PMOD1 (J17): the chassis up converter enables on [7:6], on from
// configuration
assign ZEST_PMOD1[7:6] = 2'b11;
