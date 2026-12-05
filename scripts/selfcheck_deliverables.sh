#!/usr/bin/env bash
# 交付文档自检：生成 → 校验 → 三种篡改必须全部报错。
# 只有每一步都按预期发生时，退出码才是 0。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
cd "$ROOT"

S=examples/web-smoke
PY=python3

gen() {  # gen <review> <out>
  "$PY" scripts/gen_deliverables.py --review "$1" \
    --design "$S/design.snapshot.json" --actual "$S/actual.snapshot.json" \
    --before "$1" --after "$S/after-review.json" --out "$2"
}

verify() {  # verify <review> <report-dir>
  "$PY" scripts/verify_deliverables.py --review "$1" --report-dir "$2" \
    --design "$S/design.snapshot.json" --actual "$S/actual.snapshot.json"
}

echo "[1/5] 生成"
gen "$S/review.json" "$TMP/ok" >/dev/null

echo "[2/5] 校验正例"
verify "$S/review.json" "$TMP/ok" >/dev/null

echo "[3/5] 升级旧版 review.json 后重新生成并校验"
# review.json 里的证据路径相对它所在目录，升级产物必须留在原 workspace 里。
cp -R "$S" "$TMP/ws"
"$PY" scripts/upgrade_review.py --review "$TMP/ws/review.json" \
  --design "$TMP/ws/design.snapshot.json" --actual "$TMP/ws/actual.snapshot.json" \
  --out "$TMP/ws/review.v2.json" >/dev/null
gen "$TMP/ws/review.v2.json" "$TMP/ok2" >/dev/null
verify "$TMP/ws/review.v2.json" "$TMP/ok2" >/dev/null

echo "[4/5] 删除一条数据行必须失败"
cp -R "$TMP/ok" "$TMP/bad1"
"$PY" - "$TMP/bad1/01-逐元素比对.md" <<'PY'
import sys
path = sys.argv[1]
lines = open(path, encoding="utf-8").read().splitlines(keepends=True)
kept = [line for line in lines if "UI-be87b0c6f386" not in line]
assert len(kept) == len(lines) - 1, "篡改没有生效"
open(path, "w", encoding="utf-8").writelines(kept)
PY
if verify "$S/review.json" "$TMP/bad1" >/dev/null 2>&1; then
  echo "自检失败：删除数据行后校验仍然通过" >&2
  exit 1
fi

echo "[5/5] 虚报覆盖率、伪造证据路径必须失败"
cp -R "$TMP/ok" "$TMP/bad2"
cp -R "$TMP/ok" "$TMP/bad3"
"$PY" - "$TMP/bad2/01-逐元素比对.md" "$TMP/bad3/01-逐元素比对.md" <<'PY'
import sys
inflated, forged = sys.argv[1], sys.argv[2]
text = open(inflated, encoding="utf-8").read()
assert "14 / 33 = 42.4%" in text, "未找到覆盖率行"
open(inflated, "w", encoding="utf-8").write(text.replace("14 / 33 = 42.4%", "14 / 14 = 100.0%"))
text = open(forged, encoding="utf-8").read()
assert "UI-35efb8f01e42.png" in text, "未找到证据路径"
open(forged, "w", encoding="utf-8").write(text.replace("UI-35efb8f01e42.png", "not-there.png"))
PY
if verify "$S/review.json" "$TMP/bad2" >/dev/null 2>&1; then
  echo "自检失败：虚报覆盖率后校验仍然通过" >&2
  exit 1
fi
if verify "$S/review.json" "$TMP/bad3" >/dev/null 2>&1; then
  echo "自检失败：伪造证据路径后校验仍然通过" >&2
  exit 1
fi

echo "自检通过：正例可复现，三类篡改均被拦截"
