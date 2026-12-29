# V2 P1 Shared Handler Validation（DocAudit 补强）

## Fillna(0) 边界（已核实）

- **仅特征**：`Fillna(fields_group='feature', fill_value=0)`；标签不填 0
- **Inf**：`pandas.fillna` 不处理 Inf；Inf **不会**被静默当成 NaN 填成 0；本审计 Inf 计数 before=after
- **缺失统计**：Fillna 前后 nan_rate / zero_rate / full_row_rate 保留在审计 JSON
- **同一规则**：Holdout 2022 与 V2_2023…V2_2026 各窗均使用同一 Handler 规格

```json
{
  "fillna_source_uses_pandas_fillna_only": true,
  "fields_group": "feature",
  "fill_value": 0,
  "labels_untouched_by_fillna": true,
  "inf_cells_before": 0,
  "inf_cells_after": 0,
  "inf_not_silently_treated_as_nan": true,
  "missing_stats_retained_in_reports": true,
  "note": "Fillna 仅 df[feature].fillna(0)；Inf 保留；标签靠 DropnaLabel 丢行，不被 0 填充"
}
```

## 规则适用范围

```json
{
  "infer": "Fillna(fields_group=feature, fill_value=0)",
  "learn": "DropnaLabel",
  "no_CSZScoreNorm_label": true,
  "applies_to": [
    "P1-A train/valid",
    "Holdout 2022 predict",
    "V2_2023..V2_2026 train"
  ]
}
```

- holdout_parity_proven: **True**
- expanding_parity_proven: **True**
- p1a_parity_proven: **True**
