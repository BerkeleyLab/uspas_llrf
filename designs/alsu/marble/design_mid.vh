// ALSU board IO, included at the end of marble_zest_mid.vh (the chassis I/O,
// designs/README.md). The Modbus UART uses the SoC expansion port
// (DESIGN_SOC_EXPANSION in designs/alsu/marble/Makefile).

// no external trigger pin: the EVR times ALSU
assign ext_trigger = 1'b0;

// The shell's design I/O (designs/alsu/design_pkg.sv): the FO board's
// permits on PMOD2 and the ARC detectors on PMOD1
assign design_in = '{drive_permit: PMOD2[7], slow_permit: PMOD2[6], arc_permit: PMOD1[6:4]};

// PMOD1: ARC detectors
assign PMOD1[2:0] = design_out.arc_test;
assign PMOD1[3]   = design_out.arc_reset;

// PMOD2: FO board (the fast permit to RF drive control and to the PLC)
assign PMOD2[3] = design_out.fast_permit;
assign PMOD2[2] = design_out.fast_permit;
assign PMOD2[1] = design_out.drive_enable[0];  // to the EVG
assign PMOD2[0] = design_out.hpa_permit;

// --------------------------------------------------------------
//  UART1 on the SoC expansion port, does Modbus-RTU over RS485 on
//  ZEST_PMOD1[3:0] (system port PMOD2). Firmware: designs/alsu/marble/soc/.
// --------------------------------------------------------------
wire rs485_irq_rx;
rs485_uart #(
    .BASE_ADDR   (8'h06)   // BASE_UART1 in designs/alsu/marble/soc/settings_design.h
) uart_inst1 (
    .clk         (clk),
    .rst         (rst),
    .M_RXD       (ZEST_PMOD1[2]),
    .M_TXD       (ZEST_PMOD1[1]),
    .M_RE_N      (ZEST_PMOD1[0]),
    .M_DE        (ZEST_PMOD1[3]),
    .irq_rx_valid(rs485_irq_rx),
    .mem_packed_fwd(ext_mem_packed_fwd),
    .mem_packed_ret(ext_mem_packed_ret)
);
assign ext_irq = {3'b0, rs485_irq_rx};  // irqFlags[4] = IRQ_UART1_RX
