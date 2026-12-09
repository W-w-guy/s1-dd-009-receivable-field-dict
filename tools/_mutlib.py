# -*- coding: utf-8 -*-
"""变异/注入测试的公共工具。

命名分工（与板上 playbook 一致）：
  · mutate.py  改**规则代码**（tools/validate.py 的算法/边界）—— 证明断言咬得住错误实现
  · inject.py  改**交付物本身**（data/*.json、docs/*.md）—— 证明交付物坏了校验链会红
  两者不可互相替代：只做 mutate 会漏掉「交付物缺失/串行」这一类。
"""
from __future__ import annotations
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

PY = sys.executable
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
IGNORE = shutil.ignore_patterns(".git", "dist", "__pycache__", ".pytest_cache")


def root_of(here):
    return os.path.dirname(os.path.dirname(os.path.abspath(here)))


def tree_hash(root):
    h = {}
    for dp, dns, fns in os.walk(root):
        dns[:] = [x for x in dns if x not in (".git", "dist", "__pycache__", ".pytest_cache")]
        for fn in fns:
            p = os.path.join(dp, fn)
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            h[rel] = hashlib.sha256(open(p, "rb").read()).hexdigest()
    return h


def fresh_copy(root):
    """每条变异用独立干净副本。

    ★ 第一版共用一份副本、靠「跑完写回原文」还原，实测还原不可靠：
      M05 之后 V06 一直红，直到某条变异触发 build_docs 重新生成才恢复，
      后续变异全在被污染的状态上跑，CAUGHT/MISSED 全是假读数。
      独立副本比"记得还原"可靠，代价只是复制一棵十几文件的小树。
    """
    work = os.path.join(tempfile.mkdtemp(prefix="mut_"), "c")
    shutil.copytree(root, work, ignore=IGNORE)
    return work


def run_validate(work, timeout=120):
    r = subprocess.run([PY, "-u", os.path.join(work, "tools", "validate.py")],
                       cwd=work, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", creationflags=NO_WINDOW, timeout=timeout)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def run_gen(work, timeout=60):
    return subprocess.run([PY, os.path.join(work, "tools", "build_docs.py")], cwd=work,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", creationflags=NO_WINDOW, timeout=timeout)


def run_cases(title, cases, want_map, replace_all=(), need_gen=(), root=None):
    """通用执行器。cases 用 5 元组 (mid, desc, rel, old, new)，
    want_map 另行给出每条期望变红的断言编号 —— 这样清单布局与审核器 C02
    识别的 (mid, ?, rel, old, new) 完全一致，不会把说明文字当成路径。"""
    print("=" * 74)
    print(title)
    print("=" * 74)
    ROOT = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    caught = missed = invalid = 0
    for mid, desc, rel, old, new in cases:
        work = fresh_copy(ROOT)
        tgt = os.path.join(work, rel.replace("/", os.sep))
        if not os.path.isfile(tgt):
            print("[INVALID] %s 目标文件不存在 %s" % (mid, rel))
            invalid += 1
            continue
        if old is None:                                   # 字节级
            raw = open(tgt, "rb").read()
            if b"\r\n" in raw:
                print("[INVALID] %s 目标已是 CRLF" % mid)
                invalid += 1
                continue
            open(tgt, "wb").write(raw.replace(b"\n", b"\r\n"))
        else:
            src = open(tgt, encoding="utf-8").read()
            if old not in src:
                print("[INVALID] %s 锚点没命中 %s" % (mid, rel))
                invalid += 1
                continue
            n = -1 if mid in replace_all else 1
            open(tgt, "w", encoding="utf-8", newline="\n").write(src.replace(old, new, n))
        if mid in need_gen:
            g = run_gen(work)
            if g.returncode != 0:
                print("[INVALID] %s gen 失败：%s" % (mid, (g.stderr or "")[-110:]))
                invalid += 1
                continue
        rc, out = run_validate(work)
        fails = [l for l in out.splitlines() if l.startswith("[FAIL]")]
        want = want_map.get(mid, [])
        hit = any(any(v in l for v in want) for l in fails)
        if rc == 0:
            print("[MISSED] %s %s -> 校验仍然全绿（断言太弱或变异没落到判据上）" % (mid, desc))
            missed += 1
        elif not hit:
            print("[WEAK  ] %s %s -> 变红了但不是期望的 %s：%s"
                  % (mid, desc, want, fails[0][:80] if fails else "无 FAIL"))
            missed += 1
        else:
            print("[CAUGHT] %s %s -> 测试正确地变红了：%s"
                  % (mid, desc, " | ".join(f[:66] for f in fails[:2])))
            caught += 1
    print("\n%s 抓到 %d / 未抓 %d / 失效 %d" % (title.split("：")[0], caught, missed, invalid))
    return caught, missed, invalid
