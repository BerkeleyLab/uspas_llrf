# Waivers for Vivado's CDC report (report_cdc in marble_zest_top.tcl), plan
# step 14e: crossings that are safe by construction, each with the reason.
# report_cdc lists them as waived; what it still reports as Critical needs a
# fix or a waiver here. The patterns are regular expressions on hierarchical
# pin names; a pattern that matches nothing in a design is reported and
# skipped.

proc cdc_pins {re} {
    return [get_pins -quiet -hier -regexp -filter "NAME =~ \"$re\""]
}

proc cdc_waive {ids from_re to_re description} {
    set from [cdc_pins $from_re]
    set to [cdc_pins $to_re]
    if {[llength $from] == 0 || [llength $to] == 0} {
        puts "cdc_waivers.tcl: no match for $ids $from_re -> $to_re, skipped"
        return
    }
    create_waiver -type CDC -id $ids -user uspas_llrf -from $from -to $to \
        -description $description
}

# bedrock dsp/data_xdomain.v (the shell's lb_xdomain and status crossings,
# marble_bsp, the Zest's ISERDES readback): each data bit through one
# ASYNC_REG flop, captured on the handshake flag, which crosses on its own
# two-stage synchronizer; data_latch is stable when the flag arrives, as long
# as clk_out is more than twice the gate rate.
cdc_waive {CDC-1} {.*/data_latch_reg(\[[0-9]+\])?/C} {.*/rtc\[[0-9]+\]/r1_reg/D} \
    {data_xdomain: data_latch is held while its handshake flag crosses (bedrock dsp/data_xdomain.v)}

# bedrock serial_io/EVG_EVR/evr_ts_cdc.v (i_evr_ts_cdc_dsp in timing_core,
# dut in LEMP's timing_core_local): the tick count crosses as a Gray
# code; the seconds are stable between PPS events and taken on the PPS
# toggle, which crosses on two flops (without ASYNC_REG).
cdc_waive {CDC-4} {.*/(i_evr_ts_cdc_dsp|dut)/ts_tgray_reg(\[[0-9]+\])?/C} {.*/(i_evr_ts_cdc_dsp|dut)/usr_tgray_reg(\[[0-9]+\])?/D} \
    {evr_ts_cdc: the tick count crosses Gray-coded (bedrock serial_io/EVG_EVR/evr_ts_cdc.v)}
cdc_waive {CDC-4} {.*/tsSeconds_reg(\[[0-9]+\])?/C} {.*/(i_evr_ts_cdc_dsp|dut)/usr_sec1_reg(\[[0-9]+\])?/D} \
    {evr_ts_cdc: the seconds are stable between PPS events and taken on the PPS toggle}
cdc_waive {CDC-1} {.*/(i_evr_ts_cdc_dsp|dut)/pps_toggle_reg/C} {.*/(i_evr_ts_cdc_dsp|dut)/pps_cap0_reg/D} \
    {evr_ts_cdc: the PPS toggle crosses on two flops, pps_cap0 and pps_cap1}

# bedrock board_support/zest_soc/zest.v: the DAC enable and source select
# bits (sfr_reset, set by firmware at init) gate the DAC data into the ODDRs;
# a change corrupts at most one DAC sample.
cdc_waive {CDC-13} {zest_inst/sfr_reset/sfRegsOut_reg(\[[0-9]+\])?/C} {zest_inst/.*oddr/D[12]} \
    {zest: DAC enable and source select, static settings; a change corrupts at most one DAC sample}

# bedrock soc/picorv32/gateware/wfm_pack.v, the Zest's debug waveform buffer:
# the length and channel are set before a capture and held during it (its
# trigger crosses on flag_xdomain); the buffer is written in dsp_clk and read
# in the CPU's clock after the capture.
cdc_waive {CDC-4} {zest_inst/wfm_i/config_reg_reg(\[[0-9]+\])?/C} {zest_inst/wfm_i/adc_wfm_len_reg(\[[0-9]+\])?/D} \
    {wfm_pack: the length is set before a capture and held during it}
cdc_waive {CDC-13} {zest_inst/wfm_i/config_reg_reg(\[[0-9]+\])?/C} {zest_inst/wfm_i/ram/.*/I} \
    {wfm_pack: the channel is set before a capture and held during it}
cdc_waive {CDC-10} {zest_inst/wfm_i/ram/.*/CLK} {zest_inst/wfm_i/mem_rdata_reg(\[[0-9]+\])?/D} \
    {wfm_pack: dual-clock buffer, read after the capture}

# bedrock soc/picorv32/gateware/awg_pack.v: the length is set before playback
# and held during it (its trigger crosses on flag_xdomain).
cdc_waive {CDC-1} {zest_inst/awg_i/config_reg_reg(\[[0-9]+\])?/C} {zest_inst/awg_i/counting_reg/D} \
    {awg_pack: the length is set before playback and held during it}

# soc/common/system.sv: PMOD0's output enables (trig_out_sel, a GPIO register
# set at boot) reach the trigger-input pin synchronizers through the IOBUFs
# (enable, pad, input buffer); the pins are asynchronous inputs to
# reg_tech_cdc anyway, and the enables are static settings.
cdc_waive {CDC-10} {system_inst/gpio/gpioInst/sfrInst/sfRegsOut_reg(\[[0-9]+\])?/C} {system_inst/trig_pin_sync\[[0-9]+\]\.trigx/r1_reg/D} \
    {system.sv: PMOD0 output enables (static GPIO) reach the pin synchronizers through the IOBUFs; the pins are asynchronous}

# LEMP (designs/lemp, top/lemp): real crossings, waived until plan step 16
# fixes them. The modulator status (top/lemp/design_mid.vh, the AND of two
# dsp_clk registers) goes to pb_debouncer in lb_clk, whose state register
# samples the raw input (pb_debouncer.v: PB_state_r <= PB, not PB_sync_1), and
# back to interlock_mon in dsp_clk through one ASYNC_REG flop (intlk_fault_lr).
# Step 16: PB_state_r from PB_sync_1, the debouncer on clk. timing_core_local's
# evr_ts_valid crosses on one plain flop; step 16: reg_tech_cdc.
cdc_waive {CDC-10} {status_modulator_in_hdmi_reg.*/C} {intlk_w_inst/debouncer_stat_mod/PB_sync_0_reg/D} \
    {LEMP: modulator status into pb_debouncer's synchronizer through an AND; to fix in plan step 16}
cdc_waive {CDC-1} {status_modulator_in_hdmi_reg.*/C} {intlk_w_inst/debouncer_stat_mod/PB_state_r_reg/D} \
    {LEMP: pb_debouncer's state register samples the raw input (PB_state_r <= PB); to fix in plan step 16}
cdc_waive {CDC-1} {intlk_w_inst/debouncer_stat_mod/PB_state_r_reg/C} {intlk_w_inst/intlk/intlk_fault_lr_reg(\[[0-9]+\])?/D} \
    {LEMP: debounced status from lb_clk into interlock_mon on one ASYNC_REG flop; to fix in plan step 16}
cdc_waive {CDC-1} {llrf_inst/timing_evr/tinyEVR/tinyEVRcommon/timestampValid_reg/C} {llrf_inst/timing_evr/evr_ts_valid_reg/D} \
    {LEMP timing_core_local: evr_ts_valid crosses on one plain flop; to fix (reg_tech_cdc) in plan step 16}
