# Array spec v0.1 testbench
# RTL:  make N=8                         (Verilator; also N=2, N=3: A1 needs N=3)
#       make PE_OS=../rtl_var/noreset/pe_os.sv      acc without reset
#       make RTL_DIR=path                           other RTL, e.g. a mutant
# GLS:  make GLS=1 NETLIST=path/to/pe_array.nl.v [N=8] [A10_BLOCKS=100]   (Icarus)
#       acceptance: TESTS=a03,a04,a07,a10 A10_BLOCKS=100, and A1 on a netlist
#       made with N=3
#       GLS_LIB="a.v b.v"  Verilog models of the cells; default sky130_fd_sc_hd.
#       GLS_ARGS="..."     compile arguments these models need
# TESTS selects tests. (COCOTB_TEST_FILTER cannot take a|b: cocotb's makefile
# passes it to the shell without quotes.)
TOPLEVEL_LANG = verilog
COCOTB_TOPLEVEL = pe_array
COCOTB_TEST_MODULES = test_array
N ?= 8
GLS ?= 0
A10_BLOCKS ?= 1000
TESTS ?=
export N GLS A10_BLOCKS TESTS
RTL_DIR ?= ../rtl
PE_OS ?= $(RTL_DIR)/pe_os.sv

ifeq ($(GLS),1)
  SIM = icarus
  SCLIB = $(PDK_ROOT)/sky130A/libs.ref/sky130_fd_sc_hd/verilog
  GLS_LIB ?= $(SCLIB)/primitives.v $(SCLIB)/sky130_fd_sc_hd.v
  GLS_ARGS ?= -DFUNCTIONAL -DUNIT_DELAY=\#1 -g2012
  VERILOG_SOURCES = $(GLS_LIB) $(NETLIST)
  COMPILE_ARGS += $(GLS_ARGS)
else
  SIM ?= verilator
  VERILOG_SOURCES = $(PE_OS) $(RTL_DIR)/skew_dly.sv $(RTL_DIR)/skew_dly_rst.sv $(RTL_DIR)/drain_ctrl.sv \
                    $(RTL_DIR)/pe_array.sv pe_array_sva.sv
  # registers start with random values, so a missing reset shows up
  COMPILE_ARGS += -GN=$(N) --assert --x-initial unique --x-assign unique
  # the reset check covers acc, except in the variant that has no acc reset
  ifneq ($(findstring rtl_var/noreset,$(PE_OS)),)
    COMPILE_ARGS += +define+ACC_NOT_RESET
  endif
  SIM_ARGS += +verilator+rand+reset+2 +verilator+seed+20261220
endif

include $(shell cocotb-config --makefiles)/Makefile.sim
