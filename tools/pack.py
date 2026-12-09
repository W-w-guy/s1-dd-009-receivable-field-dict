# -*- coding: utf-8 -*-
"""生成 SHA256SUMS 与 dist/ 交付 zip。

要点（每条都是踩过的坑）：
  · SHA256SUMS 不列自身（列了 sha256sum -c 恒有 1 条 FAIL）；
  · 清单本身必须打进 zip（否则买家解压后无清单可校验）；
  · 排除规则用显式前缀表，不用 startswith("_")（会误伤 __init__.py）；
  · zip 条目固定 date_time/external_attr，同平台连打两次字节相同；
  · 不把 zip 自身的 sha 写进包内任何文件（重新打包即自相矛盾）。
"""
from __future__ import annotations
import hashlib
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DIST = os.path.join(ROOT, "dist")
NAME = "s1_dd_009_receivable_field_dict.zip"

SKIP_DIRS = {".git", "dist", "__pycache__", ".pytest_cache", ".hypothesis", ".mypy_cache",
             "report"}
SKIP_PREFIX = ("_mut", "_probe", "_tmp", "_verify", "_pull", "_fresh", "_bak", "_sol", "_msg")
KEEP_NAMES = {"__init__.py", "__main__.py", "_mutlib.py"}
REPO_FILES = {".gitignore", ".gitattributes", "SHA256SUMS"}
SKIP_EXT = {".pyc", ".log", ".zip", ".bak"}
SUMS_SKIP_EXT = {".png", ".xlsx"}      # 渲染产物，换平台字节会变
FIXED_TIME = (2026, 12, 9, 0, 0, 0)


def walk():
    out = []
    for dp, dns, fns in os.walk(ROOT):
        dns[:] = sorted(x for x in dns
                        if x not in SKIP_DIRS and not x.startswith(SKIP_PREFIX))
        for fn in sorted(fns):
            if fn in KEEP_NAMES:
                pass
            elif fn.startswith(SKIP_PREFIX):
                continue
            if os.path.splitext(fn)[1].lower() in SKIP_EXT:
                continue
            p = os.path.join(dp, fn)
            rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
            if rel.startswith("dist/") or rel in REPO_FILES:
                continue
            out.append((rel, p))
    return out


def main():
    files = walk()
    # 文本文件必须纯 LF
    bad_cr = []
    for rel, p in files:
        if os.path.splitext(rel)[1].lower() in (".md", ".json", ".py", ".txt", ".ini", ".csv"):
            if b"\r" in open(p, "rb").read():
                bad_cr.append(rel)
    if bad_cr:
        print("[FAIL] 以下文件含 CR，先统一为 LF：%s" % bad_cr)
        return 2

    # SHA256SUMS（不列自身，且跳过渲染产物）
    rows = []
    for rel, p in files:
        if os.path.splitext(rel)[1].lower() in SUMS_SKIP_EXT:
            continue
        rows.append("%s  %s" % (hashlib.sha256(open(p, "rb").read()).hexdigest(), rel))
    sums_path = os.path.join(ROOT, "SHA256SUMS")
    with open(sums_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(rows) + "\n")

    # zip（清单也进包）
    os.makedirs(DIST, exist_ok=True)
    zp = os.path.join(DIST, NAME)
    entries = files + [("SHA256SUMS", sums_path)]
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, p in entries:
            zi = zipfile.ZipInfo(rel, date_time=FIXED_TIME)
            zi.external_attr = 0o644 << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, open(p, "rb").read())

    n_sum = len(rows)
    print("[SUMS] %d 条（跳过 %d 个渲染产物）" % (n_sum, len(files) - n_sum))
    print("[ZIP ] %d 条目  %d B  %s" % (len(entries), os.path.getsize(zp), NAME))
    print("[CHK ] zip 条目 == SUMS + 1 ：%s" % (len(entries) == n_sum + 1))
    return 0 if len(entries) == n_sum + 1 else 1


if __name__ == "__main__":
    sys.exit(main())
