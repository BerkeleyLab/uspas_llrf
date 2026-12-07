`timescale 1ns / 1ns

module system #(
    parameter SYSTEM_HEX_PATH="system32.hex",
    parameter LB_READ_DELAY = 3
) (
    input           clk,
    input           cpu_reset,

    inout           I2C_SCL,
    inout           I2C_SDA,
    output          I2C_RST,

    output          uart_tx,
    input           uart_rx,

    output          trap,

    // localbus (localbus_pkg.sv), the whole bus: from the network master
    // (badger), merged with the CPU's bridge onto lb_merge_req
    input  wire localbus_pkg::lb_bus_req_t lb_req,
    output [31:0]       lb_rdata,
    output localbus_pkg::lb_bus_req_t lb_merge_req,
    input  [31:0]       lb_merge_rdata,

    output              rst,
    // each byte the CPU writes to UART0, as it goes out (one clk strobe per
    // byte): the boot log that marble_bsp keeps for LEEP
    output reg          boot_log_valid,
    output reg [7:0]    boot_log_data,
    output [68:0]       mem_packed_fwd,
    input  [32:0]       mem_packed_ret,

    // Expansion port for design peripherals instantiated outside system
    // (designs/<design>/marble/design_mid.vh). Tie ext_mem_packed_ret and ext_irq to 0
    // when unused.
    output [68:0]       ext_mem_packed_fwd,
    input  [32:0]       ext_mem_packed_ret,
    input  [3:0]        ext_irq             // to irqFlags[7:4]
);

// --------------------------------------------------------------
//  Interrupt mapping
// --------------------------------------------------------------
// IRQ 0 - 15 = level triggered. IRQ 16 - 31 rising edge triggered
localparam IRQ_TIMER0 = 8'h00;
localparam IRQ_EBREAK = 8'h01;
localparam IRQ_BUSERR = 8'h02;
// Triggers when byte received. Cleared when byte read from UART_RX_REG
localparam IRQ_UART0_RX = 8'h03;

// --------------------------------------------------------------
//  Highest byte of the memory address selects peripherals, must match settings.h
// --------------------------------------------------------------
localparam BASE_MEM         = 8'h00;
localparam BASE_GPIO        = 8'h01;
localparam BASE_UART0       = 8'h02;
localparam BASE_LOCALBUS    = 8'h03;
localparam BASE_XADC        = 8'h04;
localparam BASE_FMC         = 8'h05;

// Localbus related

// --------------------------------------------------------------
//  Internal reset generator
// --------------------------------------------------------------
//  keep the cpu in reset for 0xFF cycles after the external reset was released
reg [7:0] cnt = 0;
wire [8:0] cnt_next = cnt+1;
always @(posedge clk) cnt <= (cpu_reset) ? 0 : cnt_next[8] ? 8'hff : cnt_next[7:0];
wire reset = ~cnt_next[8];

// --------------------------------------------------------------
//  Instantiate the packed picorv32 CPU core
// --------------------------------------------------------------
wire [31:0] irqFlags;
wire        mem_la_read;
wire        mem_la_write;
wire [31:0] mem_la_addr;
wire [31:0] mem_la_wdata;
wire [ 3:0] mem_la_wstrb;
wire [68:0] packed_cpu_fwd;
wire [32:0] packed_cpu_ret;

assign irqFlags[2:0] = 0;
assign irqFlags[7:4] = ext_irq;
assign irqFlags[31:8]= 0;

pico_pack cpu_inst (
    .clk           ( clk            ),
    .reset         ( reset          ),
    .trap          ( trap           ),
    .irqFlags      ( irqFlags       ), //Rising edge interrupts
    .mem_la_read   ( mem_la_read    ), //Look ahead mem interface
    .mem_la_write  ( mem_la_write   ),
    .mem_la_addr   ( mem_la_addr    ),
    .mem_la_wdata  ( mem_la_wdata   ),
    .mem_la_wstrb  ( mem_la_wstrb   ),
    .mem_packed_fwd( packed_cpu_fwd ), //CPU > PERIPHERAL
    .mem_packed_ret( packed_cpu_ret )  //CPU < PERIPHERAL
);

// --------------------------------------------------------------
//  32 bit Memory Bus
// --------------------------------------------------------------
wire [32:0] packed_mem_ret;
wire [32:0] packed_gpio_ret;
wire [32:0] packed_URT0_ret;
wire [32:0] packed_lbus_ret;
wire [32:0] packed_xadc_ret;
wire [32:0] packed_fmc_ret;
assign packed_cpu_ret = packed_mem_ret |
                        packed_gpio_ret|
                        packed_URT0_ret|
                        packed_lbus_ret|
                        packed_xadc_ret|
                        packed_fmc_ret |
                        ext_mem_packed_ret;

// --------------------------------------------------------------
//  Instantiate the memory (holds data and program!)
//  Active from mem_addr = 0 ... MEM_SIZE-1
// --------------------------------------------------------------
`ifdef MEMORY_PACK_FAST
memory2_pack #(
    .MEM_INIT      (SYSTEM_HEX_PATH ),
    .BASE_ADDR     (BASE_MEM        )
) mem_inst (
    // Hardware interface
    .clk           (clk             ),
    .reset         (reset           ),
    // Look ahead interface
    .mem_la_read   (mem_la_read     ),
    .mem_la_write  (mem_la_write    ),
    .mem_la_addr   (mem_la_addr     ),
    .mem_la_wdata  (mem_la_wdata    ),
    .mem_la_wstrb  (mem_la_wstrb    ),
    // PicoRV32 packed MEM Bus interface
    .mem_packed_ret(packed_mem_ret  )  //CPU < MEM
);
`else
memory_pack #(
    .MEM_INIT      ( SYSTEM_HEX_PATH ),
    .BASE_ADDR     ( BASE_MEM )
) mem_inst (
    // Hardware interface
    .clk           ( clk            ),
    // PicoRV32 packed MEM Bus interface
    .mem_packed_fwd( packed_cpu_fwd ), //CPU > MEM
    .mem_packed_ret( packed_mem_ret )  //CPU < MEM
);
`endif

// --------------------------------------------------------------
//  GPIO module
// --------------------------------------------------------------
wire [31:0] gpio_z;
gpioz_pack #(
    .BASE_ADDR   ( BASE_GPIO )
) gpio (
    // Hardware interface
    .clk           ( clk            ),
    .reset         ( reset          ),
    // PicoRV32 packed MEM Bus interface
    .mem_packed_fwd( packed_cpu_fwd ), //CPU > GPIO
    .mem_packed_ret( packed_gpio_ret), //CPU < GPIO
    // Hardware interface
    .gpio_z        ( gpio_z         )
);

// --------------------------------------------------------------
//  UART0, prints debugging info to onboard USB serial
// --------------------------------------------------------------
uart_fifo_pack #(
    .DATA_WIDTH  ( 8 ),
    .BASE_ADDR   ( BASE_UART0 )
) uart_inst0 (
    // Hardware interface
    .clk         ( clk       ),
    .rst         ( reset     ),
    .rxd         ( uart_rx   ),
    .txd         ( uart_tx   ),
    .irq_rx_valid( irqFlags[IRQ_UART0_RX] ),
    // PicoRV32 packed MEM Bus interface
    .mem_packed_fwd( packed_cpu_fwd ), //CPU > URT
    .mem_packed_ret( packed_URT0_ret )  //CPU < URT
);

// The bytes the CPU sends to UART0, for the boot log (marble_bsp): a write of
// the low byte of UART_TX_REG (offset 0) completes when the UART takes the
// byte, i.e. on its ready (packed_URT0_ret[32], one cycle: the CPU holds the
// write until it sees ready, and the UART answers only its own addresses).
// A full FIFO stalls the write, so each byte is taken once.
wire [31:0] cpu_wdata = packed_cpu_fwd[68:37];
wire [3:0]  cpu_wstrb = packed_cpu_fwd[36:33];
wire [31:0] cpu_addr  = packed_cpu_fwd[32:1];
wire        cpu_valid = packed_cpu_fwd[0];
initial boot_log_valid = 0;
initial boot_log_data = 0;
always @(posedge clk) begin
    boot_log_valid <= packed_URT0_ret[32] & cpu_valid & cpu_wstrb[0] & (cpu_addr[3:0] == 4'h0);
    boot_log_data <= cpu_wdata[7:0];
end

reg [15:0] vaux_p=16'h0;
wire [15:0] vaux_n = ~vaux_p;
// --------------------------------------------------------------
//  xadc_pack module
// --------------------------------------------------------------
xadc_pack #(
    .SIM_MONITOR_FILE("xadc_sim_data.txt"),
    .BASE_ADDR     (BASE_XADC)
) xadc_i (
    // Hardware interface
    .trigger_in (1'b0),
    .vp_in      (1'b0),
    .vn_in      (1'b0),
    .vaux_p     (vaux_p),
    .vaux_n     (vaux_n),

    // PicoRV32 packed MEM Bus interface
    .clk        (clk),
    .reset      (reset),
    .mem_packed_fwd( packed_cpu_fwd ),
    .mem_packed_ret( packed_xadc_ret)
);

// --------------------------------------------------------------
//  LBL local bus cross bar
// --------------------------------------------------------------
localparam LB_ADW = localbus_pkg::LB_BUS_AW;
wire lb_merge_busy;

// the network master's request, by field
wire              lb_write  = lb_req.write;
wire              lb_read   = lb_req.read;
wire              lb_rvalid = lb_req.rvalid;
wire [LB_ADW-1:0] lb_addr   = lb_req.addr;
wire [31:0]       lb_wdata  = lb_req.wdata;

// the merged request (by field: iverilog, which compiles the SoC
// testbench, has no struct patterns). prefill is the network master's,
// passed through as before.
wire              lb_merge_write, lb_merge_read, lb_merge_rvalid;
wire [LB_ADW-1:0] lb_merge_addr;
wire [31:0]       lb_merge_wdata;
assign lb_merge_req.write   = lb_merge_write;
assign lb_merge_req.read    = lb_merge_read;
assign lb_merge_req.rvalid  = lb_merge_rvalid;
assign lb_merge_req.prefill = lb_req.prefill;
assign lb_merge_req.addr    = lb_merge_addr;
assign lb_merge_req.wdata   = lb_merge_wdata;

wire lbo_write, lbo_read;
wire [LB_ADW-1:0] lbo_addr;
wire [31:0] lbo_wdata;
wire [31:0] lbo_rdata;
wire lbo_rvalid;
lb_bridge #(
    .BASE_ADDR     ( BASE_LOCALBUS   ),
    .ADW           ( LB_ADW          ),
    .READ_DELAY    ( LB_READ_DELAY   )
) bridge (
    // PicoRV32 packed MEM Bus interface
    .clk           ( clk         ),
    .mem_packed_fwd( packed_cpu_fwd  ), //DEC > MEM
    .mem_packed_ret( packed_lbus_ret ), //DEC < MEM
    .busy          ( lb_merge_busy   ),
    .lb_write      ( lbo_write       ),
    .lb_read       ( lbo_read        ),
    .lb_addr       ( lbo_addr        ),
    .lb_wdata      ( lbo_wdata       ),
    .lb_rdata      ( lbo_rdata       ),
    .lb_rvalid     ( lbo_rvalid      )
);

lb_merge #(
    .ADW        (LB_ADW),
    .READ_DELAY (LB_READ_DELAY)
) merge (
    .clk        (clk   ),
    .busy       (lb_merge_busy),
    .lb_write_a (lbo_write  ),
    .lb_read_a  (lbo_read   ),
    .lb_wdata_a (lbo_wdata  ),
    .lb_addr_a  (lbo_addr   ),
    .lb_rdata_a (lbo_rdata),
    .lb_rvalid_a(lbo_rvalid  ),

    .lb_write_b (lb_write   ),
    .lb_read_b  (lb_read    ),
    .lb_wdata_b (lb_wdata   ),
    .lb_addr_b  (lb_addr    ),
    .lb_rdata_b (lb_rdata   ),
    .lb_rvalid_b(lb_rvalid  ),

    .lb_merge_write  (lb_merge_write   ),
    .lb_merge_read   (lb_merge_read    ),
    .lb_merge_wdata  (lb_merge_wdata   ),
    .lb_merge_addr   (lb_merge_addr    ),
    .lb_merge_rdata  (lb_merge_rdata   ),
    .lb_merge_rvalid (lb_merge_rvalid  )
);

// --------------------------------------------------------------
//  FMC(s) control
// --------------------------------------------------------------
assign rst = reset;
assign mem_packed_fwd = packed_cpu_fwd;
assign packed_fmc_ret = mem_packed_ret;

// --------------------------------------------------------------
//  Expansion port (design peripherals)
// --------------------------------------------------------------
assign ext_mem_packed_fwd = packed_cpu_fwd;

// --------------------------------------------------------------
//  GPIO control
// --------------------------------------------------------------
/// #define GPIO_PIN_I2C_SDA             0
/// #define GPIO_PIN_I2C_SCL             1
/// #define GPIO_PIN_PCA9548_RST         2
assign I2C_SDA      = gpio_z[0];
assign I2C_SCL      = gpio_z[1];
assign I2C_RST      = gpio_z[2]; // to enable I2C mux, set high
// The chassis I/O (PMODs, trigger pins) is the design's, in
// designs/<design>/marble/design_mid.vh; the GPIO bits above 2 are unused.
endmodule
