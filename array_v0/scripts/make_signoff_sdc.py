#!/usr/bin/env python3
"""Make the v0.7 sign-off SDC: LibreLane base.sdc minus the set_max_capacitance block.

Usage: make_signoff_sdc.py BASE_SDC OUT_SDC

Removes exactly this block (whitespace at line ends ignored):
    if { [info exists ::env(MAX_CAPACITANCE_CONSTRAINT)] } {
        set_max_capacitance $::env(MAX_CAPACITANCE_CONSTRAINT) [current_design]
    }
Fails if the block is not found exactly once, if set_max_capacitance appears
anywhere else, or if the output differs from the input by anything other than
those three lines. Writes the input's sha256 as a header comment.
"""
import difflib, hashlib, sys

BLOCK = [
    'if { [info exists ::env(MAX_CAPACITANCE_CONSTRAINT)] } {',
    'set_max_capacitance $::env(MAX_CAPACITANCE_CONSTRAINT) [current_design]',
    '}',
]

def die(msg):
    print('ERROR:', msg); sys.exit(1)

src, out = sys.argv[1], sys.argv[2]
raw = open(src, 'rb').read()
lines = raw.decode().split('\n')
norm = [l.strip() for l in lines]
hits = [i for i in range(len(norm) - 2) if norm[i:i + 3] == BLOCK]
if len(hits) != 1:
    die(f'block found {len(hits)} times, expected 1')
i = hits[0]
new = lines[:i] + lines[i + 3:]
if any('set_max_capacitance' in l for l in new):
    die('set_max_capacitance still present outside the block')
removed = [l[2:] for l in difflib.ndiff(lines, new) if l.startswith('- ')]
added = [l for l in difflib.ndiff(lines, new) if l.startswith('+ ')]
if added or [l.strip() for l in removed] != BLOCK:
    die(f'diff is not exactly the block: removed={removed} added={added}')
sha = hashlib.sha256(raw).hexdigest()
hdr = [f'# Sign-off SDC (spec v0.7): {src} sha256 {sha}',
       '# minus the set_max_capacitance block; made by scripts/make_signoff_sdc.py']
open(out, 'w').write('\n'.join(hdr + new))
print(f'OK: removed lines {i + 1}-{i + 3} of {src} (sha256 {sha[:12]}); wrote {out}')
