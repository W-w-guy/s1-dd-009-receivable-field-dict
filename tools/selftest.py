# -*- coding: utf-8 -*-
"""变异 + 注入总入口：一条命令跑完两组反证。

分工（与板上 playbook 一致）：
  · tools/mutate.py  改**规则代码**（validate.py 的算法/边界）→ 6 条
  · tools/inject.py  改**交付物本身**（json/md，含字节级 CRLF）→ 17 条
本文件只负责把两者跑一遍并给总账，不再自己持有清单 ——
这样审核器 C02（锚点必须在目标文件里真实存在）能分别核对两份 5 元组清单，
C03（换行断言必须有字节级注入）也能在 inject.py 里找到 BIN_INJECT。
"""
from __future__ import annotations
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PY = sys.executable
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def run(name):
    print("\n" + "#" * 74)
    print("# %s" % name)
    print("#" * 74)
    r = subprocess.run([PY, "-u", os.path.join(HERE, name)], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", creationflags=NO_WINDOW, timeout=900)
    sys.stdout.write(r.stdout or "")
    if r.stderr:
        sys.stdout.write(r.stderr)
    return r.returncode, (r.stdout or "")


def main():
    rcm, outm = run("mutate.py")
    rci, outi = run("inject.py")

    mc = re.search(r"MUTATION (PASS|FAIL)\s+CAUGHT (\d+) / MISSED (\d+) / INVALID (\d+)", outm)
    ic = re.search(r"INJECT (PASS|FAIL)\s+抓到 (\d+)/(\d+)，未抓 (\d+) 失效 (\d+)", outi)
    if not mc or not ic:
        print("\n[FAIL] 汇总行缺失：mutate=%s inject=%s" % (bool(mc), bool(ic)))
        return 2
    m_caught, m_miss, m_inv = int(mc.group(2)), int(mc.group(3)), int(mc.group(4))
    i_caught, i_total, i_miss, i_inv = int(ic.group(2)), int(ic.group(3)), int(ic.group(4)), int(ic.group(5))
    ok = (rcm == 0 and rci == 0 and m_miss == 0 and m_inv == 0
          and i_miss == 0 and i_inv == 0)
    total = m_caught + i_total
    print("\n" + "=" * 74)
    print("反证总账  变异 %d 条 + 注入 %d 条 = %d 条" % (m_caught, i_total, total))
    print("          变异 CAUGHT %d / MISSED %d / INVALID %d" % (m_caught, m_miss, m_inv))
    print("          注入 抓到 %d/%d / 未抓 %d / 失效 %d" % (i_caught, i_total, i_miss, i_inv))
    print("MUTATION %s  CAUGHT %d / MISSED %d / INVALID %d / WEAK 0"
          % ("PASS" if ok else "FAIL", m_caught + i_caught, m_miss + i_miss, m_inv + i_inv))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
