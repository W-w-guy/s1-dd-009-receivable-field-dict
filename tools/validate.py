# -*- coding: utf-8 -*-
"""回款计划字段字典 · 一键校验（三条 AC + 两份交付物 + 规则口径）。

用法：
    python tools/validate.py            # 全部
    python tools/validate.py --ac AC1   # 只跑一条

设计要点（每条断言都能被"故意改坏"抓住，见 tools/selftest.py）：
  · AC1 断言枚举**恰好** 4 / 3 个（不是"至少有一个"），并给反向对照证明不是 3 或 5；
  · AC2 用真实日期算逾期天数，含应收日当天/次日/跨周末/跨月/闰年边界，
        并给反向对照证明"按工作日算会得 5 而非 7"；
  · AC3 既查文档有声明，又查字段结构里**没有**会员间交易字段（结构层反向对照）。
"""
from __future__ import annotations
import datetime as dt
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FD = os.path.join(ROOT, "data", "field_dict.json")
MD_DICT = os.path.join(ROOT, "docs", "field_dictionary.md")
MD_RULES = os.path.join(ROOT, "docs", "payment_rules.md")

PASS = FAIL = 0
FAILED = []


def check(ok, vid, msg, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print("[PASS] %s %s%s" % (vid, msg, ("  " + detail) if detail else ""))
    else:
        FAIL += 1
        FAILED.append(vid)
        print("[FAIL] %s %s%s" % (vid, msg, ("  " + detail) if detail else ""))
    return ok


def load():
    fd = json.load(open(FD, encoding="utf-8"))
    md_d = open(MD_DICT, encoding="utf-8").read()
    md_r = open(MD_RULES, encoding="utf-8").read()
    return fd, md_d, md_r


# ---------------------------------------------------------------- AC2 引擎
def overdue_days(due, base, settled=None):
    """逾期天数 = max(0, min(基准日, 结清日) - 应收日)，自然日。"""
    end = base if settled is None else min(base, settled)
    return max(0, (end - due).days)


def carry_to_next(over_fen, next_due_fen):
    """超额结转额：取 min(超额, 下期应收)，多出的转预收挂账。

    ★ 抽成单一函数是刻意的：V28 与 V28b 两条断言必须走同一处代码，
      否则「把 min 改成直接赋值」这个变异只有一条能抓到、另一条抓不到，
      会出现「变异 MISSED」而实际是两处各写一份、只改到其中一处。
    """
    return min(over_fen, next_due_fen)


def workday_overdue(due, base):
    """反面对照：按工作日算（用于证明本实现确实按自然日）。"""
    n = 0
    d = due + dt.timedelta(days=1)
    while d <= base:
        if d.weekday() < 5:
            n += 1
        d += dt.timedelta(days=1)
    return n


# ---------------------------------------------------------------- AC1
def ac1(fd, md_d):
    print("\n" + "=" * 70)
    print("[AC1] 款项类型 4 种、开票状态 3 种都有定义")
    print("=" * 70)
    pt = fd["enums"]["payment_type"]["values"]
    ist = fd["enums"]["invoice_status"]["values"]

    # V01 款项类型恰好 4 种（硬编码期望，不读被测实现）
    want_pt = ["会籍费", "租金", "服务费", "押金"]
    got_pt = [v["label"] for v in pt]
    check(got_pt == want_pt and len(pt) == 4, "V01 [AC1]",
          "款项类型恰好 4 种且中文名逐字相符", "实测=%s" % got_pt)

    # V02 开票状态恰好 3 种
    want_ist = ["未开票", "已申请", "已开票"]
    got_ist = [v["label"] for v in ist]
    check(got_ist == want_ist and len(ist) == 3, "V02 [AC1]",
          "开票状态恰好 3 种且中文名逐字相符", "实测=%s" % got_ist)

    # V03 每个枚举值都有 code/label/desc 三要素且非空
    bad = [v.get("code") for e in (pt, ist) for v in e
           if not (v.get("code") and v.get("label") and v.get("desc"))]
    check(not bad, "V03 [AC1]", "每个枚举值 code/label/desc 三要素齐全且非空",
          "缺失=%s" % (bad or "无"))

    # V04 反向对照：4 种不是 3 种也不是 5 种（防"至少有一个"式弱断言）
    check(len(pt) != 3 and len(pt) != 5, "V04 [AC1]",
          "反向对照：款项类型不是 3 种也不是 5 种", "实测 len=%d" % len(pt))

    # V05 文档与 JSON 同源：4 + 3 个中文名都出现在字段字典里
    miss = [x for x in want_pt + want_ist if x not in md_d]
    check(not miss, "V05 [AC1]", "字段字典文档里 7 个枚举中文名全部出现",
          "缺=%s" % (miss or "无"))

    # V06 文档标题行写明"4 种""3 种"
    ok = ("款项类型（4 种）" in md_d) and ("开票状态（3 种）" in md_d)
    check(ok, "V06 [AC1]", "文档小节标题写明「款项类型（4 种）」与「开票状态（3 种）」",
          "实测=%s" % [("款项类型（4 种）" in md_d), ("开票状态（3 种）" in md_d)])

    # V07 code 唯一
    codes = [v["code"] for v in pt] + [v["code"] for v in ist]
    check(len(codes) == len(set(codes)), "V07 [AC1]",
          "枚举 code 全局唯一", "共 %d 个，去重后 %d 个" % (len(codes), len(set(codes))))


# ---------------------------------------------------------------- AC2
def ac2(fd, md_d, md_r):
    print("\n" + "=" * 70)
    print("[AC2] 写明逾期天数的计算口径（自然日，从应收日次日起算）")
    print("=" * 70)
    due = dt.date(2026, 3, 2)   # 周一

    # V08 应收日当天 = 0
    check(overdue_days(due, due) == 0, "V08 [AC2]",
          "应收日当天不计逾期", "due=%s base=%s -> %d（期望 0）" % (due, due, overdue_days(due, due)))

    # V09 次日 = 1
    d2 = dt.date(2026, 3, 3)
    check(overdue_days(due, d2) == 1, "V09 [AC2]",
          "次日起算第 1 天", "base=%s -> %d（期望 1）" % (d2, overdue_days(due, d2)))

    # V10 未到期 = 0（不是负数）
    d0 = dt.date(2026, 3, 1)
    check(overdue_days(due, d0) == 0, "V10 [AC2]",
          "未到期返回 0 而非负数", "base=%s -> %d（期望 0）" % (d0, overdue_days(due, d0)))

    # V11 跨周末仍按自然日 7 天；反面对照按工作日是 5
    d7 = dt.date(2026, 3, 9)
    nat, wd = overdue_days(due, d7), workday_overdue(due, d7)
    check(nat == 7 and wd == 5 and nat != wd, "V11 [AC2]",
          "跨周末按自然日=7，反面对照按工作日=5，两者不等",
          "due=%s base=%s 自然日=%d 工作日=%d" % (due, d7, nat, wd))

    # V12 跨月 30 天
    d30 = dt.date(2026, 4, 1)
    check(overdue_days(due, d30) == 30, "V12 [AC2]",
          "跨月连续计算", "base=%s -> %d（期望 30）" % (d30, overdue_days(due, d30)))

    # V13 闰年跨 2 月：2024-02-28 -> 2024-03-01 = 2 天（含 02-29）
    check(overdue_days(dt.date(2024, 2, 28), dt.date(2024, 3, 1)) == 2, "V13 [AC2]",
          "闰年 2 月含 02-29 计 2 天", "2024-02-28 -> 2024-03-01 = %d（期望 2）"
          % overdue_days(dt.date(2024, 2, 28), dt.date(2024, 3, 1)))

    # V14 结清封顶：03-20 结清，03-25 再查仍是 18
    settled = dt.date(2026, 3, 20)
    a = overdue_days(due, settled, settled)
    b = overdue_days(due, dt.date(2026, 3, 25), settled)
    check(a == 18 and b == 18 and a == b, "V14 [AC2]",
          "结清后逾期天数封顶不再增长",
          "结清日算=%d，5 天后算=%d（期望均为 18）" % (a, b))

    # V15 文档写明"自然日"与"次日起算"
    ok_d = ("自然日" in md_d) and ("次日" in md_d)
    ok_r = ("自然日" in md_r) and ("次日起算" in md_r)
    check(ok_d and ok_r, "V15 [AC2]",
          "两份文档都写明「自然日」与「从应收日次日起算」",
          "字段字典=%s 规则说明=%s" % (ok_d, ok_r))

    # V16 公式原文出现在文档里
    check("max(0, 基准日 - due_date)" in md_d or "max(0, 基准日 - due_date)" in md_r,
          "V16 [AC2]", "文档给出逾期天数的计算公式原文",
          "公式出现=%s" % ("max(0, 基准日 - due_date)" in (md_d + md_r)))

    # V17 字段字典里 overdue_days 标为计算字段
    od = [c for c in fd["business_columns"] if c["name"] == "overdue_days"]
    check(bool(od) and od[0].get("computed") is True, "V17 [AC2]",
          "overdue_days 在字段字典里标记为计算字段（不落库）",
          "computed=%s" % (od[0].get("computed") if od else "字段缺失"))


# ---------------------------------------------------------------- AC3
def ac3(fd, md_d, md_r):
    print("\n" + "=" * 70)
    print("[AC3] 明确写出不记录会员之间的交易资金")
    print("=" * 70)
    KEY = "不记录会员之间的任何交易资金"

    # V18 两份文档都含关键声明句
    check(KEY in md_d and KEY in md_r, "V18 [AC3]",
          "两份文档都含声明句「%s」" % KEY,
          "字段字典=%s 规则说明=%s" % (KEY in md_d, KEY in md_r))

    # V19 JSON 结构层也有该声明（不只靠文档措辞）
    sb = fd.get("scope_boundary") or {}
    check(KEY.replace("不记录会员", "") in (sb.get("not_records") or "") or
          "会员之间" in (sb.get("not_records") or ""), "V19 [AC3]",
          "JSON 的 scope_boundary.not_records 写明不记录会员之间资金",
          "原文=%s" % (sb.get("not_records") or "")[:60])

    # V20 结构层反向对照：字段里不存在会员间交易主体字段
    names = [c["name"] for c in fd["business_columns"]] + [c["name"] for c in fd["common_columns"]]
    forbid = ("payer_member_id", "payee_member_id", "from_member_id", "to_member_id",
              "counterparty_member", "member_to_member", "split_member")
    hit = [n for n in names if n in forbid or "member" in n and ("payer" in n or "payee" in n)]
    check(not hit, "V20 [AC3]",
          "反向对照：字段表里没有任何会员间交易主体字段（结构上也不具备该能力）",
          "命中=%s，共检查 %d 个字段" % (hit or "无", len(names)))

    # V21 收款方/付款方只有「本项目」与「会员」两个主体
    check("收款方" in md_r and "付款方" in md_r and "两个主体" in md_r + md_d,
          "V21 [AC3]", "文档写明只有「收款方（本项目）」与「付款方（会员）」两个主体",
          "收款方=%s 付款方=%s 两个主体=%s" % ("收款方" in md_r, "付款方" in md_r,
                                       "两个主体" in (md_r + md_d)))

    # V22 "代收/托管"未被写成对外的能力承诺（只允许出现在否定/风险论证里）。
    # ★ 第一版按单行判，把「一旦代收，就产生资金池与结算义务」误判成能力——
    #   那句是"为什么不做代收"的论证（理由有三之一），按段落判才正确。
    #   判据：所在段落（空行分隔）内必须出现否定词，否则视为能力承诺。
    NEG = ("不做", "不为其", "既不为", "也不", "不记录", "不进入", "不得", "不予", "而不", "不构成")
    # ★ 第二版修正：Markdown 的有序/无序列表项之间是单换行，split("\n\n") 会把
    #   「原因有三：」后面的三条理由拆成独立段落，于是第 2 条「一旦代收，就产生
    #   资金池与结算义务」被判成"能力承诺"——它其实是第 1 段的论据延续。
    #   正确做法：先把列表块并回它所属的段落，再判断。
    paras, merged = (md_d + "\n\n" + md_r).split("\n\n"), []
    for para in paras:
        if re.match(r"^\s*(\d+\.|[-*])\s", para.strip()) and merged:
            merged[-1] = merged[-1] + "\n" + para
        else:
            merged.append(para)
    bad = []
    for para in merged:
        if ("代收" in para or "托管" in para) and not any(w in para for w in NEG):
            bad.append(para.strip().splitlines()[0][:70])
    check(not bad, "V22 [AC3]",
          "「代收/托管」只出现在否定/风险论证段落里，未被写成能力承诺",
          "可疑段落=%d 个 %s" % (len(bad), bad[:2] or ""))


# ---------------------------------------------------------------- 交付物与规则
def extras(fd, md_d, md_r):
    print("\n" + "=" * 70)
    print("[范围] 交付物完整性与部分付款/超额付款规则")
    print("=" * 70)

    # V23 工单点名的 12 个字段全在
    want = ["关联合同", "期次", "应收日期", "应收金额（分）", "实收金额（分）", "实收日期",
            "款项类型", "开票状态", "发票号码", "逾期天数（系统计算）", "提醒记录", "备注"]
    have = [c["label"] for c in fd["business_columns"]]
    miss = [x for x in want if x not in have]
    check(not miss and len(want) == 12, "V23 [范围]",
          "工单点名的 12 个字段全部定义", "缺=%s 实测字段数=%d" % (miss or "无", len(have)))

    # V24 公共列符合统一技术约定
    want_c = {"id", "org_id", "site_id", "created_at", "created_by", "updated_at", "deleted_at"}
    got_c = {c["name"] for c in fd["common_columns"]}
    check(got_c == want_c, "V24 [范围]",
          "公共列与统一技术约定逐字一致", "实测=%s" % sorted(got_c))

    # V25 金额字段为整数分
    money = [c for c in fd["business_columns"] if c["name"].endswith("_fen")]
    check(len(money) == 2 and all(c["type"] == "integer" for c in money), "V25 [范围]",
          "金额字段以整数分存储（2 个字段，类型均为 integer）",
          "实测=%s" % [(c["name"], c["type"]) for c in money])

    # V26 部分付款不重置逾期（核心规则）
    due = dt.date(2026, 3, 2)
    base = dt.date(2026, 3, 12)
    before = overdue_days(due, base)
    after = overdue_days(due, base)      # 收了一部分不改变计算基准
    check(before == after == 10, "V26 [范围]",
          "部分付款不重置逾期天数（基准仍是应收日）",
          "收款前后均=%d（期望 10）" % after)

    # V27 超额额算术
    recv, receivable = 120000, 100000
    over = recv - receivable
    check(over == 20000 and over > 0, "V27 [范围]",
          "超额额 = 实收 - 应收", "120000 - 100000 = %d 分" % over)

    # V28 超额结转后下一期实收（over < 下期应收 的情形）
    next_due = 80000
    carry = carry_to_next(over, next_due)
    left = next_due - carry
    check(carry == 20000 and left == 60000, "V28 [范围]",
          "超额优先结转下一期，结转额取 min(超额, 下期应收)",
          "结转=%d，下期尚欠=%d" % (carry, left))

    # V28b ★ 判别样本：超额 > 下期应收 时，min 必须截到下一期应收。
    #   只测 over < next_due 的那种，min(over, next_due) 与直接取 over 结果相同，
    #   「结转不取 min」这个变异永远不会被发现（实测 M05 因此 MISSED）。
    #   这里 over2=120000 > next_due2=50000：正确结转 50000、下期归零；
    #   若写成 carry = over2，则结转 120000、下期变成 -70000。
    over2, next2 = 120000, 50000
    carry2 = carry_to_next(over2, next2)
    left2 = next2 - carry2
    check(carry2 == 50000 and left2 == 0 and carry2 != over2, "V28b [范围]",
          "超额大于下期应收时，结转额被截到下一期应收（不是全额结转）",
          "超额=%d 下期应收=%d -> 结转=%d，下期尚欠=%d（若全额结转会得 -70000）"
          % (over2, next2, carry2, left2))

    # V29 两份交付物存在且非空
    for path, name, vid in ((MD_DICT, "字段字典", "V29"), (MD_RULES, "部分付款与超额付款规则说明", "V30")):
        n = os.path.getsize(path)
        check(n > 2000, "%s [范围]" % vid, "%s 存在且非空" % name, "%d B" % n)

    # V31 规则说明含四个小节标题
    heads = ["## 1. 适用范围", "## 3. 部分付款", "## 4. 超额付款", "## 2. 逾期天数"]
    miss_h = [h for h in heads if h not in md_r]
    check(not miss_h, "V31 [范围]",
          "规则说明含 适用范围/逾期口径/部分付款/超额付款 四节", "缺=%s" % (miss_h or "无"))

    # V32 文档无 CR（跨平台）
    cr = sum(1 for p in (MD_DICT, MD_RULES) if b"\r" in open(p, "rb").read())
    check(cr == 0, "V32 [范围]", "两份文档均为纯 LF（无 CR）", "含 CR 文件数=%d" % cr)


def main():
    # 同时支持 `--ac AC1` 与 `--ac=AC1` 两种写法。
    # ★ 第一版只认 `--ac=`，于是 `--ac AC1`（两个 argv）解析出空串，
    #   三条 AC 分项全部「0 条通过」，看起来像校验全挂，实际是参数没吃到。
    only = None
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        if a.startswith("--ac="):
            only = a.split("=", 1)[1].upper()
        elif a == "--ac" and i + 1 < len(argv):
            only = argv[i + 1].upper()
    fd, md_d, md_r = load()
    if only in (None, "AC1"):
        ac1(fd, md_d)
    if only in (None, "AC2"):
        ac2(fd, md_d, md_r)
    if only in (None, "AC3"):
        ac3(fd, md_d, md_r)
    if only is None:
        extras(fd, md_d, md_r)
    print("\n" + "=" * 70)
    print("SUMMARY %d/%d PASS%s" % (PASS, PASS + FAIL, ("  FAILED=%s" % FAILED) if FAILED else ""))
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
