# The teaching examples (USPAS): each directory is a cocotb simulation
TARGETS := all clean
SUBDIRS := llrf_loop bpm

$(TARGETS): $(SUBDIRS)
$(SUBDIRS):
	$(MAKE) -C $@ $(MAKECMDGOALS)

.PHONY: $(TARGETS) $(SUBDIRS)
