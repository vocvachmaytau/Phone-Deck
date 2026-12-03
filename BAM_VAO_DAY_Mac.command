#!/bin/bash
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null 2>&1; then
  echo "May chua co Python. Mo trang tai Python..."
  open "https://www.python.org/downloads/"
  read -p "Cai xong Python thi bam lai file nay. Enter de dong." x
  exit 1
fi
(sleep 3; open "http://localhost:8787/setup") &
python3 claude_meter.py
