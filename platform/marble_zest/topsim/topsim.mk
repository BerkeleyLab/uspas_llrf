# Verilator simulation of the top, and its Yosys CDC check (top_rules.mk;
# after lint/lint.mk, whose LINT_DEFS, LINT_PORTS_ONLY and lint waivers it uses).
TOPSIM_DIR = $(TOP_COMMON_DIR)/topsim
.PHONY: topsim topsim_test topsim_cdc_check

# marble_zest_frame.sv is the top without the Zest and the Xilinx I/O (it
# includes the same marble_zest_mid.vh); topsim.cpp drives the clocks, the
# UART (printed) and Ethernet through badger's ethernet_model.c. With
# TOPSIM_NET=udp (default) udp_tap.c bridges a localhost UDP port to it
# (leep://127.0.0.1:$$TOPSIM_UDP_PORT, default 8030), with TOPSIM_NET=tap a tap
# device (badger/tests/tap-setup.sh; ping 192.168.7.123).
# TOPSIM_TRACE=1 builds with FST tracing (+trace at run time); off by default:
# with it, Verilator 5.052 runs out of memory (over 75 GB) on this design.
TOPSIM_NET  ?= udp
TOPSIM_TRACE ?=
TOPSIM_DEFS  = -DSIMULATE $(sort $(LINT_DEFS))
ETH_TESTS    = $(BADGER_DIR)/tests
TOPSIM_C     = $(TOPSIM_DIR)/topsim.cpp $(ETH_TESTS)/ethernet_model.c $(ETH_TESTS)/crc32.c
TOPSIM_C    += $(if $(filter tap,$(TOPSIM_NET)),$(ETH_TESTS)/tap_alloc.c,$(TOPSIM_DIR)/udp_tap.c)
# the frame, its UART and the XADC model (topsim_models.v), then the blocks
topsim.f: $(TOPSIM_DIR)/marble_zest_frame.sv config_romx.v $(SERIAL_IO_DIR)/simpleuart.v $(TOPSIM_DIR)/topsim_models.v $(BLOCK_F) $(TOP_COMMON_DIR)/merge_src_lists.py
	$(MERGE_F)
# the lint waivers, and the frame's UART (bedrock)
topsim.vlt: $(TARGET)_top_lint.vlt
	{ cat $<; echo 'lint_off -file "$(abspath $(SERIAL_IO_DIR)/simpleuart.v)"'; } > $@
# The SoC's memory image, topsim32.dat (marble_zest_frame.sv), read when the
# simulation starts ($$readmemh), so a new one needs no rebuild; named apart
# from the bitstream's system32.dat, which Vivado finds by name.
# TOPSIM_FW=sim (default): the firmware's SIMULATION build
# (platform/marble_zest/soc/synth/Makefile TOPSIM=1, in its own directory), which reads the
# XADC, initializes the shell and writes system_bist_pass within seconds.
# TOPSIM_FW=full: the bitstream's firmware, whose Marble and Zest init wait
# for devices topsim does not model (over half an hour).
TOPSIM_FW     ?= sim
TOPSIM_SOC_DIR = $(DESIGNS_DIR)/$(DESIGN)/marble/soc_build_topsim
$(TOPSIM_SOC_DIR)/system32.dat: FORCE
	mkdir -p $(TOPSIM_SOC_DIR) && $(MAKE) -C $(TOPSIM_SOC_DIR) -f $(abspath $(SOC_COMMON_DIR)/synth/Makefile) DESIGN=$(SOC_DESIGN) TOPSIM=1 system32.dat
topsim32.dat: $(if $(filter full,$(TOPSIM_FW)),$(SOC_BUILD_DIR),$(TOPSIM_SOC_DIR))/system32.dat FORCE
	cmp -s $< $@ || cp $< $@
Vmarble_zest_frame: topsim.f topsim.vlt $(TOPSIM_C) FORCE
	$(LINT_VERILATOR) --cc --exe --build -j 0 $(if $(TOPSIM_TRACE),--trace-fst) --timing -O3 -Wno-fatal -Wno-TIMESCALEMOD \
		--top-module marble_zest_frame $(TOPSIM_DEFS) -CFLAGS "-I$(ETH_TESTS) -Wno-logical-op" -LDFLAGS -pthread \
		topsim.vlt -f topsim.f $(abspath $(TOPSIM_C))
	cp obj_dir/$@ $@

#: build the Verilator simulation of the top (Vmarble_zest_frame; run it
#: from this directory; with TOPSIM_TRACE=1, +trace writes topsim.vcd)
topsim: Vmarble_zest_frame topsim32.dat

# cdc_snitch over the whole simulated top (make topsim_cdc.txt; bedrock's
# %_cdc.txt rule), so it sees the crossings between blocks as well as inside
# them. Yosys reads the Verilog sources of topsim.f; sv2v converts its SV
# sources first, as for the shell's own check (designs/rules.mk). The
# synthesis defines (no SIMULATE: Yosys does not read the simulation code).
# zest.v (LINT_PORTS_ONLY) is not in the frame, and Yosys cannot parse it.
# -defer and an explicit top: elaborate only the frame's tree, with the
# parameters it uses (the defaults of evr_wrapper, not in the frame, would
# need the GT IP); the hierarchy check still wants half_filt and sat_add in
# generate branches not taken (as SHELL_EXTRA_V in designs/rules.mk).
SV2V    ?= sv2v
CDC_DEFS = $(sort $(LINT_DEFS))
CDC_EXTRA_V = $(addprefix $(BEDROCK_DIR)/dsp/, half_filt.v sat_add.v)
topsim_sv2v.v: topsim.f
	$(SV2V) $(CDC_DEFS) $$(sed -n 's/^+incdir+/-I/p' $< | tr '\n' ' ') $$(grep '\.sv$$' $<) > $@
# Yosys also elaborates memory_pack with its default image, system32.hex
system32.hex: topsim32.dat
	cp $< $@
topsim_yosys.json: topsim.f topsim_sv2v.v system32.hex $(CDC_EXTRA_V) $(BUILD_DIR)/cdc_snitch_proc.ys
	$(YOSYS) --version
	$(YOSYS) $(YOSYS_QUIET) -p "read_verilog -defer $(YOSYS_JSON_OPTION) $(CDC_DEFS) $$(sed -n 's/^+incdir+/-I/p' $< | tr '\n' ' ') \
		topsim_sv2v.v $$(grep '\.v$$' $< | grep -vxF $(LINT_PORTS_ONLY) | tr '\n' ' ') $(CDC_EXTRA_V); \
		hierarchy -top marble_zest_frame; script $(BUILD_DIR)/cdc_snitch_proc.ys; write_json $@"

#: the top-level Yosys CDC check against its waivers (topsim_cdc_waivers.txt):
#: fails on a BAD crossing no waiver covers. cdc_snitch exits non-zero on any
#: BAD, so its status is ignored and yosys_cdc_check.py decides.
topsim_cdc_check: topsim_yosys.json
	-$(PYTHON) $(BUILD_DIR)/cdc_snitch.py $< -o topsim_cdc.txt
	$(PYTHON) $(TOPSIM_DIR)/yosys_cdc_check.py topsim_cdc.txt $(TOPSIM_DIR)/topsim_cdc_waivers.txt

#: boot the simulated top and check it over LEEP (topsim_test.py)
topsim_test: topsim $(TARGET).json
	$(PYTHON) $(TOPSIM_DIR)/topsim_test.py -m $(TARGET).json -j $(IP_JSON) \
		--init-regs $(DESIGNS_DIR)/$(DESIGN)/llrf_shell_init_regs.json

CLEAN += Vmarble_zest_frame topsim32.dat system32.hex topsim.f topsim.vlt
CLEAN += topsim_cdc.txt topsim_yosys.json topsim_sv2v.v topsim_console.log
CLEAN_DIRS += obj_dir $(TOPSIM_SOC_DIR)
