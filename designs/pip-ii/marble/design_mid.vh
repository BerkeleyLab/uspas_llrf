// pip-ii chassis I/O (designs/README.md, Chassis I/O), included at the end of
// marble_zest_mid.vh. Pins not assigned here stay undriven.
assign design_in = '0;  // the base shell has no design I/O

// Zest PMOD2 (J18): trigger input on [1], as AWA (no up converter enables)
reg_tech_cdc ext_trigger_sync (.I(ZEST_PMOD2[1]), .C(dsp_clk), .O(ext_trigger));
