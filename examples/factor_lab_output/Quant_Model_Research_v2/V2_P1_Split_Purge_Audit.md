# V2 P1 Split & Purge Audit

> 与 P0 成熟度/purge 对齐；数据实际末日锁定

- data_end_locked：**2026-12-04**
- aligned_with_p0：**True**

## 日历语义

2017–2026=历史开发；Historical OOS=2023–2026（非全新 OOS）；2027+ 前瞻确认

## 切分

```json
{
  "train": [
    "2017-01-01",
    "2020-12-31"
  ],
  "valid": [
    "2021-01-01",
    "2021-12-31"
  ],
  "is_holdout": [
    "2022-01-01",
    "2022-12-31"
  ],
  "historical_oos": [
    "2023-01-01",
    "2026-12-04"
  ]
}
```

## 段规则

```json
{
  "valid": "仅协议允许的早停/模型选择；不得用 Holdout/Historical OOS 调参",
  "is_holdout": "只预测、不调参、不早停选择",
  "historical_oos": "expanding window + 每窗 H20 退出日 purge；不作搜参/选模依据"
}
```

## Purge（对齐 P0）

```json
{
  "exit_date": "calendar[pos(signal_date) + 1 + H]",
  "H_primary": 20,
  "purge_if": "exit_date > maturity_cutoff 或超出日历",
  "full_window_cutoff": "2026-12-04",
  "expanding_window": "每个 Historical OOS 子窗的 maturity_cutoff = 该窗可用末日；训练侧亦按窗 purge"
}
```

- P0 全窗 H20 purge 交易日数：21

## Expanding Historical OOS

- 每窗训练截止后，对 H20 退出日 > 该窗 cutoff 的信号日 purge
- 不得用窗内/窗后表现回改超参或标签
