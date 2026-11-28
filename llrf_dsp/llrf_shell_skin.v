module llrf_skin #(
    parameter N_ADC = 8,
    parameter LB_ADW = 18,
    parameter DW = 16
) (
    // ---------------------
    // Localbus interface
    // ---------------------
    input                lb_clk,
    input [LB_ADW-1:0]   lb_addr,
    input                lb_write,
    input                lb_read,
    input                lb_rvalid,
    input [31:0]         lb_wdata,
    output [31:0]        lb_rdata,
    input                lb_prefill,

    // ---------------------
    // Digitizer interface
    // ---------------------
    input                dsp_clk,
    input [DW*N_ADC-1:0] adc_data_in,
    input                dac_clk,
    output [DW-1:0]      dac_data_a_out,
    output [DW-1:0]      dac_data_b_out,

    // ---------------------
    // FO Interlock interface
    // ---------------------
    input                drive_permit_in,     // From RF Drive Control
    input                slow_permit_in,      // From Master Interlock PLC
    output               fast_permit_out,     // To RF Drive Control
    output               fast_rf_permit_out,  // To Master Interlock PLC
    output               evg_permit_out,      // To EVG
    output               hpa_permit_out,      // To HPA (Osc Permit)

    // ---------------------
    // ARC Interlock interface
    // ---------------------
    input [2:0]          arc_permit_in,
    output [2:0]         arc_test_out,
    output               arc_reset_out,

    // ---------------------
    // to EVR interface
    // ---------------------
    input                gt_rxclk,
    input [15:0]         gt_rxdata,
    input [1:0]          gt_rxcharisk,

    input                ext_trigger,
    output               trig_out
);


// Localbus
(* magic_cdc *) reg [LB_ADW-1:0]  lb_addr_r=0;
(* magic_cdc *) reg lb_write_r=0, lb_read_r=0, lb_rvalid_r=0;
(* magic_cdc *) reg [31:0]        lb_wdata_r=0;
(* magic_cdc *) reg [31:0]        lb_rdata_r=0;
/*           */ wire [31:0]       lb_rdata_x;
(* magic_cdc *) reg               lb_prefill_r=0;
always @(posedge lb_clk) begin
	lb_addr_r <= lb_addr;
	lb_write_r <= lb_write;
	lb_read_r <= lb_read;
	lb_rvalid_r <= lb_rvalid;
	lb_wdata_r <= lb_wdata;
	lb_rdata_r <= lb_rdata_x;
    lb_prefill_r <= lb_prefill;
end
assign lb_rdata = lb_rdata_r;

// Digitizer
(* magic_cdc *) reg [DW*N_ADC-1:0] adc_data_in_r=0;
always @(posedge dsp_clk) adc_data_in_r <= adc_data_in;

// EVR
(* magic_cdc *) reg [15:0] gt_rxdata_good_r=0;
(* magic_cdc *) reg [1:0] gt_rxcharisk_good_r=0;
always @(posedge gt_rxclk) begin
    gt_rxdata_good_r <= gt_rxdata;
	gt_rxcharisk_good_r <= gt_rxcharisk;
end

(* magic_cdc *) reg drive_permit_in_r=0;
(* magic_cdc *) reg slow_permit_in_r=0;
(* magic_cdc *) reg [2:0] arc_permit_in_r=0;
always @(posedge dsp_clk) begin
	drive_permit_in_r <= drive_permit_in;
	slow_permit_in_r <= slow_permit_in;
	arc_permit_in_r <= arc_permit_in;
end

// External Trigger (stands in for the SoC's synchronizer, soc/common/system.sv)
(* magic_cdc *) reg [0:0] ext_trigger_r=0;
always @(posedge dsp_clk) begin
    ext_trigger_r <= ext_trigger;
end

llrf_shell #(.CBUF_AW(11)) dsp (
    .lb_clk             (lb_clk),
    // lb_req_t (llrf_dsp/llrf_shell_pkg.sv) in its field order: write, read,
    // rvalid, prefill, addr, wdata (a flat vector in the sv2v-converted shell)
    .lb_req             ({lb_write_r, lb_read_r, lb_rvalid_r, lb_prefill_r, lb_addr_r, lb_wdata_r}),
    .lb_rdata           (lb_rdata_x),

    .dsp_clk            (dsp_clk),
    .adc_in             (adc_data_in_r),  // adc_t [N_ADC-1:0]: ADC 0 in the LSBs
    .dac_clk            (dac_clk),
    .dac_out            ({dac_data_b_out, dac_data_a_out}),

    .drive_permit_in    (drive_permit_in_r),
    .slow_permit_in     (slow_permit_in_r),
    .fast_permit_out    (fast_permit_out),
    .hpa_permit_out     (hpa_permit_out),

    .arc_permit_in      (arc_permit_in_r),
    .arc_test_out       (arc_test_out),
    .arc_reset_out      (arc_reset_out),

    .gt_rxclk           (gt_rxclk),
    .gt_rxdata          (gt_rxdata_good_r),
    .gt_rxcharisk       (gt_rxcharisk_good_r),
    .trig_out           (trig_out),
    .ext_trigger        (ext_trigger_r),
    .design_in          (1'b0),  // the base shell's design_pkg: one unused bit
    .design_out         ()
);

endmodule
