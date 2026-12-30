# Programming a Marble and checking it (top_rules.mk).
.PHONY: system_config system_test system_console_test console

# boards with a hex serial number: give IP_ADDRESS on the command line
IP_ADDRESS = 192.168.19.$(MARBLE_SERIAL)

system_config:
	@echo "Using Marble with serial number $(MARBLE_SERIAL)"
	openocd \
	-c "adapter serial $(MARBLE_SN);" \
	-f $(TOP)uspas_llrf/tools/marble.cfg \
	-c "init; xc7_program xc7.tap; pld load 0 $(BITSTREAM); exit"

#: SoC console on the Marble's USB UART (see platform/marble_zest/soc/synth/Makefile)
console:
	$(SOC_MAKE) console

#: the board answers, runs this commit (gitid) and passed its boot self-test
#: (system_bist_pass); each check retries up to SYSTEM_TEST_TIMEOUT seconds,
#: so it can follow system_config at once (uspas_llrf/tools/system_test.py)
SYSTEM_TEST_TIMEOUT ?= 60
system_test:
	$(PYTHON) -m uspas_llrf.tools.system_test $(IP_ADDRESS) --git-id $(GIT_ID) --timeout $(SYSTEM_TEST_TIMEOUT)

#: post-boot firmware check: the console must answer '?' with this commit's
#: GIT_REV_ID (needs a UART0 interrupt and the main loop running)
#: override where udev links are missing, e.g. in a CI container
CONSOLE_PORT ?= /dev/serial/by-id/usb-LBNL_Marble_$(MARBLE_SN)-if02-port0
system_console_test:
	$(PYTHON) -m uspas_llrf.tools.marble_console $(CONSOLE_PORT) --git-id $(GIT_32BIT_ID)

