#!/usr/bin/env python3
"""mutants.py OUT : errors put into the three modules on purpose, M1 has to report each of them and
for the right reason. OUT: folder in the file system of WSL, made if needed. JOBS = how many at once.
The numbers are those of the spec, "故意改错"; letters are extra ones. Exit code 0: all caught."""
import pathlib, subprocess, sys
here = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(here.parent))
import mutate
H, F, S = 'cdc_hand.sv', 'cdc_fifo.sv', 'cdc_sync.sv'
# name, what, [(file, old, new)], what has to be reported
M = [
 ('1w', 'the write counter crosses in binary instead of gray code',
  [(F, '.d(w_gray)', '.d(w_cnt)'), (F, 'r_gray != r_seen', 'r_cnt != r_seen')], r'fifo: write counter moved more than one bit'),
 ('1r', 'the read counter crosses in binary instead of gray code',
  [(F, '.d(r_gray)', '.d(r_cnt)'), (F, 'w_full <= gray(w_next) == {~w_seen[AW:AW-1], w_seen[AW-2:0]}', 'w_full <= w_next == {~w_seen[AW], w_seen[AW-1:0]}')], r'fifo: read counter moved more than one bit'),
 ('2',  'the FIFO is seen as not empty one edge early',
  [(F, 'cdc_sync #(.W(AW+1)) u_w2r', 'cdc_sync #(.W(AW+1), .STAGES(2)) u_w2r')], r'fifo: data taken too early'),
 ('3',  'full is noticed one word late, the next one overwrites the first',
  [(F, 'w_full <= gray(w_next) ==', 'w_full <= gray(w_cnt) ==')], r'fifo: (holds more than it can|wrong word)'),
 ('5',  'the toggle moves one cycle before the data',
  [(H, 'logic          d_tog, d_req; ', 'logic [W-1:0] s_keep; logic d_tog, d_req; '),
   (H, 'if (s_valid && s_ready) s_hold <= s_data;', 'if (s_valid && s_ready) s_keep <= s_data; s_hold <= s_keep;')], r'hand: (data taken too early|wrong word)'),
 ('6',  'the receiver takes the data one edge early',
  [(H, 'cdc_sync u_req', 'cdc_sync #(.STAGES(2)) u_req')], r'hand: data taken too early'),
 ('7',  'one request is done twice',
  [(H, 'logic          d_tog, d_req; ', 'logic again; logic d_tog, d_req; '), (H, "d_tog   <= 1'b0;", "d_tog   <= 1'b0; again <= 1'b0;"),
   (H, 'd_tog   <= !d_tog;', 'd_tog   <= again ? !d_tog : d_tog; again <= !again;')], r'hand: a word came that was not sent, or twice'),
 ('a',  'the sender takes the answer one edge early',
  [(H, 'cdc_sync u_ack', 'cdc_sync #(.STAGES(2)) u_ack')], r'hand: answer taken too early'),
 ('b',  'the sender does not wait for the answer',
  [(H, 'assign s_ready = !s_busy;', "assign s_ready = 1'b1;")], r'hand: (s_done and words do not match|wrong word|data taken too early|a word came)'),
 ('c',  'the answer does not stand still',
  [(H, 'if (d_valid && d_ready)         d_hold <= d_ret;', 'd_hold <= d_ret;')], r'hand: (answer taken too early|wrong answer)'),
 ('d',  'the word is in the RAM one cycle after the counter says so',
  [(F, 'logic        w_full, push, pop;', 'logic w_full, push, pop, push_q; logic [AW-1:0] a_q; logic [W-1:0] d_q;'),
   (F, 'if (push) mem[w_cnt[AW-1:0]] <= w_data;', 'begin push_q <= push; a_q <= w_cnt[AW-1:0]; d_q <= w_data; if (push_q) mem[a_q] <= d_q; end')], r'fifo: wrong word'),
 ('e',  'a word that waits at the output is dropped',
  [(F, 'pop || (r_valid && !r_ready)', 'pop')], r'fifo: r_valid or r_data moved before r_ready'),
 ('f',  'the next word pushes out the one that waits',
  [(F, 'r_gray != r_seen && (!r_valid || r_ready)', 'r_gray != r_seen')], r'fifo: r_valid or r_data moved before r_ready'),
 ('g',  'two stages in every synchroniser (only the run with the real one sees it)',
  [(S, 'STAGES = 3', 'STAGES = 2')], r'real, seed 1: .*data taken too early|real, seed 1: .*answer taken too early'),
]
missed = mutate.run_all(sys.argv[1], here / 'run.sh', '20000', M)
# a missing stage has to be found in the source as well
C = (('s1', [(S, 'STAGES = 3', 'STAGES = 2')]), ('s2', [(F, 'cdc_sync #(.W(AW+1)) u_r2w', 'cdc_sync #(.W(AW+1), .STAGES(2)) u_r2w')]), ('s3', [(S, '(* ASYNC_REG = "TRUE" *) ', '')]),
     ('s4', [('cdc_rst.sv', 'assign up = s2;', 'assign up = s1;')]))
for name, edits in C:
    r = subprocess.run([sys.executable, str(here / 'check_stages.py'), str(mutate.make(sys.argv[1], name, edits) / 'rtl')], text=True, capture_output=True)
    if r.returncode == 1 and 'BAD' in r.stdout: print(f'ok   {name}: check_stages.py: {r.stdout.strip()[5:]}')
    else: missed += 1; print(f'MISSED {name}: {r.stdout}{r.stderr}')
mutate.end(len(M) + len(C), missed)
