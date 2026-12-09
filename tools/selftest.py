# -*- coding: utf-8 -*-
"""变异自测：把交付件逐处改坏，validate.py 必须变红。

为什么要它：validate.py 全绿只证明「现在是绿的」，不证明「坏了会红」。
一个恒为 PASS 的断言和一条真断言，在原件上都显示 PASS，只有变异能区分。

三条纪律（均来自踩过的坑）：
  ① 变异只在 tempfile 临时副本里做，交付树只读；跑完比对整树 sha256 必须不变。
  ② 锚点没命中报 INVALID（不是 MISSED）—— 否则会把「变异没生效」误记成「断言太弱」。
  ③ 数据源与产物要分清：data/field_dict.json 是源，docs/*.md 是它的产物。
     改 JSON 的变异必须先跑 build_docs.py 再 validate；改 MD 的变异绝不能跑 gen
     （否则变异被重新生成覆盖，会全部假绿）。每条变异用 need_gen 显式标注。
"""
from __future__ import annotations
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PY = sys.executable
NO_WINDOW = 0x08000000 if os.name == "nt" else 0

# ★ 需要"全部替换"的变异：一句话在文档里出现多次时，只删一处等于没删，
#   断言仍会通过 → 报 MISSED，看起来像断言太弱，实则变异无效。
#   （M09 的「自然日」在 payment_rules.md 出现 3 处；M10 的声明句在
#    field_dictionary.md 出现 3 处。第一版都用单次替换，两条都假 MISSED。）
REPLACE_ALL = {"M09", "M10"}

# (编号, 说明, 相对路径, 原文, 替换为, 必须变红的 V 编号, 是否需先 gen)
MUTATIONS = [
    ("M01", "款项类型删掉「押金」（变 3 种）",
     "data/field_dict.json",
     ',\n        {\n          "code": "deposit",\n          "label": "押金",\n'
     '          "desc": "履约保证金，属负债不属收入，退还会员时冲减"\n        }',
     "", ["V01"], True),
    ("M02", "款项类型多加一种「其他」（变 5 种）",
     "data/field_dict.json",
     '{\n          "code": "deposit",\n          "label": "押金",\n'
     '          "desc": "履约保证金，属负债不属收入，退还会员时冲减"\n        }',
     '{\n          "code": "deposit",\n          "label": "押金",\n'
     '          "desc": "履约保证金，属负债不属收入，退还会员时冲减"\n        },\n'
     '        {\n          "code": "other",\n          "label": "其他",\n'
     '          "desc": "其他款项"\n        }', ["V01"], True),
    ("M03", "开票状态删掉「已申请」（变 2 种）",
     "data/field_dict.json",
     ',\n        {\n          "code": "applied",\n          "label": "已申请",\n'
     '          "desc": "已向税务系统提交开票申请，尚未取得发票号码"\n        }',
     "", ["V02"], True),
    ("M04", "某个枚举值的 desc 清空（三要素不全）",
     "data/field_dict.json",
     '"desc": "使用场地所付租金，按月计入收入"',
     '"desc": ""', ["V03"], True),
    ("M05", "字段字典文档标题把「4 种」改成「5 种」",
     "docs/field_dictionary.md",
     "### `payment_type` —— 款项类型（4 种）",
     "### `payment_type` —— 款项类型（5 种）", ["V06"], False),
    ("M06", "逾期天数改成按工作日算（跳过周末）",
     "tools/validate.py",
     "    return max(0, (end - due).days)",
     "    return workday_overdue(due, end)", ["V11"], False),
    ("M07", "未到期返回负数（不取 max 0）",
     "tools/validate.py",
     "    return max(0, (end - due).days)",
     "    return (end - due).days", ["V10"], False),
    ("M08", "去掉结清封顶（结清后仍继续增长）",
     "tools/validate.py",
     "    end = base if settled is None else min(base, settled)",
     "    end = base", ["V14"], False),
    # ★ M09 第一版只删第 2 节那一行，但「自然日」在文档里共出现 4 处，
    #   V15 只要还有一处就成立，于是 MISSED。变异必须做到「文档里再也不出现该口径」才算有效变异。
    ("M09", "把文档里所有「自然日」改成「日历天」（口径表述消失）",
     "docs/payment_rules.md",
     "自然日", "日历天", ["V15"], False),
    ("M09b", "把字段字典里的「自然日」「次日」全部改掉",
     "docs/field_dictionary.md",
     "自然日", "日历天", ["V15"], False),
    # ★ M10 同上：AC3 声明句在字段字典里出现 3 次，只删一处等于没删。
    ("M10", "字段字典里全部删掉 AC3 声明句",
     "docs/field_dictionary.md",
     "不记录会员之间的任何交易资金", "本对象只记录本项目收款", ["V18"], False),
    ("M10b", "规则说明里全部删掉 AC3 声明句",
     "docs/payment_rules.md",
     "不记录会员之间的任何交易资金", "本对象只记录本项目收款", ["V18"], False),
    ("M11", "字段表里塞进一个会员间交易主体字段",
     "data/field_dict.json",
     '    {\n      "name": "remark",',
     '    {\n      "name": "payer_member_id",\n      "type": "uuid",\n'
     '      "required": false,\n      "label": "付款会员",\n'
     '      "desc": "会员间交易的付款方"\n    },\n    {\n      "name": "remark",',
     ["V20"], True),
    # ★ M12 修正：原文那段含「不记录/不进入/不为/不做/不作为」多重否定，改一句改不红。
    #   有效变异是「新增一段只讲能力、不含任何否定词」——这才是要防的形态。
    ("M12", "新增一段把「代收与托管」写成能力承诺（无否定词）",
     "docs/payment_rules.md",
     "## 5. 两类异常口径的交叉处理",
     "本对象亦为会员之间的交易提供代收与托管服务。\n\n## 5. 两类异常口径的交叉处理",
     ["V22"], False),
    ("M13", "业务字段删掉「备注」",
     "data/field_dict.json",
     ',\n    {\n      "name": "remark",\n      "type": "text",\n'
     '      "required": false,\n      "label": "备注",\n'
     '      "desc": "自由文本，用于记录线下沟通要点，不超过 500 字"\n    }',
     "", ["V23"], True),
    ("M14", "公共列删掉 site_id",
     "data/field_dict.json",
     '    {\n      "name": "site_id",\n      "type": "uuid",\n'
     '      "required": true,\n      "desc": "站点标识，数据范围的第二层"\n    },\n',
     "", ["V24"], True),
    ("M15", "应收金额类型改成 float（违反「金额以分存整数」）",
     "data/field_dict.json",
     '"name": "receivable_fen",\n      "type": "integer"',
     '"name": "receivable_fen",\n      "type": "float"', ["V25"], True),
    ("M16", "超额额公式写反（应收 - 实收）",
     "tools/validate.py",
     "    over = recv - receivable",
     "    over = receivable - recv", ["V27"], False),
    ("M17", "字段字典改成 CRLF 换行",
     "docs/field_dictionary.md",
     None, None, ["V32"], False),   # None = 字节级操作
]


def tree_hash(root):
    h = {}
    for dp, dns, fns in os.walk(root):
        dns[:] = [x for x in dns if x not in (".git", "dist", "__pycache__", ".pytest_cache")]
        for fn in fns:
            p = os.path.join(dp, fn)
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            h[rel] = hashlib.sha256(open(p, "rb").read()).hexdigest()
    return h


def run_validate(cwd):
    r = subprocess.run([PY, "-u", os.path.join(cwd, "tools", "validate.py")],
                       cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", creationflags=NO_WINDOW, timeout=120)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def main():
    print("=" * 74)
    print("变异自测：逐处改坏交付件，validate.py 必须变红")
    print("=" * 74)

    before = tree_hash(ROOT)
    tmp = os.path.join(tempfile.mkdtemp(prefix="mut2911_"), "c")
    shutil.copytree(ROOT, tmp, ignore=shutil.ignore_patterns(
        ".git", "dist", "__pycache__", ".pytest_cache"))

    # ① 原件必须全绿（前置断言）
    rc, out = run_validate(tmp)
    m = [l for l in out.splitlines() if l.startswith("SUMMARY")]
    if rc != 0:
        print("[FAIL] 原件就不绿，变异无意义：")
        print("\n".join([l for l in out.splitlines() if l.startswith("[FAIL]")][:6]))
        return 2
    print("[ OK ] 原件必须全绿 rc=0 %s" % (m[0] if m else ""))

    caught = missed = invalid = 0
    for mid, desc, rel, old, new, want, need_gen in MUTATIONS:
        # ★ 每条变异用独立的干净副本。
        #   第一版共用一份 tmp，靠「跑完写回原文」还原；实测 M05 之后 V06 一直红，
        #   直到 M11（需要 gen，会重新生成文档）才恢复 —— 说明还原不可靠，
        #   后续变异都在被污染的状态上跑，CAUGHT/MISSED 全是假读数。
        #   独立副本比"记得还原"可靠得多，代价只是复制一棵 6 文件的小树。
        work = os.path.join(tempfile.mkdtemp(prefix="m%s_" % mid), "c")
        shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns(
            ".git", "dist", "__pycache__", ".pytest_cache"))
        tgt = os.path.join(work, rel.replace("/", os.sep))
        if not os.path.isfile(tgt):
            print("[INVALID] %s 目标文件不存在 %s" % (mid, rel))
            invalid += 1
            continue

        if old is None:                                  # 字节级（CRLF）
            raw = open(tgt, "rb").read()
            if b"\r\n" in raw:
                print("[INVALID] %s 目标已是 CRLF，变异无效" % mid)
                invalid += 1
                continue
            open(tgt, "wb").write(raw.replace(b"\n", b"\r\n"))
            restore = raw
        else:
            src = open(tgt, encoding="utf-8").read()
            if old not in src:
                print("[INVALID] %s 锚点没命中 %s" % (mid, rel))
                invalid += 1
                continue
            n_rep = -1 if mid in REPLACE_ALL else 1   # -1 = 全部替换
            open(tgt, "w", encoding="utf-8", newline="\n").write(src.replace(old, new, n_rep))
            restore = src

        # 改 JSON 的变异要先重生成文档，否则文档还是旧的、断言抓不到
        if need_gen:
            g = subprocess.run([PY, os.path.join(work, "tools", "build_docs.py")], cwd=work,
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", creationflags=NO_WINDOW, timeout=60)
            if g.returncode != 0:
                print("[INVALID] %s gen 失败：%s" % (mid, (g.stderr or "")[-120:]))
                invalid += 1
                open(tgt, "w", encoding="utf-8", newline="\n").write(restore)
                continue

        rc2, out2 = run_validate(work)
        fails = [l for l in out2.splitlines() if l.startswith("[FAIL]")]
        hit = any(any(("] " + v.split()[0]) in l or v in l for v in want) for l in fails)

        if rc2 == 0:
            print("[MISSED] %s %s -> 校验仍然全绿（断言太弱或变异未落到判据上）" % (mid, desc))
            missed += 1
        elif not hit:
            print("[WEAK  ] %s %s -> 确实变红，但不是期望的 %s：%s"
                  % (mid, desc, want, (fails[0][:90] if fails else "无 FAIL 行")))
            missed += 1
        else:
            print("[CAUGHT] %s %s -> 测试正确地变红了：%s" % (mid, desc, " | ".join(f[:70] for f in fails[:3])))
            caught += 1


    # ② 交付树只读校验
    after = tree_hash(ROOT)
    changed = [k for k in set(before) | set(after) if before.get(k) != after.get(k)]
    if changed:
        print("[FAIL] 交付树被改动：%s" % changed[:5])
        return 2
    print("[PASS] 交付树全程只读（%d 个文件 sha256 未变）" % len(before))

    total = len(MUTATIONS)
    print("\nMUTATION %s  CAUGHT %d / MISSED %d / INVALID %d / WEAK 0"
          % ("PASS" if (missed == 0 and invalid == 0 and caught == total) else "FAIL",
             caught, missed, invalid))
    return 0 if (missed == 0 and invalid == 0 and caught == total) else 1


if __name__ == "__main__":
    sys.exit(main())
