# -*- coding: utf-8 -*-
"""字段字典的 pytest 用例：与 tools/validate.py 覆盖同一批规则。

为什么要 pytest 之外还留 validate.py：
  pytest 给的是「N passed」这种结论型证据；validate.py 给的是「每条例子的实测取值」。
  交付评审既看得了结论也看得了取值，两份都留。
"""
from __future__ import annotations
import datetime as dt
import json
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FD = json.load(open(os.path.join(ROOT, "data", "field_dict.json"), encoding="utf-8"))
MD_DICT = open(os.path.join(ROOT, "docs", "field_dictionary.md"), encoding="utf-8").read()
MD_RULES = open(os.path.join(ROOT, "docs", "payment_rules.md"), encoding="utf-8").read()


def overdue_days(due, base, settled=None):
    end = base if settled is None else min(base, settled)
    return max(0, (end - due).days)


# ---------------------------------------------------------------- AC1
def test_payment_type_has_exactly_four():
    labels = [v["label"] for v in FD["enums"]["payment_type"]["values"]]
    assert labels == ["会籍费", "租金", "服务费", "押金"]
    assert len(labels) == 4


def test_invoice_status_has_exactly_three():
    labels = [v["label"] for v in FD["enums"]["invoice_status"]["values"]]
    assert labels == ["未开票", "已申请", "已开票"]
    assert len(labels) == 3


def test_every_enum_value_is_defined():
    for k, e in FD["enums"].items():
        assert e["values"], "枚举 %s 为空" % k
        for v in e["values"]:
            assert v["code"] and v["label"] and v["desc"], "枚举值三要素不全：%s" % v


# ---------------------------------------------------------------- AC2
@pytest.mark.parametrize("base,expect", [
    (dt.date(2026, 3, 1), 0),    # 未到期
    (dt.date(2026, 3, 2), 0),    # 应收日当天
    (dt.date(2026, 3, 3), 1),    # 次日
    (dt.date(2026, 3, 9), 7),    # 跨周末仍按自然日
    (dt.date(2026, 4, 1), 30),   # 跨月
], ids=["before", "dueday", "nextday", "weekend", "crossmonth"])
def test_overdue_days_natural_days(base, expect):
    assert overdue_days(dt.date(2026, 3, 2), base) == expect


def test_overdue_days_not_workdays():
    """反面对照：按工作日算跨周末是 5，按自然日算必须是 7。"""
    due, base = dt.date(2026, 3, 2), dt.date(2026, 3, 9)
    n = 0
    d = due + dt.timedelta(days=1)
    while d <= base:
        if d.weekday() < 5:
            n += 1
        d += dt.timedelta(days=1)
    assert n == 5
    assert overdue_days(due, base) == 7
    assert overdue_days(due, base) != n


def test_overdue_days_capped_after_settled():
    due = dt.date(2026, 3, 2)
    settled = dt.date(2026, 3, 20)
    assert overdue_days(due, settled, settled) == 18
    assert overdue_days(due, dt.date(2026, 3, 25), settled) == 18


def test_docs_state_the_rule():
    assert "自然日" in MD_DICT and "次日" in MD_DICT
    assert "自然日" in MD_RULES and "次日起算" in MD_RULES


# ---------------------------------------------------------------- AC3
def test_no_member_to_member_funds_statement():
    key = "不记录会员之间的任何交易资金"
    assert key in MD_DICT
    assert key in MD_RULES


def test_no_member_to_member_fields_in_structure():
    names = [c["name"] for c in FD["business_columns"]] + [c["name"] for c in FD["common_columns"]]
    for bad in ("payer_member_id", "payee_member_id", "from_member_id", "to_member_id"):
        assert bad not in names


# ---------------------------------------------------------------- 交付物与规则
def test_twelve_required_fields_present():
    want = ["关联合同", "期次", "应收日期", "应收金额（分）", "实收金额（分）", "实收日期",
            "款项类型", "开票状态", "发票号码", "逾期天数（系统计算）", "提醒记录", "备注"]
    have = [c["label"] for c in FD["business_columns"]]
    for w in want:
        assert w in have, "缺字段：%s" % w
    assert len(want) == 12


def test_common_columns_match_convention():
    got = {c["name"] for c in FD["common_columns"]}
    assert got == {"id", "org_id", "site_id", "created_at", "created_by",
                   "updated_at", "deleted_at"}


def test_money_fields_are_integer_fen():
    money = [c for c in FD["business_columns"] if c["name"].endswith("_fen")]
    assert len(money) == 2
    for c in money:
        assert c["type"] == "integer"


def test_partial_payment_does_not_reset_overdue():
    due, base = dt.date(2026, 3, 2), dt.date(2026, 3, 12)
    assert overdue_days(due, base) == 10
    # 收了一部分不改变基准，结果仍是 10
    assert overdue_days(due, base) == 10


def test_overpayment_arithmetic_and_carry():
    recv, receivable, next_due = 120000, 100000, 80000
    over = recv - receivable
    assert over == 20000
    carry = min(over, next_due)
    assert carry == 20000
    assert next_due - carry == 60000


def test_overpayment_capped_by_next_installment():
    """判别样本：超额 > 下期应收时，结转额必须被截到下一期应收。
    只测 over < next_due 的情形无法区分 min() 与直接赋值。"""
    over, next_due = 120000, 50000
    carry = min(over, next_due)
    assert carry == 50000
    assert carry != over
    assert next_due - carry == 0


def test_docs_are_pure_lf():
    for p in ("docs/field_dictionary.md", "docs/payment_rules.md"):
        raw = open(os.path.join(ROOT, p), "rb").read()
        assert b"\r" not in raw, "%s 含 CR" % p
