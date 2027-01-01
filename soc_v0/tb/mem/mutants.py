#!/usr/bin/env python3
"""mutants.py RUN_OUT [WORD] : does tb_mem notice errors? RUN_OUT: folder made by run.sh, its
rslice.sv is used. Each error is put into a copy of the RTL, one at a time. Exit code 0: all found."""
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
RTL = HERE.parent.parent / "rtl"
N, A = "npu_mem.sv", "mem_arb.sv"
M = [  # what, file, old, new
    ("read: halves the wrong way round", N, "assign m_rdata     = {a_rsp_rdata, low};", "assign m_rdata     = {low, a_rsp_rdata};"),
    ("write: halves the wrong way round", N, "half ? m_wdata[63:32] : m_wdata[31:0]", "half ? m_wdata[31:0] : m_wdata[63:32]"),
    # LAST and BACK without the read: m_wdone comes two cycles after the last write is taken
    ("m_wdone without reading back", N, [("    LAST:\n          if (go) state", "    LAST:\n          state"), ("    BACK:\n          if (got) state", "    BACK:\n          state"),
                                         (" || state == LAST;", ";"), ("(state == BACK && a_rsp_valid) ||", "state == BACK ||")], None),
    ("m_wdone when the read is taken, not answered", N, [("assign m_wdone     = (state == BACK && a_rsp_valid)", "assign m_wdone     = (state == LAST && a_req_ready)")], None),
    ("address not checked", N, "assign in_ram = m_req_addr[31:RAM_AW] == RAM_BASE[31:RAM_AW];", "assign in_ram = 1'b1;"),
    ("address: top bit not checked", N, "assign in_ram = m_req_addr[31:RAM_AW] == RAM_BASE[31:RAM_AW];", "assign in_ram = m_req_addr[30:RAM_AW] == RAM_BASE[30:RAM_AW];"),
    ("address: lowest bit not checked", N, "assign in_ram = m_req_addr[31:RAM_AW] == RAM_BASE[31:RAM_AW];", "assign in_ram = m_req_addr[31:RAM_AW+1] == RAM_BASE[31:RAM_AW+1];"),
    ("takes data although the NPU is not ready", N, "state == BACK || !half || m_rready;", "1'b1;"),
    ("last half word not written", N, "(state == WRITE && m_wvalid) ||", "(state == WRITE && m_wvalid && !(half && words == 5'd1)) ||"),
    ("last half word not written, but taken", N, "(state == WRITE && a_req_ready && half)", "(state == WRITE && (a_req_ready || words == 5'd1) && half)"),
    ("no m_wdone after an error", N, "|| state == BAD_D;\n  assign m_werr", ";\n  assign m_werr"),
    ("no m_werr", N, "assign m_werr      = state == BAD_D;", "assign m_werr      = 1'b0;"),
    ("m_rerr only with the first word", N, "assign m_rerr      = state == BAD_R;", "logic [4:0] n0;\n  always_ff @(posedge clk) if (m_req_ready) n0 <= m_req_len;\n  assign m_rerr      = state == BAD_R && words == n0;"),
    ("state not reset", N, "if (rst) state <= IDLE;\n    else\n", ""),
    ("half not cleared for a new burst", N, "      half  <= 1'b0;\n", ""),
    ("one word too few for length 16", N, "ask   <= {m_req_len, 1'b0};", "ask   <= {1'b0, m_req_len[3:0], 1'b0};"),
    ("reads back the wrong word", N, "if (go && !(state == WRITE && half && words == 5'd1)) addr", "if (go) addr"),
    ("one cycle too slow", N, "assign a_req_valid = (state == READ && ask != '0)", "logic late;\n  always_ff @(posedge clk) late <= state == READ;\n  assign a_req_valid = (state == READ && late && ask != '0 && !(ask[0] && !a_rsp_valid && ask < 6'd20))"),
    ("arbiter: changes hands with reads under way", A, "&& !nice_mem_req_valid && fly == '0", "&& !nice_mem_req_valid"),
    ("arbiter: never gives way", A, "assign stop        = other_valid && turn == TW'(TURN);", "assign stop        = 1'b0;"),
    ("arbiter: gives way one request late", A, "if (go && turn != TW'(TURN)) turn <= turn + 1'b1;", "if (go && turn != TW'(TURN) && (turn != '0 || $past(go))) turn <= turn + 1'b1;"),
    ("arbiter: turn not cleared", A, "        turn <= '0;\n      end else", "      end else"),
    ("arbiter: owner not reset", A, "      own  <= 1'b0;\n", ""),
    ("arbiter: reads under way not reset", A, "      fly  <= '0;\n", ""),
    ("arbiter: byte mask of the NPU for both", A, "nice_mem_req_wmask = own ? a_req_wmask : c_req_wmask;", "nice_mem_req_wmask = a_req_wmask;"),
    ("arbiter: reads of the Sobel seen as writes", A, "nice_mem_req_read  = own ? a_req_read  : c_req_read;", "nice_mem_req_read  = own ? a_req_read  : 1'b0;"),
]
rslice = Path(sys.argv[1]) / "soc/rtl/core/rslice.sv"


def pairs(old, new):
    return [(old, new)] if new is not None else old


def one(m):
    what, f, old, new = m
    t = Path(tempfile.mkdtemp(prefix="memmut_"))
    try:
        for x in (N, A):
            shutil.copy(RTL / x, t)
        s = (t / f).read_text(encoding="utf-8")
        for a, b in pairs(old, new):
            s = s.replace(a, b)
        (t / f).write_text(s, encoding="utf-8")
        env = dict(os.environ, RTL=str(t), RSLICE=str(rslice), NOLINT="1", SEEDS="1 2 3")
        r = subprocess.run(["bash", str(HERE / "run.sh"), str(t / "out"), "20000"], env=env, capture_output=True, text=True)
        why = next((x for x in r.stdout.splitlines() if x.startswith("cycle")), r.stdout.strip()[-160:].replace("\n", " "))
        return what, r.returncode, why
    finally:
        shutil.rmtree(t, ignore_errors=True)


for what, f, old, new in M:
    for a, b in pairs(old, new):
        n = (RTL / f).read_text(encoding="utf-8").count(a)
        assert n == 1 and a != b, (what, a, n)
if len(sys.argv) > 2:
    M = [m for m in M if sys.argv[2] in m[0]]
missed = 0
with ThreadPoolExecutor(int(os.environ.get("JOBS", 5))) as ex:
    for what, code, why in ex.map(one, M):
        missed += code != 1
        print("%-6s %-46s %s" % ({0: "MISSED", 1: "found"}.get(code, "BUILD?"), what, why[:120]), flush=True)
print("%d errors, %d not found" % (len(M), missed))
sys.exit(missed != 0)
