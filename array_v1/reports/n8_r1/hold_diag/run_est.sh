# run_est.sh <state.json> <out>
cd /runs/diag; export PYTHONPATH=/runs/diag/pl PATH=/foss/tools/openroad-librelane/bin:$PATH; rm -rf $2
python3 -m librelane.steps run -c cfg.json -i $1 -o $2 > $2.log 2>&1; grep WS $2.log
