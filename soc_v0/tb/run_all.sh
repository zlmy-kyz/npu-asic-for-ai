#!/usr/bin/env bash
# run_all.sh OUT : everything of soc_v0 that runs in simulation, in WSL: steps 2, 3 and 4 and the
# errors put in on purpose for each. OUT: new folder, in the file system of WSL. About 10 minutes.
# Output of each part in OUT/*.log. Exit code 0: all passed.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd); out=${1:?usage: run_all.sh OUT}
[ ! -e "$out" ] || { echo "$out is already there"; exit 1; }
mkdir -p "$out"; out=$(cd "$out" && pwd); export PATH=/opt/npu-venv/bin:/opt/verilator-5.054/bin:/usr/bin:/bin
part() {  # NAME COMMAND...
  local name=$1 t=$SECONDS; shift
  if "$@" > "$out/$name.log" 2>&1; then echo "ok   $name, $((SECONDS - t)) s: $(tail -1 "$out/$name.log" | tr -d '\r')"
  else echo "BAD  $name, $((SECONDS - t)) s"; grep -E '^(BAD|MISSED|BUILD)' "$out/$name.log" | head -5; tail -2 "$out/$name.log"; return 1; fi
}
bad=0
# step 3 is small and goes along with step 2
( part step3 bash "$here/mem/run.sh" "$out/mem" && part step3_errors env JOBS=2 python3 "$here/mem/mutants.py" "$out/mem" ) & small=$!
part step2 bash "$here/s2/run.sh" "$out/s2" || bad=1
wait $small || bad=1
part step2_errors python3 "$here/s2/mutants.py" "$out/s2" || bad=1
part step4 bash "$here/soc/run.sh" "$out/soc" || bad=1
part step4_errors python3 "$here/soc/mutants.py" "$out/soc" || bad=1
if [ $bad = 0 ]; then echo "ALL PASS"; else echo "FAILED"; fi
exit $bad
