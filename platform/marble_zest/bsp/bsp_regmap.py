"""marble_bsp register map (platform/marble_zest/bsp/marble_bsp.sv, localbus segment 1):
rw registers, status words and readback windows, declared with the classes
of uspas_llrf_core/regdecl.py like the shell's (uspas_llrf_core/regmap.py); replaces
newad. Writes marble_bsp_regs.v (plain Verilog: the rw registers with their
readback mirror, the status bank and the readback mux) and marble_bsp.json
(the leep entries).

Standard library only, with regdecl.py found through PYTHONPATH (the build
sets it to uspas_llrf/), so the build does not import the uspas_llrf package.
"""
import argparse
import json
import os

from regdecl import LB_HI, Block, Reg, RegMap, Status, allocate, check, ext32

BSP_BASE = 0x40000   # localbus segment 1: lb_addr[21:18] == 1; lb_addr is the 18-bit offset


# write-only word decoded in marble_bsp.sv: a byte to the CPU's console in
# [7:0], the low byte of console_in_count in [15:8]
CONSOLE_IN = 0x6000


def bsp_map():
    """Register map of marble_bsp. Everything is in lb_clk, so one 'lb' domain."""
    # restart_boot_log (written 1 then 0 by the firmware at the start of
    # main(), so the bootloader's output is dropped) sorts after the gt_
    # registers, so their addresses do not move
    regs = [Reg('gt_soft_reset', domain='lb'), Reg('gt_rx_slide_req', domain='lb'),
            Reg('restart_boot_log', domain='lb')]
    # bank at offset 0x2000, written by marble_bsp.sv (mac_status is aliased
    # mac_status_r in the JSON, as it was); gt_rx_aligned keeps the JSON width
    # of 32 bits that the old scan of the Verilog gave it, for compatibility
    status = [Status('mac_status_r', 8, 0x2001),
              Status('gt_rx_clk_frequency', 28, 0x2002),
              Status('gt_refclk_frequency', 28, 0x2003),
              Status('gt_rx_resetdone', 1, 0x2004),
              Status('gt_rx_aligned', 32, 0x2005),
              Status('evr_dsp_phsdiff', 13, 0x2006, signed=True),
              Status('gt_rx_reset_cnt', 32, 0x2007),
              Status('boot_log_count', 32, 0x2008),  # bytes the CPU sent to its UART since reset
              Status('console_out_count', 32, 0x2009),  # the same since the FPGA load; wraps
              Status('console_in_count', 32, 0x200a)]  # bytes taken from console_in since the FPGA load; wraps
    # the mailbox, the housekeeping buffer, the boot log (the first 4k
    # bytes of boot_log_count) and the console's output (the last 4k bytes of
    # console_out_count), wired in marble_bsp.sv
    blocks = [Block('marble_mbox_buf', 0x1000, 11, 8, 'rd_marble_mbox_buf'),
              Block('bsp_info_buf', 0x3000, 12, 8, 'rd_bsp_info_buf'),
              Block('boot_log_buf', 0x4000, 12, 8, 'rd_boot_log_buf'),
              Block('console_out_buf', 0x5000, 12, 8, 'rd_console_out_buf')]
    check(regs)
    return RegMap(regs, status, blocks, [])


def bsp_json(m):
    """marble_bsp.json: the leep entries, at BSP_BASE plus the offsets. Only the
    registers have a (empty) description, as in the newad version."""
    addr, _, _ = allocate(m.regs, 0)
    j = {r.name: {'access': 'rw', 'addr_width': 0, 'base_addr': BSP_BASE + addr[r.name],
                  'data_width': r.width, 'description': r.description, 'sign': 'unsigned'} for r in m.regs}
    for st in m.status:
        j[st.name] = {'access': 'r', 'addr_width': 0, 'base_addr': BSP_BASE + st.addr,
                      'data_width': st.width, 'sign': 'signed' if st.signed else 'unsigned'}
    for b in m.blocks:
        j[b.name] = {'access': 'r', 'addr_width': b.aw, 'base_addr': BSP_BASE + b.base,
                     'data_width': b.width, 'sign': 'signed' if b.signed else 'unsigned'}
    j['console_in'] = {'access': 'w', 'addr_width': 0, 'base_addr': BSP_BASE + CONSOLE_IN,
                       'data_width': 16, 'sign': 'unsigned'}
    return j


def bsp_regs_v(m, source):
    """marble_bsp_regs.v (plain Verilog, no sv2v): the rw registers with their
    readback mirror, the status bank and the readback mux, all in lb_clk.
    Window data of the blocks come in as rd_<name> ports; the mailbox window
    is read through the unregistered bypass in marble_bsp.sv, so its port is
    tied low there."""
    addr, _, mirror_aw = allocate(m.regs, 0)
    banks = sorted({st.addr >> 4 for st in m.status})
    win = [(f'status_bank_{b:x}', b << 4, 4, f'status_bank_{b:x}') for b in banks]
    win += [('mirror', 0, mirror_aw, 'mirror_out')]
    win += [(b.name, b.base, b.aw, b.port) for b in m.blocks]
    spans = sorted((base, base + (1 << aw), name) for name, base, aw, _ in win)
    for (_, end, a), (start, _, b) in zip(spans, spans[1:]):
        assert end <= start, f"readback windows {a} and {b} overlap"
    io = ["    input lb_clk,", f"    input [{LB_HI}:0] lb_addr,", "    input lb_write,", "    input lb_read,",
          "    input [31:0] lb_wdata,", "    output [31:0] lb_rdata,"]
    io += [f"    output [{r.width - 1}:0] {r.name}," for r in m.regs]
    io += [f"    input {'signed ' if st.signed else ''}[{st.width - 1}:0] {st.name}," for st in m.status]
    io += [f"    input [31:0] {b.port}," for b in m.blocks]
    io[-1] = io[-1].rstrip(',')
    out = [f"// Generated by platform/marble_zest/bsp/bsp_regmap.py from {source}; do not edit.\n",
           "// rw registers (with the readback mirror), the status bank and the readback mux.\n",
           "module marble_bsp_regs (\n", "\n".join(io), "\n);\n\n", "wire [31:0] lb_data = lb_wdata;\n"]
    for r in m.regs:
        hit = f"(lb_addr[{LB_HI}:0] == {LB_HI + 1}'h{addr[r.name]:x})"
        out.append(f"wire we_{r.name} = lb_write & {hit};\n"
                   f"reg [{r.width - 1}:0] {r.name}_q = 0;\n"
                   f"always @(posedge lb_clk) if (we_{r.name}) {r.name}_q <= lb_data[{r.width - 1}:0];\n"
                   f"assign {r.name} = {r.name}_q;\n")
    out.append(f"\n// readback mirror of the rw registers\nwire [31:0] mirror_out;\n"
               f"wire mirror_write = lb_write & (lb_addr[{LB_HI}:{mirror_aw}] == 0);\n"
               f"dpram #(.aw({mirror_aw}), .dw(32)) mirror (\n"
               f"    .clka(lb_clk), .addra(lb_addr[{mirror_aw - 1}:0]), .dina(lb_data), .wena(mirror_write), .douta(),\n"
               f"    .clkb(lb_clk), .addrb(lb_addr[{mirror_aw - 1}:0]), .doutb(mirror_out));\n")
    for bank in banks:
        cases = "".join(f"        4'h{st.addr & 15:x}: status_bank_{bank:x} <= {ext32(st.name, st.width, st.signed)};\n"
                        for st in m.status if st.addr >> 4 == bank)
        out.append(f"\nreg [31:0] status_bank_{bank:x} = 0;\n"
                   f"always @(posedge lb_clk) if (lb_read) begin\n    case (lb_addr[3:0])\n{cases}"
                   f"        default: status_bank_{bank:x} <= 32'hdeadface;\n    endcase\nend\n")
    # same as rtl/localbus/lb_rd_mux.sv, in Verilog: the address is registered with
    # lb_read and the data one read cycle later; nothing hit reads 32'hfaceface
    hits = "".join(f"    if ((lb_addr_d1 >> {aw}) == (18'h{base:05x} >> {aw})) lb_rdata_r <= {expr};  // {name}\n"
                   for name, base, aw, expr in win)
    out.append(f"\n// readback over the windows (rtl/localbus/lb_rd_mux.sv, in Verilog)\n"
               f"reg [{LB_HI}:0] lb_addr_d1 = 0;\nreg [31:0] lb_rdata_r = 0;\n"
               f"always @(posedge lb_clk) if (lb_read) begin\n    lb_addr_d1 <= lb_addr;\n"
               f"    lb_rdata_r <= 32'hfaceface;\n{hits}end\n"
               f"assign lb_rdata = lb_rdata_r;\n\nendmodule\n")
    return "".join(out)


def main():
    parser = argparse.ArgumentParser(description=(__doc__ or '').split('\n\n')[0])
    parser.add_argument('-o', '--outdir', required=True, help='output directory')
    args = parser.parse_args()
    os.makedirs(args.outdir, exist_ok=True)
    m = bsp_map()
    with open(os.path.join(args.outdir, 'marble_bsp_regs.v'), 'w') as f:
        f.write(bsp_regs_v(m, 'bsp_map()'))
    with open(os.path.join(args.outdir, 'marble_bsp.json'), 'w') as f:
        json.dump(bsp_json(m), f, sort_keys=True, indent=4, separators=(',', ': '))
        f.write('\n')


if __name__ == '__main__':
    main()
