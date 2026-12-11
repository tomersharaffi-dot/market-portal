#!/usr/bin/env bash
# Keeps the portal live: scans every 30 minutes through the US session, in one long job.
# GitHub's own cron drops most runs, so one run loops and hands over to a fresh run before the 6-hour job limit.
set -u
OPEN=1300; CLOSE=2115            # UTC window, covers summer and winter US hours
START=$(date +%s); LIMIT=$((START + 5*3600 + 20*60))
now(){ date -u +%H%M | sed 's/^0*//;s/^$/0/'; }
wd(){ date -u +%u; }
inwin(){ local t; t=$(now); [ "$(wd)" -le 5 ] && [ "$t" -ge $OPEN ] && [ "$t" -lt $CLOSE ]; }

push(){
  git config user.name "market-scan-bot"; git config user.email "actions@users.noreply.github.com"
  for i in 1 2 3; do
    git fetch -q origin main && git reset -q --soft origin/main && git reset -q
    git add data/
    git diff --cached --quiet && return 0
    git commit -q -m "scan $(date -u +%F_%H%M)" && git push -q origin HEAD:main && return 0
    sleep 10
  done
  echo "push failed, next round will retry"
}
full(){ python scanner/fund.py || true; python scanner/finn.py || true; }
scan(){ python scanner/scan.py || echo "scan failed"; }

if [ "${EVENT}" = "workflow_dispatch" ] && ! inwin; then
  scan; [ "${FULL:-false}" = "true" ] && full; push; exit 0
fi
inwin || { echo "outside market hours, nothing to do"; exit 0; }

first=1
while inwin; do
  scan
  [ $first = 1 ] && [ "${FULL:-true}" = "true" ] && full
  first=0
  push
  nxt=$(( ( $(date +%s) / 1800 + 1 ) * 1800 ))
  if [ $nxt -ge $LIMIT ]; then
    echo "handing over to a fresh run"; gh workflow run scan.yml -f full=false -R "$GITHUB_REPOSITORY" || true
    exit 0
  fi
  sleep $(( nxt - $(date +%s) ))
done
# market just closed: final scan with full refresh
scan; full; push
