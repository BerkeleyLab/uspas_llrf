// Modules of a guest that share names with the IP's (pynq_llrf has its own
// pulse_gen, dsp_core and bedrock copies): linted together with ip_plain,
// generated with --prefix, to show the prefix keeps the two apart.
module pulse_gen (input clk, input trigger, output pulse_out);
assign pulse_out = trigger;
endmodule

module dsp_core (input clk, output y);
assign y = clk;
endmodule

module reg_tech_cdc (input C, input I, output O);
assign O = I;
endmodule

module llrf_core_ip (input clk, output y);
assign y = clk;
endmodule
