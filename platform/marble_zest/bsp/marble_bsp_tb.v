`timescale  1ns / 1ps

module marble_bsp_tb;
`include "regmap_marble_bsp.vh"

localparam LB_ADW           = 18;
localparam LB_READ_DELAY    = 3;
parameter real LB_CLK_CYCLE      = 8.0;   // ns
parameter real GT_REF_CLK_CYCLE = 1000.0 / `EVR_GT_REF_FREQ_MHZ;  // ns
parameter real DSP_CLK_CYCLE    = 1000.0 / `DSP_FREQ_MHZ;  // ns

// DSP clock generation
reg dsp_clk;
initial begin
    dsp_clk = 0;
    forever #(DSP_CLK_CYCLE/2) dsp_clk = ~dsp_clk;
end


// GT clock generation
reg gt_clk;
initial begin
    gt_clk = 0;
    #(1.1);  // phase shift that might be discovered by phase_diff_evr?
    forever #(GT_REF_CLK_CYCLE/2) gt_clk = ~gt_clk;
end
// 200 MHz clock generation
reg clk_200;
initial begin
    clk_200 = 0;
    forever #(2.500) clk_200 = ~clk_200;
end
// Localbus clock generation
reg lb_clk;
initial begin
    lb_clk = 0;
    forever #(LB_CLK_CYCLE/2) lb_clk = ~lb_clk;
end


    `include "localbus.vh"

    reg spi_wdata_val=0;
    reg [31:0] spi_wdata=0;
    wire spi_busy;

    // from mmc_mailbox.v:
    // Mailbox pseudo-SPI protocol
    // 16-bit SPI word semantics:
    //   0 0 0 1 a a a a d d d d d d d d  ->  set MAC/IP config[a] = D
    //   0 0 1 0 0 0 0 0 x x x x x x x V  ->  set enable_rx to V
    //   0 0 1 0 0 0 1 0 x d d d d d d d  ->  set 7-bit mailbox page selector
    //   0 0 1 1 a a a a d d d d d d d d  ->  set UDP port config[a] = D
    //   0 1 0 0 a a a a d d d d d d d d  ->  mailbox read
    //   0 1 0 1 a a a a d d d d d d d d  ->  mailbox write
    task mmc_spi_write_task (
        input [3:0] mode,
        input [3:0] addr,
        input [7:0] data
    );
        begin
            wait (~spi_busy);
            @ (negedge lb_clk);
            spi_wdata_val = 1'b1;
            spi_wdata = {16'h0, mode, addr, data};
            @ (negedge lb_clk);
            spi_wdata_val = 1'b0;
            wait (~spi_busy);
        end
    endtask

    wire FPGA_CSB, FPGA_SCK, FPGA_POCI, FPGA_PICO;
    // ---------------------
    // SPI master (MMC)
    // ---------------------

    spi_engine spi_engine_i (
        .clk                (lb_clk),
        .reset              (1'b0),
        .wdata_val          (spi_wdata_val),
        .wdata              (spi_wdata),
        .busy               (spi_busy),
        // derived from mmc_mailbox_tb.v
        .cfg_sckhalfperiod  (8'd10),
        .cfg_scklen         (8'd16),
        .cfg_cpol           (1'b0),
        .cfg_cpha           (1'b1),
        .cfg_lsb            (1'b0),

        .cs                 (FPGA_CSB),
        .sck                (FPGA_SCK),
        .copi               (FPGA_PICO),
        .cipo               (FPGA_POCI)
    );

    // ---------------------
    // DUT
    // ---------------------

    localparam FCNT_WIDTH = 8;
    // localbus.vh's strobes as the BSP's segment request (compiled -g2012,
    // after localbus_pkg.sv)
    localbus_pkg::lb_req_t lb_req;
    assign lb_req.write   = lb_write;
    assign lb_req.read    = lb_read;
    assign lb_req.rvalid  = lb_rvalid;
    assign lb_req.prefill = 1'b0;
    assign lb_req.addr    = lb_addr;
    assign lb_req.wdata   = lb_wdata;
    // the CPU's UART bytes (system.sv), with the SoC's reset
    reg boot_log_reset=1, boot_log_valid=0;
    reg [7:0] boot_log_data=0;
    // the console's input line, received as the CPU's UART does (uart_rx.v)
    localparam [15:0] PRESCALE = 2;  // 16 clocks per bit
    wire console_txd, con_valid;
    wire [7:0] con_data;
    reg [7:0] con_got [0:4095];
    integer con_n=0;
    uart_rx #(.DATA_WIDTH(8)) con_rx (
        .clk(lb_clk), .rst(1'b0), .output_axis_tdata(con_data), .output_axis_tvalid(con_valid),
        .input_axis_tready(1'b1), .rxd(console_txd), .busy(), .overrun_error(), .frame_error(),
        .prescale(PRESCALE)
    );
    always @(posedge lb_clk) if (con_valid) begin con_got[con_n] <= con_data; con_n <= con_n + 1; end
    marble_bsp #(
        .CONSOLE_PRESCALE   (PRESCALE),
        .GT_TYPE            ("GT_SIM"),
        .LB_READ_DELAY      (LB_READ_DELAY),
        .FCNT_WIDTH         (FCNT_WIDTH)
    ) dut (
        // Ignore Ethernet / Packet Badger for now
        .gmii_tx_clk    (1'b0),
        .gmii_rx_clk    (1'b0),
        .gmii_rxd       (8'h0),
        .gmii_rx_dv     (1'b0),
        .gmii_rx_er     (1'b0),

        .FPGA_SCK       (FPGA_SCK),
        .FPGA_CSB       (FPGA_CSB),
        .FPGA_PICO      (FPGA_PICO),
        .FPGA_POCI      (FPGA_POCI),

        .BOOT_MISO      (1'b0),

        .clk_locked     (1'b1),
        .m_lb_rdata     (32'h0),
        .dsp_clk        (dsp_clk),
        .clk_200        (clk_200),

        .lb_clk         (lb_clk),
        .lb_req         (lb_req),
        .lb_rdata       (lb_rdata),

        .gt_refclk_p   (gt_clk),
        .gt_refclk_n   (gt_clk),
        .evr_gt_rxp    (1'b0),
        .evr_gt_rxn    (1'b0),

        .boot_log_reset (boot_log_reset),
        .boot_log_valid (boot_log_valid),
        .boot_log_data  (boot_log_data),
        .console_txd    (console_txd)
    );

    localparam [24:0] SPI_MBOX_BASE=24'h41_000;
    localparam [24:0] BOOT_LOG_BUF=24'h44_000;  // gen_regmap.py leaves out the arrays
    localparam BOOT_LOG_N = 4096;
    localparam [24:0] CONSOLE_OUT_BUF=24'h45_000;
    localparam CONSOLE_FIFO_N = 2048;
    integer n0, bad;
    reg [31:0] out0;

    integer ix;
    // the bytes written: ix*7+3 for the first BOOT_LOG_N, then 8'hee
    function [7:0] boot_byte(input integer i);
        boot_byte = i < BOOT_LOG_N ? i*7+3 : 8'hee;
    endfunction
    task boot_log_send(input [7:0] b);
        begin
            @(posedge lb_clk) begin boot_log_valid <= 1; boot_log_data <= b; end
            @(posedge lb_clk) boot_log_valid <= 0;
        end
    endtask
    task boot_log_check(input [23:0] addr, input [31:0] want, input [8*24:1] what);
        begin
            lb_read_task(addr, rdata);
            fault = rdata != want;
            $display("Time: %g ns: %0s = %5d, expect = %5d, %s",
                $time, what, rdata, want, fault ? "FAIL":" OK");
            fail |= fault;
        end
    endtask
    localparam [3:0]
        MBOX_CONFIG_S = 4'h1,
        MBOX_CONFIG_P = 4'h3,
        MBOX_CONFIG_R = 4'h4,
        MBOX_CONFIG_W = 4'h5;

    // Main procedure
    reg [31:0] rdata=0;
    reg fault, fail=0;
    reg [3:0] test_addr = 8'h2;
    reg [7:0] test_byte = 8'h15;
    // #define GT_FCNT_EXP (EVR_GT_REF_FREQ_MHZ) * (1<<GT_FCNT_WIDTH) / 125
    reg [31:0] freq_cnt_expect = 2**FCNT_WIDTH * LB_CLK_CYCLE / GT_REF_CLK_CYCLE;

    initial begin
        repeat (100) @ (posedge lb_clk);
        $display("---- Check MBOX SPI write / localbus read ----");
        // write through SPI
        mmc_spi_write_task(MBOX_CONFIG_S, 4'h7, 8'h1);
        mmc_spi_write_task(MBOX_CONFIG_W, test_addr, test_byte);
        // read through localbus
        lb_read_task(SPI_MBOX_BASE + test_addr, rdata);
        fault = rdata != test_byte;
        $display("Time: %g ns: rdata = %5d, expect = %5d, %s",
            $time, rdata, test_byte, fault ? "FAIL":" OK");
        fail |= fault;

        test_byte = 8'h30;
        // write/read through localbus to mailbox
        $display("---- Check MBOX localbus write/read ----");
        lb_write_task(SPI_MBOX_BASE + test_addr, test_byte);
        lb_read_task(SPI_MBOX_BASE + test_addr, rdata);
        fault = rdata != test_byte;
        $display("Time: %g ns: rdata = %5d, expect = %5d, %s",
            $time, rdata, test_byte, fault ? "FAIL":" OK");
        fail |= fault;

        // read only register through localbus
        // this is the frequency counter for GT reference frequency
        $display("---- Check GT_REFCLK Frequency ----");
        #(LB_CLK_CYCLE * (1 << FCNT_WIDTH));
        lb_read_task(GT_REFCLK_FREQUENCY, rdata);
        fault = rdata > freq_cnt_expect + 1 || rdata < freq_cnt_expect - 1;
        $display("Time: %g ns: rdata = %5d, expect = %5d, %s",
            $time, rdata, freq_cnt_expect, fault ? "FAIL":" OK");
        fail |= fault;

        // the first BOOT_LOG_N bytes since the SoC's reset are kept, later
        // ones dropped and counted; a reset or restart_boot_log starts again
        $display("---- Check the boot log ----");
        @(posedge lb_clk) boot_log_reset <= 0;
        for (ix = 0; ix < BOOT_LOG_N + 4; ix = ix + 1) boot_log_send(boot_byte(ix));
        boot_log_check(BOOT_LOG_COUNT, BOOT_LOG_N + 4, "boot_log_count");
        for (ix = 0; ix < 4; ix = ix + 1) boot_log_check(BOOT_LOG_BUF + ix, boot_byte(ix), "boot_log_buf[first]");
        boot_log_check(BOOT_LOG_BUF + BOOT_LOG_N - 1, boot_byte(BOOT_LOG_N - 1), "boot_log_buf[last]");
        @(posedge lb_clk) boot_log_reset <= 1;
        @(posedge lb_clk) boot_log_reset <= 0;
        boot_log_check(BOOT_LOG_COUNT, 0, "boot_log_count, reset");
        boot_log_send(8'h5a);
        boot_log_check(BOOT_LOG_COUNT, 1, "boot_log_count");
        boot_log_check(BOOT_LOG_BUF, 8'h5a, "boot_log_buf[0]");
        // the firmware's restart, as the start of main() writes it
        boot_log_send(8'h11);
        lb_write_task(RESTART_BOOT_LOG, 1);
        boot_log_send(8'h22);  // dropped while the restart is held
        lb_write_task(RESTART_BOOT_LOG, 0);
        boot_log_check(BOOT_LOG_COUNT, 0, "boot_log_count, restart");
        boot_log_send(8'h33);
        boot_log_check(BOOT_LOG_COUNT, 1, "boot_log_count");
        boot_log_check(BOOT_LOG_BUF, 8'h33, "boot_log_buf[0]");

        // the console's output: every byte so far, also those the boot log
        // dropped, across the wrap and the resets (4100 + 5a + 11 22 33)
        $display("---- Check the console over LEEP ----");
        out0 = BOOT_LOG_N + 4 + 4;
        boot_log_check(CONSOLE_OUT_COUNT, out0, "console_out_count");
        boot_log_check(CONSOLE_OUT_BUF + BOOT_LOG_N - 1, boot_byte(BOOT_LOG_N - 1), "console_out_buf[last]");
        boot_log_check(CONSOLE_OUT_BUF + 3, 8'hee, "console_out_buf[3]");
        boot_log_check(CONSOLE_OUT_BUF + 4, 8'h5a, "console_out_buf[4]");
        boot_log_check(CONSOLE_OUT_BUF + 7, 8'h33, "console_out_buf[7]");
        boot_log_check(CONSOLE_OUT_BUF + 8, boot_byte(8), "console_out_buf[8]");
        // the input: in order; a repeated packet and a wrong number do nothing
        lb_write_task(CONSOLE_IN, 16'h00_3f);
        lb_write_task(CONSOLE_IN, 16'h01_6d);
        lb_write_task(CONSOLE_IN, 16'h00_3f);
        lb_write_task(CONSOLE_IN, 16'h01_6d);
        lb_write_task(CONSOLE_IN, 16'h07_55);
        boot_log_check(CONSOLE_IN_COUNT, 2, "console_in_count");
        repeat (16 * 10 * 4) @(posedge lb_clk);
        fault = con_n != 2 || con_got[0] != 8'h3f || con_got[1] != 8'h6d;
        $display("console bytes received: %0d, %h %h, %s", con_n, con_got[0], con_got[1], fault ? "FAIL":" OK");
        fail |= fault;
        // held in reset: the FIFO fills, more bytes are refused, and all of
        // them come out after the reset
        @(posedge lb_clk) boot_log_reset <= 1;
        n0 = con_n;
        for (ix = 0; ix < CONSOLE_FIFO_N + 3; ix = ix + 1) begin
            test_byte = ix * 5 + 1;
            lb_write_task(CONSOLE_IN, {16'h0, 8'(ix + 2), test_byte});
        end
        boot_log_check(CONSOLE_IN_COUNT, 2 + CONSOLE_FIFO_N, "console_in_count, full");
        fault = con_n != n0;
        $display("console line quiet in reset: %s", fault ? "FAIL":" OK");
        fail |= fault;
        @(posedge lb_clk) boot_log_reset <= 0;
        repeat (16 * 11 * CONSOLE_FIFO_N + 1000) @(posedge lb_clk);
        bad = 0;
        for (ix = 0; ix < CONSOLE_FIFO_N; ix = ix + 1) begin
            test_byte = ix * 5 + 1;
            if (con_got[n0 + ix] !== test_byte) bad = bad + 1;
        end
        fault = bad != 0 || con_n != n0 + CONSOLE_FIFO_N;
        $display("console bytes after the reset: %0d, %0d wrong, %s", con_n - n0, bad, fault ? "FAIL":" OK");
        fail |= fault;

        repeat (100) @ (posedge lb_clk);
        $display("---- Check EVR soft reset logic ----");
        lb_write_task(GT_SOFT_RESET, 1);
        lb_write_task(GT_SOFT_RESET, 0);
        lb_read_task(GT_RX_ALIGNED, rdata);
        while (!lb_rdata[0]) begin
            lb_read_task(GT_RX_ALIGNED, rdata);
        end
        $display("Time: %g ns: evr_gt clock aligned.", $time);
        if (!fail) begin $display("PASS"); $finish(); end
        else $stop();
    end

   initial begin
        if ($test$plusargs("vcd")) begin
            $dumpfile("marble_bsp.vcd");
            $dumpvars(5, marble_bsp_tb);
        end
        #((3 * BOOT_LOG_N + 8000) * LB_CLK_CYCLE);  // the boot log test: about 2 * BOOT_LOG_N + 1000
        #((CONSOLE_FIFO_N * (16 * 11 + 20) + 10000) * LB_CLK_CYCLE);  // the console test
        #(LB_CLK_CYCLE * (1 << FCNT_WIDTH));
        $display("Time: %g ns: Simulation timed-out.", $time);
        $display("FAIL");
        $stop();
   end

endmodule
