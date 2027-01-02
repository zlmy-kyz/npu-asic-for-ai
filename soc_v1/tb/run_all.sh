#!/usr/bin/env bash
# run_all.sh OUT : everything of soc_v1 that runs in simulation, in WSL. So far steps 2 and 3: M1, the
# crossing modules alone, M2 to M4, npu_cdc with the real npu_mem, and the errors put in on purpose
# for both. OUT: new folder, in the file system of WSL. About 2 minutes. Output of each part in
# OUT/*.log. Exit code 0: all passed.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd); out=${1:?usage: run_all.sh OUT}
[ ! -e "$out" ] || { echo "$out is already there"; exit 1; }
mkdir -p "$out"; out=$(cd "$out" && pwd); export PATH=/opt/npu-venv/bin:/opt/verilator-5.054/bin:/usr/bin:/bin
part() {  # NAME COMMAND...
  local name=$1 t=$SECONDS; shift
  if "$@" > "$out/$name.log" 2>&1; then echo "ok   $name, $((SECONDS - t)) s: $(tail -1 "$out/$name.log" | tr -d '\r')"
  else echo "BAD  $name, $((SECONDS - t)) s"; grep -E '^(BAD|MISSED)|FAILED' "$out/$name.log" | head -5; return 1; fi
}
bad=0; pids=()
part M1 bash "$here/cdc/run.sh" "$out/m1" & pids+=($!)
part M1_errors env JOBS=2 python3 "$here/cdc/mutants.py" "$out/m1_errors" & pids+=($!)
part M2-M4_errors env JOBS=3 python3 "$here/ncdc/mutants.py" "$out/m2_errors" & pids+=($!)
for p in "${pids[@]}"; do wait "$p" || bad=1; done
part M2-M4 bash "$here/ncdc/run.sh" "$out/m2" || bad=1      # by itself, it fills all cores
if [ $bad = 0 ]; then echo "ALL PASS"; else echo "FAILED"; fi
exit $bad
