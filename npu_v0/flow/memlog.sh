#!/bin/bash
# usage: memlog.sh <out.csv>   samples every 5 s: seconds, memory of all processes (kB), memory of the biggest openroad (kB)
s=$(date +%s)
while true; do
  ps -eo rss=,comm= | awk -v t=$(( $(date +%s) - s )) '{a+=$1; if ($2 ~ /openroad/ && $1>m) m=$1} END {print t "," a "," m+0}'
  sleep 5
done > $1
