# -*- coding: utf-8 -*-
"""一键复跑：三条 AC 分项 -> pytest 全量 -> 变异自测 -> 生成幂等 -> 打包自洽 -> PII/LF。

用法：
    python verify.py            # 全量
    python verify.py --fast     # 跳过变异自测（selftest 内部用）

★ 数测试总数不用 `-q` + 正则取 `N passed`：显式 -v 并清空 addopts，数 PASSED 行。
★ 长阶段（变异自测约 90 秒）用流式输出：capture 后整段打印会让外部无法区分
  「正在跑」与「卡死」（#2354 踩过，白等 15 次轮询）。
"""
from __future__ import annotations
import hashlib
import os
import re
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PASS = FAIL = SKIP = 0
FAILED = []
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
FAST = "--fast" in sys.argv

AC_FILES = [
    ("AC1", "款项类型 4 种、开票状态 3 种都有定义"),
    ("AC2", "写明逾期天数的计算口径（自然日，从应收日次日起算）"),
    ("AC3", "明确写出不记录会员之间的交易资金"),
]


def rec(ok, name, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print("[PASS] %s%s" % (name, ("  " + detail) if detail else ""))
    else:
        FAIL += 1
        FAILED.append(name)
        print("[FAIL] %s%s" % (name, ("  " + detail) if detail else ""))


def run(args, timeout=300):
    return subprocess.run(args, cwd=HERE, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout, creationflags=NO_WINDOW)


def run_stream(args, timeout=600, note=""):
    if note:
        print("（%s；下面是实时输出，跑完给汇总）" % note, flush=True)
    p = subprocess.Popen(args, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace", bufsize=1,
                         creationflags=NO_WINDOW)
    buf = []
    for line in p.stdout:
        line = line.rstrip("\n")
        buf.append(line)
        print(line, flush=True)
    p.wait()
    return p.returncode, "\n".join(buf)


def main():
    # ---------------- 分项 AC ----------------
    print("=" * 74)
    print("分项：逐条 AC 跑对应校验")
    print("=" * 74)
    for ac, title in AC_FILES:
        r = run([sys.executable, "tools/validate.py", "--ac", ac])
        out = r.stdout or ""
        n_ok = len(re.findall(r"^\[PASS\]", out, re.M))
        n_ng = len(re.findall(r"^\[FAIL\]", out, re.M))
        rec(r.returncode == 0 and n_ok > 0, "%s 校验  %d 条通过" % (ac, n_ok), "AC 原文：" + title)
        if n_ng:
            print("\n".join(l for l in out.splitlines() if l.startswith("[FAIL]")))

    # ---------------- 全量 validate ----------------
    print("=" * 74)
    print("全量：validate.py（含交付物完整性 10 条）")
    print("=" * 74)
    r = run([sys.executable, "tools/validate.py"])
    out = r.stdout or ""
    print("\n".join(l for l in out.splitlines() if l.startswith(("[PASS]", "[FAIL]"))))
    n_total = len(re.findall(r"^\[PASS\]", out, re.M)) + len(re.findall(r"^\[FAIL\]", out, re.M))
    rec(r.returncode == 0, "全量校验  %d 条全部通过" % n_total)

    # ---------------- pytest ----------------
    print("=" * 74)
    print("全量：pytest tests/")
    print("=" * 74)
    r = run([sys.executable, "-m", "pytest", "-v", "--no-header", "-p", "no:cacheprovider",
             "-o", "addopts="], timeout=180)
    out = (r.stdout or "") + (r.stderr or "")
    n = len(re.findall(r"\bPASSED\b", out))
    rec(r.returncode == 0 and n == 20, "pytest  %d passed" % n, "期望 20")

    # ---------------- 生成幂等 ----------------
    print("=" * 74)
    print("生成幂等：重跑 build_docs.py 后文档逐字节不变")
    print("=" * 74)
    md = os.path.join(HERE, "docs", "field_dictionary.md")
    h1 = hashlib.sha256(open(md, "rb").read()).hexdigest()
    run([sys.executable, "tools/build_docs.py"])
    h2 = hashlib.sha256(open(md, "rb").read()).hexdigest()
    rec(h1 == h2, "生成幂等  sha256 前后相同", h1[:16])

    # ---------------- 变异自测 ----------------
    print("=" * 74)
    print("变异自测：把交付件逐处改坏，校验器必须变红")
    print("=" * 74)
    if FAST:
        SKIP_LOCAL = None
        globals()["SKIP"] = SKIP + 1
        print("[SKIP] 变异自测  --fast")
    else:
        rc, sout = run_stream([sys.executable, "-u", "tools/selftest.py"],
                              note="变异 6 轮 + 注入 17 轮，约 3 分钟")
        m = re.search(r"MUTATION (PASS|FAIL).*", sout)
        good = rc == 0 and "MISSED 0" in sout and "INVALID 0" in sout
        rec(good, "变异测试  " + (m.group(0) if m else "无汇总行"))

    # ---------------- 打包自洽 ----------------
    print("=" * 74)
    print("打包：zip 自洽 + 包内文件与磁盘逐字节相同")
    print("=" * 74)
    r = run([sys.executable, "tools/pack.py"])
    print(((r.stdout or "") + (r.stderr or "")).strip())
    rec(r.returncode == 0, "打包自洽")
    dist = os.path.join(HERE, "dist")
    zps = [os.path.join(dist, f) for f in os.listdir(dist) if f.endswith(".zip")]
    if zps:
        zp = max(zps, key=os.path.getmtime)
        z = zipfile.ZipFile(zp)
        names = [n for n in z.namelist() if n != "SHA256SUMS"]
        diff = [n for n in names
                if z.read(n) != open(os.path.join(HERE, n.replace("/", os.sep)), "rb").read()]
        rec(not diff, "zip 内 %d 个文件与磁盘逐字节相同" % len(z.namelist()),
            "不一致：%s" % (diff[:4] if diff else "无"))
        rows = [l for l in open(os.path.join(HERE, "SHA256SUMS"), encoding="utf-8") if l.strip()]
        rec(len(z.namelist()) == len(rows) + 1, "zip 条目 == SUMS + 1",
            "zip=%d SUMS=%d" % (len(z.namelist()), len(rows)))
        rec("SHA256SUMS" in z.namelist(), "校验和清单在包内")
        # SUMS 逐条校验
        bad = []
        for line in rows:
            h, rel = line.split(None, 1)
            p = os.path.join(HERE, rel.strip().replace("/", os.sep))
            if not os.path.exists(p) or hashlib.sha256(open(p, "rb").read()).hexdigest() != h:
                bad.append(rel.strip())
        rec(not bad, "SHA256SUMS %d 条逐条校验" % len(rows), "不一致：%s" % (bad[:4] or "无"))
    else:
        rec(False, "zip 存在", "dist/ 下没有 zip")

    # ---------------- LF / PII ----------------
    print("=" * 74)
    print("跨平台换行与 PII")
    print("=" * 74)
    bad_cr = []
    for dp, dns, fns in os.walk(HERE):
        dns[:] = [x for x in dns if x not in (".git", "dist", "__pycache__", ".pytest_cache")]
        for fn in fns:
            if os.path.splitext(fn)[1].lower() in (".md", ".json", ".py", ".txt", ".ini"):
                p = os.path.join(dp, fn)
                if b"\r" in open(p, "rb").read():
                    bad_cr.append(os.path.relpath(p, HERE))
    rec(not bad_cr, "全部文本文件纯 LF", "含 CR：%s" % (bad_cr[:4] or "无"))

    # PII：扫手机号/身份证/邮箱，排除 SHA256SUMS（纯 hex 随机命中）与本扫描脚本自身
    pat = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)|(?<!\d)\d{17}[\dXx](?!\d)|[\w.+-]+@[\w-]+\.[\w.]+")
    hits, scanned = [], 0
    for dp, dns, fns in os.walk(HERE):
        dns[:] = [x for x in dns if x not in (".git", "dist", "__pycache__", ".pytest_cache")]
        for fn in fns:
            if fn in ("SHA256SUMS",) or os.path.splitext(fn)[1].lower() not in (".md", ".json", ".py", ".txt"):
                continue
            p = os.path.join(dp, fn)
            rel = os.path.relpath(p, HERE)
            if rel == os.path.join("verify.py") or fn in ("validate.py", "selftest.py", "mutate.py", "inject.py", "_mutlib.py"):
                # 这三个文件里含正则字面量与示例号码，属检测器自身
                continue
            scanned += 1
            for m in pat.finditer(open(p, encoding="utf-8", errors="replace").read()):
                hits.append((rel, m.group(0)[:6] + "****"))
    rec(not hits and scanned > 0, "PII 扫描 hits=%d" % len(hits),
        "scanned=%d 命中=%s" % (scanned, hits[:3] or "无"))

    print("=" * 74)
    print("SUMMARY %d/%d PASS | SKIP %d（未真跑，不计入通过）" % (PASS, PASS + FAIL, SKIP))
    if FAILED:
        print("FAILED: %s" % FAILED)
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
