#!/usr/bin/env bash
# setup.sh DIR : puts the whole SoC together in the new folder DIR.
#   - the SoC of github.com/zlmy-kyz/advanced-projects at one fixed commit, never changed there
#   - on top of it the files of soc_v0/overlay/, same paths, if there are any
# SOC_REPO = a local clone; by default the one of this PC, otherwise it is fetched from GitHub.
# Works in Git Bash and in WSL.
set -euo pipefail
COMMIT=fd3f821
here=$(cd "$(dirname "$0")" && pwd); dir=${1:?usage: setup.sh DIR}
[ ! -e "$dir" ] || { echo "$dir is already there, nothing done"; exit 1; }
repo=${SOC_REPO:-}
if [ -z "$repo" ]; then
  for r in /d/advanced-project/advanced-projects /mnt/d/advanced-project/advanced-projects; do
    if [ -d "$r/.git" ]; then repo=$r; break; fi
  done
fi
mkdir -p "$dir"; dir=$(cd "$dir" && pwd)
if [ -z "$repo" ]; then
  git clone -q https://github.com/zlmy-kyz/advanced-projects "$dir/.soc"; repo=$dir/.soc
fi
# the files as they are in the commit: LF, without local changes. The repository may belong to
# the Windows user while this runs in WSL, hence safe.directory.
git -c safe.directory='*' -c core.autocrlf=false -C "$repo" archive $COMMIT | tar -x -C "$dir"
rm -rf "$dir/.soc"
if [ -d "$here/overlay" ]; then cp -r "$here/overlay/." "$dir/"; fi
echo "SoC $COMMIT in $dir"
