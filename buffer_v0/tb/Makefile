# Buffer spec v0.2 testbench (Verilator + cocotb): buffer + real array
#   make                               all tests with WB=2
#   make WB=10 TESTS=b10               weight banks of the DUT, selected tests
#   make TESTS=b04 LAYERS=conv1,fc     single layers of ResNet-8 (B4, B10)
#   make TESTS=b09 SEED=3 COUNT=20     random regression
#   make TESTS=b05 DMA_GAP=8           whole network, DMA with 1 byte per cycle
#   make RTL_DIR=path                  other RTL, e.g. a mutant
#   make MACRO=1                       synthesis branch of the SRAM shell with a
#                                      stand-in for the macro
#   make BREAK=item_late TESTS=b04     a mistake of the testbench, must fail
# The array (array_v0/rtl) and calc/ are only read.
TOPLEVEL_LANG = verilog
COCOTB_TOPLEVEL = tb_buf
COCOTB_TEST_MODULES = test_buf
SIM = verilator
WB ?= 2
TESTS ?=
LAYERS ?=
SEED ?= 1
COUNT ?= 12
DMA_GAP ?= 2
BREAK ?=
MACRO ?= 0
BUF ?= $(abspath ..)
RTL_DIR ?= $(BUF)/rtl
ARRAY ?= $(BUF)/../array_v0
CALC ?= $(BUF)/calc
export WB TESTS LAYERS SEED COUNT DMA_GAP BREAK
export PYTHONPATH := $(CALC):$(PYTHONPATH)

VERILOG_SOURCES = $(ARRAY)/rtl/pe_os.sv $(ARRAY)/rtl/skew_dly.sv $(ARRAY)/rtl/skew_dly_rst.sv \
                  $(ARRAY)/rtl/drain_ctrl.sv $(ARRAY)/rtl/pe_array.sv $(ARRAY)/tb/pe_array_sva.sv \
                  $(RTL_DIR)/sram_1024x64.sv $(RTL_DIR)/npu_buf.sv npu_buf_sva.sv tb_buf.sv
ifeq ($(MACRO),1)
  VERILOG_SOURCES += RM_IHPSG13_1P_1024x64_c2_bm_bist.sv
  COMPILE_ARGS += +define+SYNTHESIS
endif
# registers and memories start with random values, so a missing reset shows up
COMPILE_ARGS += -GWB=$(WB) --assert --x-initial unique --x-assign unique
SIM_ARGS += +verilator+rand+reset+2 +verilator+seed+20261220

include $(shell cocotb-config --makefiles)/Makefile.sim
