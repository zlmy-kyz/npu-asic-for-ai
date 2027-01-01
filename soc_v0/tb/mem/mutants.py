#!/usr/bin/env python3
"""mutants.py RUN_OUT [REGEX] : does tb_mem notice errors? RUN_OUT: folder made by run.sh, its
rslice.sv is used. Each error is put into a copy of the RTL, one at a time, and the test must fail
for the reason given. First it runs as often without an error and must pass, or nothing counts.
Exit code 0: all found."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
RTL = HERE.parent.parent / "rtl"
N, A = "npu_mem.sv", "mem_arb.sv"
KEEP = [("  assign own_valid   =", "  logic [2:0]    idle;\n  always_ff @(posedge clk) idle <= rst || nice_mem_req_valid || fly != '0 ? '0 : idle + 3'(!(&idle));\n  assign own_valid   ="),
        ("if (other_valid && !nice_mem_req_valid && fly == '0) begin", "if (other_valid && !nice_mem_req_valid && fly == '0 && (%s || stop || &idle)) begin")]
CALM = ("  assign own_valid   =", "  logic          calm;                      // nobody wanted the channel one cycle ago\n  always_ff @(posedge clk) calm <= !rst && !a_req_valid && !c_req_valid;\n  assign own_valid   =")
STOP = "assign stop        = other_valid && turn == TW'(TURN);"
M = [  # what, file, old, new, why it must fail
    ("read: halves the wrong way round", N, "assign m_rdata     = {a_rsp_rdata, low};", "assign m_rdata     = {low, a_rsp_rdata};", r"read word 0 of"),
    ("write: halves the wrong way round", N, "half ? m_wdata[63:32] : m_wdata[31:0]", "half ? m_wdata[31:0] : m_wdata[63:32]", r"m_wdone, but word 0 of .* is not in the RAM"),
    # LAST and BACK without the read: m_wdone comes two cycles after the last write is taken
    ("m_wdone without reading back", N, [("    LAST:\n          if (go) state", "    LAST:\n          state"), ("    BACK:\n          if (got) state", "    BACK:\n          state"),
                                         (" || state == LAST;", ";"), ("(state == BACK && a_rsp_valid) ||", "state == BACK ||")], None, r"a request too few"),      # the read is the request that is missing
    ("m_wdone when the read is taken, not answered", N, [("assign m_wdone     = (state == BACK && a_rsp_valid)", "assign m_wdone     = (state == LAST && a_req_ready)")], None, r"m_wdone, but word .* is not in the RAM"),
    ("address not checked", N, "assign in_ram = m_req_addr[31:RAM_AW] == RAM_BASE[31:RAM_AW];", "assign in_ram = 1'b1;", r"a request too many|m_[rw]err is 0"),
    ("address: top bit not checked", N, "assign in_ram = m_req_addr[31:RAM_AW] == RAM_BASE[31:RAM_AW];", "assign in_ram = m_req_addr[30:RAM_AW] == RAM_BASE[30:RAM_AW];", r"a request too many|m_[rw]err is 0"),
    ("address: lowest bit not checked", N, "assign in_ram = m_req_addr[31:RAM_AW] == RAM_BASE[31:RAM_AW];", "assign in_ram = m_req_addr[31:RAM_AW+1] == RAM_BASE[31:RAM_AW+1];", r"a request too many|m_[rw]err is 0"),
    ("takes data although the NPU is not ready", N, "state == BACK || !half || m_rready;", "1'b1;", r"read word"),
    ("last half word not written", N, "(state == WRITE && m_wvalid) ||", "(state == WRITE && m_wvalid && !(half && words == 5'd1)) ||", r"m_wready without a write"),
    ("last half word not written, but taken", N, "(state == WRITE && a_req_ready && half)", "(state == WRITE && (a_req_ready || words == 5'd1) && half)", r"m_wready without a write|a request too (many|few)"),
    ("no m_wdone after an error", N, "|| state == BAD_D;\n  assign m_werr", ";\n  assign m_werr", r"m_werr without m_wdone"),
    ("no m_werr", N, "assign m_werr      = state == BAD_D;", "assign m_werr      = 1'b0;", r"m_werr is 0"),
    ("m_rerr only with the first word", N, "assign m_rerr      = state == BAD_R;", "logic [4:0] n0;\n  always_ff @(posedge clk) if (m_req_ready) n0 <= m_req_len;\n  assign m_rerr      = state == BAD_R && words == n0;", r"m_rerr is 0"),
    ("state not reset", N, "if (rst) state <= IDLE;\n    else\n", "", r"reset: a control register"),
    ("half not cleared for a new burst", N, "      half  <= 1'b0;\n", "", r"request 31 of the burst"),
    ("one word too few for length 16", N, "ask   <= {m_req_len, 1'b0};", "ask   <= {1'b0, m_req_len[3:0], 1'b0};", r"the NPU waits for ever"),
    ("reads back the wrong word", N, "if (go && !(state == WRITE && half && words == 5'd1)) addr", "if (go) addr", r"request 32 of the burst"),
    ("one cycle too slow", N, "assign a_req_valid = (state == READ && ask != '0)", "logic late;\n  always_ff @(posedge clk) late <= state == READ;\n  assign a_req_valid = (state == READ && late && ask != '0 && !(ask[0] && !a_rsp_valid && ask < 6'd20))", r"direct: first word after"),
    ("arbiter: changes hands with reads under way", A, "&& !nice_mem_req_valid && fly == '0", "&& !nice_mem_req_valid", r"Sobel: |read word"),
    ("arbiter: never gives way", A, "assign stop        = other_valid && turn == TW'(TURN);", "assign stop        = 1'b0;", r"no change of hands"),
    ("arbiter: gives way one request late", A, "if (go && turn != TW'(TURN)) turn <= turn + 1'b1;", "if (go && turn != TW'(TURN) && (turn != '0 || $past(go))) turn <= turn + 1'b1;", r"no change of hands"),
    ("arbiter: turn not cleared", A, "        turn <= '0;\n      end else", "      end else", r"waits for ever"),
    ("arbiter: owner not reset", A, "      own  <= 1'b0;\n", "", r"reset: a control register"),
    ("arbiter: reads under way not reset", A, "      fly  <= '0;\n", "", r"reset: a control register"),
    ("arbiter: byte mask of the NPU for both", A, "nice_mem_req_wmask = own ? a_req_wmask : c_req_wmask;", "nice_mem_req_wmask = a_req_wmask;", r"Sobel: "),
    ("arbiter: reads of the Sobel seen as writes", A, "nice_mem_req_read  = own ? a_req_read  : c_req_read;", "nice_mem_req_read  = own ? a_req_read  : 1'b0;", r"Sobel: |read word|RAM"),
    # rules for taking turns: 32 is what the module must have by itself, and a burst that is done gives way
    ("1024 requests in a row allowed", N, "parameter int          TURN     = 32 ", "parameter int          TURN     = 1024 ", r"no change of hands"),
    ("33 requests in a row allowed", N, "parameter int          TURN     = 32 ", "parameter int          TURN     = 33 ", r"no change of hands"),
    ("only 31 requests in a row allowed", N, "parameter int          TURN     = 32 ", "parameter int          TURN     = 31 ", r"(NPU|SOBEL) is stopped after 31 requests"),
    ("arbiter: NPU keeps the channel for 8 cycles more", A, [KEEP[0], (KEEP[1][0], KEEP[1][1] % "!own")], None, r"NPU keeps the channel"),
    ("arbiter: Sobel keeps the channel for 8 cycles more", A, [KEEP[0], (KEEP[1][0], KEEP[1][1] % "own")], None, r"SOBEL keeps the channel"),
    ("arbiter: both at once, the other one gets it", A, [CALM, ("if (other_valid && !nice_mem_req_valid && fly == '0) begin", "if (other_valid && fly == '0 && (!nice_mem_req_valid || (calm && turn != '0))) begin"),
                                                        (STOP, "assign stop        = other_valid && (turn == TW'(TURN) || (calm && turn != '0));")], None, r"both asked in the same cycle, (NPU|SOBEL) had done ([1-9]|[12]\d|3[01]) requests"),
    ("arbiter: both at once, the last one again after 32", A, [CALM, (STOP, "assign stop        = other_valid && turn == TW'(TURN) && !calm;")], None, r"both asked in the same cycle, (NPU|SOBEL) had done (3[2-9]|[4-9]\d|\d{3,}) requests"),
    ("arbiter: NPU stopped after 8 requests", A, [(STOP, "assign stop        = other_valid && (turn == TW'(TURN) || (own && turn >= TW'(8)));")], None, r"NPU is stopped after 8 requests"),
    ("arbiter: Sobel stopped after 8 requests", A, [(STOP, "assign stop        = other_valid && (turn == TW'(TURN) || (!own && turn >= TW'(8)));")], None, r"SOBEL is stopped after 8 requests"),
]
rslice = Path(sys.argv[1]) / "soc/rtl/core/rslice.sv"


def pairs(old, new):
    return [(old, new)] if new is not None else old


def one(m):
    what, f, old, new, must = m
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
        errors = [x for x in r.stdout.splitlines() if x.startswith("cycle")]
        why = next((x for x in errors if re.search(must, x)), None)
        return what, {0: "MISSED", 1: "found" if why else "OTHER REASON"}.get(r.returncode, "BUILD?"), why or (errors + [r.stdout.strip()[-160:].replace("\n", " ")])[0]
    finally:
        shutil.rmtree(t, ignore_errors=True)


for what, f, old, new, must in M:
    for a, b in pairs(old, new):
        n = (RTL / f).read_text(encoding="utf-8").count(a)
        assert n == 1 and a != b, (what, a, n)
if len(sys.argv) > 2:
    M = [m for m in M if re.search(sys.argv[2], m[0])]
_, code, why = one(("without an error", N, [], None, "."))
print("%-6s without an error" % ("ok" if code == "MISSED" else "BAD"), flush=True)
if code != "MISSED":
    print(why)
    print("the test fails without an error, so it proves nothing: FAILED")
    sys.exit(2)
missed = 0
with ThreadPoolExecutor(int(os.environ.get("JOBS", 5))) as ex:
    for what, result, why in ex.map(one, M):
        missed += result != "found"
        print("%-6s %-50s %s" % (result, what, why[:120]), flush=True)
print("%d errors, %d not found" % (len(M), missed))
sys.exit(missed != 0)
