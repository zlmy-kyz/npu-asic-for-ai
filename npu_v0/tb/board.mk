# The program for the ARM (board/) on the simulated RTL, cocotb + Verilator:
#   make -f board.mk ROOT=... PROGRAM=... BOARD=...     run in an own directory
# ROOT: repository, PROGRAM: directory of npu.py and selftest.py, BOARD: folder of pack.py
TOPLEVEL_LANG = verilog
COCOTB_TOPLEVEL = tb_board
COCOTB_TEST_MODULES = test_board
SIM = verilator
N = $(ROOT)/npu_v0
export PROGRAM BOARD
export FAKE = $(N)/tb/fake_pynq
export PYTHONPATH := $(N)/tb:$(PYTHONPATH)
VERILOG_SOURCES = $(wildcard $(ROOT)/array_v0/rtl/*.sv) $(ROOT)/buffer_v0/rtl/npu_buf.sv $(wildcard $(N)/rtl/*.sv) \
                  $(wildcard $(N)/rtl_var/fpga/*.sv) $(N)/rtl_var/fpga/npu_pynq.v \
                  $(N)/tb/npu_pp_sva.sv $(N)/tb/npu_dma_sva.sv $(N)/tb/axi_mem.sv $(N)/tb/tb_board.sv
COMPILE_ARGS += -O3 --timing --assert --x-initial unique --x-assign unique -Wno-fatal
SIM_ARGS += +verilator+rand+reset+2 +verilator+seed+5
include $(shell cocotb-config --makefiles)/Makefile.sim
