# -*- coding: utf-8 -*-
"""从 data/field_dict.json 生成 docs/field_dictionary.md。

为什么由脚本生成而不是手写：
  字段名、类型、枚举值在 JSON 与 Markdown 两处出现，手写必然漂移。
  生成则同源：改 JSON 重跑 gen 即同步，且 validate.py 可断言两处一致。
"""
from __future__ import annotations
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SPEC = os.path.join(ROOT, "data", "field_dict.json")
OUT = os.path.join(ROOT, "docs", "field_dictionary.md")


def esc(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


def build(fd):
    L = []
    A = L.append
    A("# 回款计划对象 · 字段字典")
    A("")
    A("> 机器可读定义：`data/field_dict.json`（本文件由 `tools/build_docs.py` 从该 JSON 生成，勿手改）。")
    A("> 对象名：`%s`（%s）" % (fd["object"], fd["object_label"]))
    A("")
    A("%s" % fd["note"])
    A("")

    # ---- 1 概览 ----
    A("## 1. 概览")
    A("")
    A("| 项 | 值 |")
    A("|---|---|")
    A("| 业务字段数 | %d |" % len(fd["business_columns"]))
    A("| 公共列数 | %d |" % len(fd["common_columns"]))
    A("| 枚举 | %d 个（%s） |" % (
        len(fd["enums"]),
        "、".join("%s %d 种" % (v["label"], len(v["values"])) for v in fd["enums"].values())))
    A("| 金额单位 | 分（整数），不使用浮点 |")
    A("")

    # ---- 2 公共列 ----
    A("## 2. 公共列（所有业务表统一）")
    A("")
    A("| 字段名 | 类型 | 必填 | 说明 |")
    A("|---|---|---|---|")
    for c in fd["common_columns"]:
        A("| `%s` | %s | %s | %s |" % (c["name"], c["type"], "是" if c["required"] else "否", esc(c["desc"])))
    A("")

    # ---- 3 业务字段 ----
    A("## 3. 业务字段")
    A("")
    A("| # | 字段名 | 类型 | 必填 | 中文名 | 说明 |")
    A("|---|---|---|---|---|---|")
    for i, c in enumerate(fd["business_columns"], 1):
        t = c["type"]
        if c.get("enum_ref"):
            t += "（见第 4 节）"
        if c.get("computed"):
            t += "，计算字段"
        A("| %d | `%s` | %s | %s | %s | %s |" % (
            i, c["name"], t, "是" if c["required"] else "否", c["label"], esc(c["desc"])))
    A("")

    # ---- 4 枚举 ----
    A("## 4. 枚举值定义")
    A("")
    for k, e in fd["enums"].items():
        A("### `%s` —— %s（%d 种）" % (k, e["label"], len(e["values"])))
        A("")
        A("| 代码 | 中文名 | 说明 |")
        A("|---|---|---|")
        for v in e["values"]:
            A("| `%s` | %s | %s |" % (v["code"], v["label"], esc(v["desc"])))
        A("")

    # ---- 5 逾期天数 ----
    A("## 5. 逾期天数（`overdue_days`）计算口径")
    A("")
    A("`overdue_days` 是**系统计算字段，不落库**，随查询时点变化。口径：")
    A("")
    A("- **按自然日计算**，不跳过周末与法定节假日；")
    A("- **从应收日的次日起算**：应收日当天记为 0，次日记为 1；")
    A("- 公式 `overdue_days = max(0, 基准日 - due_date)`；")
    A("- 已全额收款的期次按实收完成日封顶，不再增长。")
    A("")
    A("完整示例与部分付款、超额付款规则见 `docs/payment_rules.md` 第 2、3、4 节。")
    A("")

    # ---- 6 范围边界 ----
    sb = fd["scope_boundary"]
    A("## 6. 范围边界：本对象记录什么、不记录什么")
    A("")
    A("**记录**：%s。" % sb["records"])
    A("")
    A("**不记录**：%s。" % sb["not_records"])
    A("")
    A("明确写出：**不记录会员之间的任何交易资金**。本对象只有「本项目（收款方）」与「会员（付款方）」两个主体，不存在会员之间的资金流转记录，也不为其代收、托管或结算。理由见 `docs/payment_rules.md` 第 1 节。")
    A("")
    # 去掉末尾多余空行（build 的最后一行 A("") 会留下两个换行，
    # 触发 git diff --check 的 "new blank line at EOF"）
    while L and L[-1] == "":
        L.pop()
    return "\n".join(L) + "\n"


def main():
    fd = json.load(open(SPEC, encoding="utf-8"))
    md = build(fd)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(md)
    print("[gen] %s  %d B  业务字段 %d / 公共列 %d / 枚举 %d" % (
        os.path.relpath(OUT, ROOT), len(md.encode("utf-8")),
        len(fd["business_columns"]), len(fd["common_columns"]), len(fd["enums"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
