# V2 P1 Data Parity Audit

> 三模型必须共用同一 Dataset/Handler/标签/切分/过滤；本审计定位样本集合不一致风险

## 结论摘要

- 默认口径下会否样本不一致：**True**
- Gate：**PASS** — parity 风险已审计并给出统一 Handler 冻结草案；未批准前不得训练

## Alpha158 默认处理器

```json
{
  "infer_processors": [],
  "learn_processors": [
    {
      "class": "DropnaLabel"
    },
    {
      "class": "CSZScoreNorm",
      "kwargs": {
        "fields_group": "label"
      }
    }
  ],
  "source": "qlib/contrib/data/handler.py Alpha158 / _DEFAULT_LEARN_PROCESSORS"
}
```

## 模型侧 NA 行为

```json
{
  "Ridge_LinearModel": "fit 内 dropna() 全列",
  "LightGBM_LGBModel": "保留 feature NaN",
  "DoubleEnsemble_DEnsembleModel": "保留 feature NaN"
}
```

## 风险清单

### R1_linear_extra_dropna（severity=high）

LinearModel.fit 对 feature+label 整行 dropna；LGBModel/DEnsembleModel 把 feature NaN 交给 LightGBM。同一 Handler 输出下 Ridge 训练样本 ⊂ LGB/DE 训练样本。

**缓解**：Handler learn/infer 统一：DropnaLabel + 特征侧 Fillna(fields_group=feature, fill_value=0) 或先 DropnaCols/完整特征行过滤；并在 Ridge 前保证无特征 NaN，使三模型样本索引一致。

### R2_default_alpha158_no_feature_fillna（severity=high）

Alpha158 默认 infer_processors=[]，官方 LGB/DE Alpha158 yaml 亦未加 Fillna；官方 Linear Alpha158 yaml 却用 RobustZScoreNorm+Fillna。若按各官方 yaml 照搬，特征预处理本身已不一致。

**缓解**：V2 冻结一份共享 data_handler_config，三模型只换 model.kwargs。

### R3_label_cszscore_vs_raw_h20b（severity=medium）

Alpha158 默认 learn_processors 含 CSZScoreNorm(label)。H20_B 已是截面去均值；再 CSZScore 会改变量纲。须明确：训练标签用 raw H20_B 还是再 CSZScore/CSRankNorm。

**缓解**：建议冻结：learn_processors=[DropnaLabel] 仅；不对 H20_B 再 CSZScore（除非 ChatGPT 明确批准）。评价用原始 H20_A/H20_B 计算 IC，与训练标签变换解耦。

### R4_de_requires_valid（severity=low）

DEnsembleModel.fit 强制 prepare(['train','valid'])；段定义须含 valid。

**缓解**：统一 segments 含 valid=2021；Holdout/OOS 不进早停。

### R5_de_darwin_threads（severity=high）

DEnsembleModel 不像 LGBModel 在 darwin 强制 num_threads=1；若 yaml 传入 num_threads>1，本机训练可能触发 libomp 双链接 SIGSEGV。P2 前须冻结 effective num_threads=1（或等价包装），不静默换模型。

**缓解**：冻结 DE kwargs num_threads=1（darwin/全平台一致）；不改类名、不换模型。

## 共享 Handler 冻结草案（待批准）

```json
{
  "instruments": "csi300",
  "infer_processors": [
    {
      "class": "ProcessInf",
      "kwargs": {}
    },
    {
      "class": "Fillna",
      "kwargs": {
        "fields_group": "feature",
        "fill_value": 0
      }
    }
  ],
  "learn_processors": [
    {
      "class": "DropnaLabel"
    }
  ],
  "rationale": "Fillna 特征 → 消除 Ridge 额外 dropna 与 LGB/DE 的样本差；DropnaLabel → 三模型共同丢弃未成熟/缺失标签。",
  "pending_chatgpt_approval": true
}
```
