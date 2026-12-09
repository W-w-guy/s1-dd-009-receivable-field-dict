# 回款计划对象 · 字段字典（S1-DD-009）

本交付物是「回款计划」对象的字段字典与收付款规则说明，供后端按此建表、前端按此取字段、测试按此写断言。

## 交付内容

| 文件 | 内容 |
|---|---|
| `docs/field_dictionary.md` | 字段字典主文档：公共列 7 个、业务字段 12 个、2 组枚举共 7 个取值 |
| `docs/payment_rules.md` | 部分付款与超额付款规则说明，含逾期天数计算口径与示例 |
| `data/field_dict.json` | 机器可读的字段定义（`docs/field_dictionary.md` 由它生成，勿手改文档） |
| `tools/validate.py` | 逐条断言校验器，输出每条例子的实测取值 |
| `tools/selftest.py` | 变异自测：把交付件逐处改坏，确认校验器真的会变红 |
| `tools/build_docs.py` | 从 JSON 生成字段字典 Markdown，保证两处同源不漂移 |
| `tests/test_dict.py` | pytest 用例，覆盖同一批规则 |

## 运行与测试方法

环境：Python 3.11+，仅需标准库与 pytest（无第三方依赖）。

```bash
# 1. 一键全量（校验 + pytest + 变异自测 + 打包自洽 + 换行检查）
python verify.py

# 2. 只跑逐条校验（看每条例子的实测取值）
python tools/validate.py

# 3. 只跑 pytest（看 N passed）
python -m pytest -v tests/

# 4. 只跑变异自测（确认校验器不是恒为通过）
python tools/selftest.py

# 5. 改完 data/field_dict.json 后重新生成文档
python tools/build_docs.py
```

预期输出：`validate.py` 为 `SUMMARY 32/32 PASS`，`pytest` 为 `19 passed`，
`selftest.py` 为 `MUTATION PASS  CAUGHT 19 / MISSED 0 / INVALID 0 / WEAK 0`。

## 数据说明

本对象字段字典中的所有示例（合同号、金额、日期）均为虚构，无真实个人信息与企业信息，
详见 `DATA_PROVENANCE.md`。

## 对接点（供其他工单引用）

- 本对象的 `contract_id` 指向合同对象；合同作废时其下回款计划一并软删除。
- 本对象不实现收付款能力，只定义字段与规则；实际收款登记由收款单对象负责，回款计划只被其累加 `received_fen`。
- `overdue_days` 不落库，查询时由服务端按 `due_date` 与当前日期计算，前端不应缓存该值。
