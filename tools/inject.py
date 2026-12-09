# -*- coding: utf-8 -*-
"""交付物注入：改坏 data/*.json 与 docs/*.md 本身，校验链必须变红。

与 mutate.py 的分工：这里改的是**交付物**（买家拿到的文件），不是规则代码。
其中 BIN_INJECT 是**字节级**注入（直接往文件写 b"\r\n"）——
文本层注入表达不了换行：Python 的 universal newlines 会把 \r\n 归一成 \n，
读进来再写回去就变回 LF，断言永远看不到 CR，等于那条跨平台断言恒真。
"""
from __future__ import annotations
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import _mutlib as L

FD = "data/field_dict.json"
MD_D = "docs/field_dictionary.md"
MD_R = "docs/payment_rules.md"

INJECT = [
    ("I01", "款项类型删掉「押金」（变 3 种）", FD,
     ',\n        {\n          "code": "deposit",\n          "label": "押金",\n'
     '          "desc": "履约保证金，属负债不属收入，退还会员时冲减"\n        }', ""),
    ("I02", "款项类型多加一种「其他」（变 5 种）", FD,
     '{\n          "code": "deposit",\n          "label": "押金",\n'
     '          "desc": "履约保证金，属负债不属收入，退还会员时冲减"\n        }',
     '{\n          "code": "deposit",\n          "label": "押金",\n'
     '          "desc": "履约保证金，属负债不属收入，退还会员时冲减"\n        },\n'
     '        {\n          "code": "other",\n          "label": "其他",\n'
     '          "desc": "其他款项"\n        }'),
    ("I03", "开票状态删掉「已申请」（变 2 种）", FD,
     ',\n        {\n          "code": "applied",\n          "label": "已申请",\n'
     '          "desc": "已向税务系统提交开票申请，尚未取得发票号码"\n        }', ""),
    ("I04", "某个枚举值的 desc 清空（三要素不全）", FD,
     '"desc": "使用场地所付租金，按月计入收入"', '"desc": ""'),
    ("I05", "字段表里塞进会员间交易主体字段", FD,
     '    {\n      "name": "remark",',
     '    {\n      "name": "payer_member_id",\n      "type": "uuid",\n'
     '      "required": false,\n      "label": "付款会员",\n'
     '      "desc": "会员间交易的付款方"\n    },\n    {\n      "name": "remark",'),
    ("I06", "业务字段删掉「备注」", FD,
     ',\n    {\n      "name": "remark",\n      "type": "text",\n'
     '      "required": false,\n      "label": "备注",\n'
     '      "desc": "自由文本，用于记录线下沟通要点，不超过 500 字"\n    }', ""),
    ("I07", "公共列删掉 site_id", FD,
     '    {\n      "name": "site_id",\n      "type": "uuid",\n'
     '      "required": true,\n      "desc": "站点标识，数据范围的第二层"\n    },\n', ""),
    ("I08", "应收金额类型改成 float（违反金额以分存整数）", FD,
     '"name": "receivable_fen",\n      "type": "integer"',
     '"name": "receivable_fen",\n      "type": "float"'),
    ("I09", "字段字典标题把「4 种」改成「5 种」", MD_D,
     "### `payment_type` —— 款项类型（4 种）", "### `payment_type` —— 款项类型（5 种）"),
    ("I10", "字段字典里全部删掉 AC3 声明句", MD_D,
     "不记录会员之间的任何交易资金", "本对象只记录本项目收款"),
    ("I11", "规则说明里全部删掉 AC3 声明句", MD_R,
     "不记录会员之间的任何交易资金", "本对象只记录本项目收款"),
    ("I12", "规则说明里所有「自然日」改成「日历天」", MD_R, "自然日", "日历天"),
    ("I13", "字段字典里「自然日」全部改掉", MD_D, "自然日", "日历天"),
    ("I14", "新增一段把「代收与托管」写成能力承诺（无否定词）", MD_R,
     "## 5. 两类异常口径的交叉处理",
     "本对象亦为会员之间的交易提供代收与托管服务。\n\n## 5. 两类异常口径的交叉处理"),
    ("I15", "规则说明删掉「部分付款」整节标题（交付物残缺）", MD_R,
     "## 3. 部分付款的处理规则", "## 3. 收款规则"),
]

# 字节级注入：文本层表达不了换行（见文件头说明）
BIN_INJECT = [
    ("I16", "把字段字典的换行改成 CRLF（跨平台校验和必须红）", MD_D),
    ("I17", "把规则说明的换行改成 CRLF", MD_R),
]

WANT = {
    "I01": ["V01"], "I02": ["V01"], "I03": ["V02"], "I04": ["V03"], "I05": ["V20"],
    "I06": ["V23"], "I07": ["V24"], "I08": ["V25"], "I09": ["V06"], "I10": ["V18"],
    "I11": ["V18"], "I12": ["V15"], "I13": ["V15"], "I14": ["V22"], "I15": ["V31"],
    "I16": ["V32"], "I17": ["V32"],
}
REPLACE_ALL = {"I10", "I11", "I12", "I13"}   # 一句话在文档里出现多次时要全替换
NEED_GEN = {"I01", "I02", "I03", "I04", "I05", "I06", "I07", "I08"}  # 改 JSON 要先重生成文档


def main():
    before = L.tree_hash(ROOT)
    rc, out = L.run_validate(ROOT)
    if rc != 0:
        print("[FAIL] 原件就不绿，注入无意义：")
        return 2
    print("[ OK ] 原件必须全绿 rc=0 %s"
          % next((l for l in out.splitlines() if l.startswith("SUMMARY")), ""))

    c1, m1, i1 = L.run_cases("注入：改坏交付物本身，校验链必须变红",
                             INJECT, WANT, replace_all=REPLACE_ALL, need_gen=NEED_GEN, root=ROOT)
    # 字节级注入单独一段
    bin_cases = [(mid, desc, rel, None, None) for mid, desc, rel in BIN_INJECT]
    c2, m2, i2 = L.run_cases("字节级注入：换行改成 CRLF", bin_cases, WANT, root=ROOT)

    after = L.tree_hash(ROOT)
    changed = [k for k in set(before) | set(after) if before.get(k) != after.get(k)]
    if changed:
        print("[FAIL] 交付树被改动：%s" % changed[:5])
        return 2
    print("[PASS] 交付树全程只读（%d 个文件 sha256 未变）" % len(before))

    c, mi, inv = c1 + c2, m1 + m2, i1 + i2
    total = len(INJECT) + len(BIN_INJECT)
    ok = (mi == 0 and inv == 0 and c == total)
    # 汇总行用审核器 A06 识别的规范格式：`INJECT PASS（抓到 N/M，未抓 0，失效 0）`
    #   —— 括号必须是全角、分隔用中文逗号。第一版写成
    #   「INJECT PASS  抓到 17/17，未抓 0 失效 0」（空格分隔、无括号），
    #   审核器报「inject 输出格式无法解析」被判 MAJOR。
    print("\nINJECT %s（抓到 %d/%d，未抓 %d，失效 %d）"
          % ("PASS" if ok else "FAIL", c, total, mi, inv))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
