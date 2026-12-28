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
    git add data/ ':(exclude)data/alerts.json' ':(exclude)data/why.json' ':(exclude)data/deals.json'   # alerts.json belongs to the alerts loop, why.json and deals.json are written by hand; never overwrite them
    git diff --cached --quiet && { push_hist; return 0; }
    git commit -q -m "scan $(date -u +%F_%H%M)" && git push -q origin HEAD:main && { push_hist; return 0; }
    sleep 10
  done
  echo "push failed, next round will retry"
}
push_hist(){  # price history for the charts: one orphan commit, force-pushed, so the repo never grows
  [ -d hist/h ] || return 0
  ( cd hist && rm -rf .git && git init -q -b hist && git add -A && git -c user.name=market-scan-bot -c user.email=actions@users.noreply.github.com commit -q -m "hist $(date -u +%F_%H%M)" \
    && git push -q -f "https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git" hist ) || echo "hist push failed"
}
# watchdog: the push-alerts loop must always be running; restart it if GitHub dropped it
alerts_up(){
  local n; n=$(gh api "repos/${GITHUB_REPOSITORY}/actions/workflows/alerts.yml/runs?status=in_progress" --jq '.total_count' 2>/dev/null || echo 1)
  local q; q=$(gh api "repos/${GITHUB_REPOSITORY}/actions/workflows/alerts.yml/runs?status=queued" --jq '.total_count' 2>/dev/null || echo 1)
  [ "${n:-1}" = "0" ] && [ "${q:-1}" = "0" ] && { echo "alerts loop down, restarting"; gh workflow run alerts.yml -f mode=loop -R "$GITHUB_REPOSITORY" || true; }
}
full(){ python scanner/fund.py || true; python scanner/finn.py || true; }
# a failed scan (e.g. a data site timing out) is retried twice, 5 minutes apart, instead of waiting a whole round
scan(){ local i; for i in 1 2 3; do python scanner/scan.py && break; echo "scan failed (try $i)"; [ $i -lt 3 ] && inwin && sleep 300 || break; done; python scanner/patterns.py || echo "patterns failed"; hotnews; highs; track; }
hotnews(){ timeout 240 python scanner/finn.py hot && python scanner/patterns.py || echo "hot news failed"; }
# the nearest high of the last two years above each pattern, and stocks in a takeover (last, because hotnews writes the pattern list again)
highs(){ timeout 240 python scanner/highs.py || echo "highs failed"; }
# paper tracking of the picks and the 20 weakest stocks: start from the newest copy on main, then add this scan
track(){ git fetch -q origin main && git show origin/main:data/track.json > /tmp/track.json 2>/dev/null && mv /tmp/track.json data/track.json; timeout 300 node scanner/track.js . || echo "track failed"; }

if [ "${EVENT}" = "workflow_dispatch" ] && ! inwin; then
  scan; [ "${FULL:-false}" = "true" ] && full; push; exit 0
fi
inwin || { echo "outside market hours, nothing to do"; exit 0; }

first=1
while inwin; do
  scan
  [ $first = 1 ] && [ "${FULL:-true}" = "true" ] && { push; full; }   # prices first, the news round takes about 20 minutes
  first=0
  push
  alerts_up
  nxt=$(( ( $(date +%s) / 1800 + 1 ) * 1800 ))
  if [ $nxt -ge $LIMIT ]; then
    echo "handing over to a fresh run"; gh workflow run scan.yml -f full=false -R "$GITHUB_REPOSITORY" || true
    exit 0
  fi
  sleep $(( nxt - $(date +%s) ))
done
# market just closed: final scan with full refresh
scan; full; push
