# LightGBM Model Structure Audit

> 只读 model dump；不重训。

## 结论：`PASS`

## P1-A 模型
- num_trees（实际 boosting 轮/树数）: **1**
- Tree0 num_leaves: **31**；depth: **7**；n_splits: 30
- 是否单叶树: `False`（否 → 非常数叶 stump）
- num_features: 158（期望 Alpha158=158）
- 有 split 的特征数: 19
- uses_alpha158_effective_features: `True`

### Top15 gain
| alpha158 | gain | split |
|---|---:|---:|
| CORR30 | 14.3909 | 2 |
| CNTP60 | 5.64869 | 3 |
| CORR60 | 5.28778 | 3 |
| STD20 | 5.14981 | 1 |
| RSV30 | 4.54053 | 1 |
| BETA60 | 3.83495 | 2 |
| MIN30 | 2.11046 | 2 |
| QTLD30 | 2.06623 | 1 |
| IMAX60 | 1.93112 | 2 |
| VSUMN60 | 1.69028 | 2 |
| WVMA30 | 1.52013 | 2 |
| STD60 | 1.42993 | 2 |
| SUMP30 | 1.29184 | 1 |
| RSQR60 | 1.29156 | 1 |
| WVMA60 | 1.20832 | 1 |

## 各年度模型（P1-B）摘要
| model | trees | leaves(T0) | depth | feat_used |
|---|---:|---:|---:|---:|
| P1A_earlystop | 1 | 31 | 7 | 19 |
| LGBM_2023 | 1 | 31 | 8 | 21 |
| LGBM_2024 | 1 | 31 | 9 | 26 |
| LGBM_2025 | 1 | 31 | 9 | 25 |
| LGBM_2026 | 1 | 31 | 12 | 27 |

### 分裂特征索引（P1-A Tree0）
`[91, 25, 32, 102, 92, 27, 92, 102, 37, 61, 136, 141, 77, 77, 71, 91, 59, 51, 90, 92, 116, 95, 27, 152, 152, 51, 102, 142, 32, 141]`
