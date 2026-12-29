# V2 P1 Model Interface Audit

> Quant_Model_Research_v2 ｜ phase=P1_Freeze ｜ 不训练

## 范围

- 仅 Ridge / LightGBM / DoubleEnsemble
- 暂不加入 XGB / CatBoost / MLP / GRU / LSTM

## 1. Ridge（LinearModel）

| 项 | 值 |
|---|---|
| 类名 | `LinearModel` |
| 模块 | `qlib.contrib.model.linear` |
| 构造 | `(self, estimator='ols', alpha=0.0, fit_intercept=False, include_valid: bool = False)` |
| fit | `(self, dataset: qlib.data.dataset.DatasetH, reweighter: qlib.data.dataset.weight.Reweighter = None)` |
| Ridge 入口 | `estimator='ridge' → sklearn.linear_model.Ridge` |
| 额外 dropna | `True` |
| Gate | **PASS** |

## 2. LightGBM（LGBModel）

| 项 | 值 |
|---|---|
| 类名 | `LGBModel` |
| 模块 | `qlib.contrib.model.gbdt` |
| lightgbm | `4.7.0` ｜ platform `darwin` |
| 构造 | `(self, loss='mse', early_stopping_rounds=50, num_boost_round=1000, **kwargs)` |
| fit | `(self, dataset: qlib.data.dataset.DatasetH, num_boost_round=None, early_stopping_rounds=None, verbose_eval=20, evals_result=None, reweighter=None, **kwargs)` |
| num_threads | requested=`-1` → effective=`1` （darwin_force=True） |
| Gate | **PASS** |

## 3. DoubleEnsemble（DEnsembleModel）

| 项 | 值 |
|---|---|
| 存在 | `True` ｜ importable=`True` |
| 类名 | `DEnsembleModel` |
| 模块 | `qlib.contrib.model.double_ensemble` |
| 依赖 | `lightgbm（base_model='gbm'）` |
| 构造 | `(self, base_model='gbm', loss='mse', num_models=6, enable_sr=True, enable_fs=True, alpha1=1.0, alpha2=1.0, bins_sr=10, bins_fs=5, decay=None, sample_ratios=None, sub_weights=None, epochs=100, early_stopping_rounds=None, **kwargs)` |
| fit | `(self, dataset: qlib.data.dataset.DatasetH)` |
| darwin 强制 num_threads | `False` |
| status | `AVAILABLE` |
| Gate | **PASS** |

**Caveat**：DEnsembleModel 不像 LGBModel 在 darwin 强制 num_threads=1；若 yaml 传入 num_threads>1，本机训练可能触发 libomp 双链接 SIGSEGV。P2 前须冻结 effective num_threads=1（或等价包装），不静默换模型。

## 4. 共用 Dataset / Handler / 标签

```json
{
  "dataset_class": "DatasetH",
  "dataset_module": "qlib.data.dataset",
  "handler_class": "Alpha158",
  "handler_module": "qlib.contrib.data.handler",
  "label_column_contract": "单一 label 列（建议名 LABEL0 / H20_B）；多标签不被 LGB/DE 支持",
  "can_share_same_handler_label_split_filter_metrics": true,
  "caveats": [
    "不得因模型改数据口径；处理器与过滤须在 Dataset/Handler 层统一冻结",
    "LinearModel.fit 额外整行 dropna → 若不在 Handler 侧统一处理，样本集合会与 LGB/DE 不一致",
    "DEnsembleModel.fit 强制要求 valid 段存在；Ridge/LGB 可无 valid（LGB valid 可选）",
    "评价：日截面 IC/RankIC 等须在模型外统一计算，不进模型类"
  ],
  "gate_note": "接口层可共用；样本 parity 见 Data Parity 审计"
}
```

## 约束

- Paper=NO，Live=NO，training_authorized=false
- 不得因模型改数据口径
