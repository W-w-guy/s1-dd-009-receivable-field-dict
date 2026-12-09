# -*- coding: utf-8 -*-
"""规则变异：改坏 tools/validate.py 的算法与边界，validate.py 必须变红。

只改**规则代码**；改交付物（json/md）的走 tools/inject.py。
清单布局 (mid, desc, rel, old, new) 与审核器 C02 识别的 5 元组一致。
"""
from __future__ import annotations
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import _mutlib as L

V = "tools/validate.py"

MUTATIONS = [
    ("M01", "逾期天数改成按工作日算（跳过周末）",
     V, "    return max(0, (end - due).days)",
     "    return workday_overdue(due, end)"),
    ("M02", "未到期返回负数（不取 max 0）",
     V, "    return max(0, (end - due).days)", "    return (end - due).days"),
    ("M03", "去掉结清封顶（结清后仍继续增长）",
     V, "    end = base if settled is None else min(base, settled)", "    end = base"),
    ("M04", "超额额公式写反（应收 - 实收）",
     V, "    over = recv - receivable", "    over = receivable - recv"),
    ("M05", "超额结转不取 min（直接全转，下期变负）",
     V, "    return min(over_fen, next_due_fen)", "    return over_fen"),
    ("M06", "部分付款被写成会重置逾期（加一个清零分支）",
     V, "    end = base if settled is None else min(base, settled)",
     "    end = due if settled is not None else base"),
]

# 期望变红的断言编号（单独放，避免清单元组变成 7 项而被审核器误读）
WANT = {
    "M01": ["V11", "V12", "V14"], "M02": ["V10"], "M03": ["V14"],
    "M04": ["V27"], "M05": ["V28"], "M06": ["V08", "V09", "V14"],
}


def main():
    before = L.tree_hash(ROOT)
    rc, out = L.run_validate(ROOT)
    if rc != 0:
        print("[FAIL] 原件就不绿，变异无意义：")
        print("\n".join(l for l in out.splitlines() if l.startswith("[FAIL]"))[:400])
        return 2
    m = [l for l in out.splitlines() if l.startswith("SUMMARY")]
    print("[ OK ] 原件必须全绿 rc=0 %s" % (m[0] if m else ""))

    c, mi, inv = L.run_cases("变异：改坏 tools/validate.py 的规则，测试必须变红",
                             MUTATIONS, WANT, root=ROOT)
    after = L.tree_hash(ROOT)
    changed = [k for k in set(before) | set(after) if before.get(k) != after.get(k)]
    if changed:
        print("[FAIL] 交付树被改动：%s" % changed[:5])
        return 2
    print("[PASS] 交付树全程只读（%d 个文件 sha256 未变）" % len(before))
    ok = (mi == 0 and inv == 0 and c == len(MUTATIONS))
    print("\nMUTATION %s  CAUGHT %d / MISSED %d / INVALID %d / WEAK 0"
          % ("PASS" if ok else "FAIL", c, mi, inv))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
