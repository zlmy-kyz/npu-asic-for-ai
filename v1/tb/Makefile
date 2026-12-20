# PE spec v1 testbench (defaults: 2-stage, acc reset). v0: PIPE=1 RESET_MODE=ctrl
# RTL:  make SIM=verilator DUT_TOP=pe
#       make SIM=verilator DUT_TOP=pe_wrap
# GLS:  make GLS=1 NETLIST=path/to/pe_wrap.nl.v [GLS_TOP=pe] [RESET_MODE=acc]
TOPLEVEL_LANG = verilog
DUT_TOP ?= pe
SIM ?= verilator
COCOTB_TOPLEVEL = $(DUT_TOP)
COCOTB_TEST_MODULES = test_pe
RESET_MODE ?= acc
PIPE ?= 2
export DUT_TOP RESET_MODE PIPE
RTL_DIR ?= ../rtl

ifeq ($(GLS),1)
  SIM = icarus
  GLS_TOP ?= pe_wrap
  COCOTB_TOPLEVEL = $(GLS_TOP)
  DUT_TOP = $(GLS_TOP)
  SCLIB = $(PDK_ROOT)/sky130A/libs.ref/sky130_fd_sc_hd/verilog
  VERILOG_SOURCES = $(SCLIB)/primitives.v $(SCLIB)/sky130_fd_sc_hd.v $(NETLIST)
  COMPILE_ARGS += -DFUNCTIONAL -DUNIT_DELAY=\#1 -g2012
else
  VERILOG_SOURCES = $(wildcard $(RTL_DIR)/pe_mul.sv) $(RTL_DIR)/pe.sv $(RTL_DIR)/pe_wrap.sv
  ifeq ($(SIM),verilator)
    EXTRA_ARGS += -Wno-fatal
  endif
endif

include $(shell cocotb-config --makefiles)/Makefile.sim
