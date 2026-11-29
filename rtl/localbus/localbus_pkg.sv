`default_nettype none

// Localbus request types (plan 14c): what a master drives. lb_clk and the
// read data (LB_DW bits) are separate ports; a slave's port is
// `input wire lb_req_t`, a master's `output lb_req_t`. Packed, so a request
// is the old strobes concatenated in field order (MSB first).
//
//   lb_bus_req_t  the whole bus, LB_BUS_AW address bits: badger to the SoC,
//                 and the SoC's merged bus to the top's segment decode
//   lb_req_t      one segment, LB_ADW address bits (lb_addr[17:0]): the top
//                 builds one per block from the segment's strobes
package localbus_pkg;
    localparam int LB_DW = 32;
    localparam int LB_BUS_AW = 22;  // 4 segment bits above the segment address
    localparam int LB_ADW = 18;

    typedef struct packed {
        logic                 write;
        logic                 read;
        logic                 rvalid;   // the read data is sampled (READ_DELAY after read)
        logic                 prefill;  // badger's mem_gateway control_prefill
        logic [LB_BUS_AW-1:0] addr;
        logic [LB_DW-1:0]     wdata;
    } lb_bus_req_t;

    typedef struct packed {
        logic              write;
        logic              read;
        logic              rvalid;
        logic              prefill;
        logic [LB_ADW-1:0] addr;
        logic [LB_DW-1:0]  wdata;
    } lb_req_t;
endpackage

`default_nettype wire
