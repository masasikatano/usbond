#!/bin/bash
# Oracle Cloud VM の cron から定期実行される米国債ダッシュボード更新スクリプト。
# crontab 例（JST 9:30 火-土。FedInvest の End of Day 価格は公表が遅れるため
# 米国引け直後ではなく翌朝に回収する）:
# 30 9 * * 2-6 ~/usbond/run_update.sh >> ~/usbond/update.log 2>&1
set -e
cd "$(dirname "$0")"

git fetch origin && git reset --hard origin/main   # リポジトリ最新化

python3 -m src.update

git add docs/data/latest.json
if git diff --cached --quiet; then
  echo "no changes"
  exit 0
fi
git -c user.name="oracle-cron" -c user.email="oracle-cron@users.noreply.github.com" \
    commit -m "chore: update latest.json [skip ci]"
git push origin main
