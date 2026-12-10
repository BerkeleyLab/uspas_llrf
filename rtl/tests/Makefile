TARGETS := all clean
SUBDIRS := ddc dds sin_dds duc pi_scalar pulse_gen loop_ctrl rx_chain cic_waves
SUBDIRS += axis_averager axis_interpolator axil_lb_bridge llrf_core_ip

$(TARGETS): $(SUBDIRS)
$(SUBDIRS):
	$(MAKE) -C $@ $(MAKECMDGOALS)

.PHONY: $(TARGETS) $(SUBDIRS)