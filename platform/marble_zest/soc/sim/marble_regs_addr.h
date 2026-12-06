// Generated from marble_bsp.json by localbus_address_map.py; do not edit.
#ifndef _MARBLE_REGS_ADDR_H_
#define _MARBLE_REGS_ADDR_H_

#define GT_RX_SLIDE_REQ                          0x40000  // rw, 1-bit
#define GT_SOFT_RESET                            0x40001  // rw, 1-bit
#define MARBLE_MBOX_BUF                          0x41000  // r, 8-bit
#define MAC_STATUS_R                             0x42001  // r, 8-bit
#define GT_RX_CLK_FREQUENCY                      0x42002  // r, 28-bit
#define GT_REFCLK_FREQUENCY                      0x42003  // r, 28-bit
#define GT_RX_RESETDONE                          0x42004  // r, 1-bit
#define GT_RX_ALIGNED                            0x42005  // r, 32-bit
#define EVR_DSP_PHSDIFF                          0x42006  // r, 13-bit
#define GT_RX_RESET_CNT                          0x42007  // r, 32-bit
#define BSP_INFO_BUF                             0x43000  // r, 8-bit

#endif // _MARBLE_REGS_ADDR_H_
