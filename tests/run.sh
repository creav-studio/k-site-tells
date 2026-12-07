#!/bin/sh
# 나쁜 예는 6점 넘게(종료 코드 1), 좋은 예는 0점이어야 합니다.
cd "$(dirname "$0")/.."
python3 k_site_tells.py tests/bad.html >/dev/null; [ $? -eq 1 ] || { echo "FAIL bad"; exit 1; }
s=$(python3 k_site_tells.py tests/good.html --json | python3 -c "import json,sys;print(json.load(sys.stdin)['score'])")
[ "$s" = "0" ] || { echo "FAIL good=$s"; exit 1; }
echo "ok"
