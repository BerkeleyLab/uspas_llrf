`default_nettype none

// The test/reset pulse lasts 2**ARC_INLK_PULSE_CW clk cycles: 2**27 is
// 1.07 s at 125 MHz (0.54 s at 250 MHz, 1.42 s at 94 MHz). It only needs to
// be long enough for the ARC detectors to act on it, so it does not follow
// the clock frequency. Testbenches shorten it (-DARC_INLK_PULSE_CW=10).
`ifndef ARC_INLK_PULSE_CW
`define ARC_INLK_PULSE_CW 27
`endif

module arc_inlk
    import llrf_core_pkg::*;
#(
    parameter N_CH = 3
) (
    input wire          clk,
    input wire arc_cfg_t     cfg,

    // status readout
    output logic [N_CH-1:0]   permit_raw_out,
    output logic [N_CH-1:0]   permit_latch_out,
    output logic        permit_sum_out,
    output logic        testing_out,     // test/reset pulse active

    // device interface
    input wire [N_CH-1:0]    dev_permit_in,
    output logic [N_CH-1:0]   dev_test_out,
    output logic        dev_reset_out
);

logic [N_CH-1:0] permit_latch_r=0;
logic [N_CH-1:0] permit_rbk=0;

always_ff @(posedge clk) begin
    permit_latch_r <= dev_permit_in & ({N_CH{cfg.reset_latch}} | permit_latch_r);
end

assign permit_latch_out = permit_latch_r;
assign permit_sum_out = & ( ~cfg.permit_mask[N_CH-1:0] | permit_latch_r);
assign permit_raw_out = permit_rbk;

localparam integer CW = `ARC_INLK_PULSE_CW;
logic [CW-1:0] counter=0;

logic testing=1'b0;
logic [N_CH:0] reset_test_mask_r=0;
assign {dev_reset_out, dev_test_out} = testing ? reset_test_mask_r : {(N_CH+1){1'b0}};
// Test and reset requests are ignored while a pulse is active
assign testing_out = testing;

always_ff @(posedge clk) begin
  permit_rbk <= dev_permit_in;
  if (testing) begin
    counter <= counter + 1;  // wraps to 0 at the end of the pulse
    if (&counter) testing <= 1'b0;
  end else begin
    if (cfg.test_stb | cfg.reset_arc_dev) begin
      // Ignore test_mask if reset requested
      if (cfg.reset_arc_dev) reset_test_mask_r <= {1'b1, {N_CH{1'b0}}};
      else reset_test_mask_r <= {1'b0, cfg.test_mask[N_CH-1:0]};
      testing <= 1'b1;
    end
  end
end

endmodule

`default_nettype wire
