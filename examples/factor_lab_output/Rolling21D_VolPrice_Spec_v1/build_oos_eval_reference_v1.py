"""
冻结 OOS 评价参照（R06）：按 SignalRecord.generate_label 完全相同的方式（DatasetH.prepare("test", "label", DK_R)）
取实验 A 冻结配置下的 test 段原始复权标签，落盘 oos_eval_reference.csv.gz（datetime, instrument, label, label_valid）。
只读取标签与有效性用于后续对齐断言；不涉及任何模型、预测或 IC 计算，不输出任何标签统计。

运行（qlib 仓库根目录）：
    .venv/bin/python examples/factor_lab_output/Rolling21D_VolPrice_Spec_v1/build_oos_eval_reference_v1.py
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np

OUT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT_DIR))


def main() -> None:
    import qlib
    from qlib.config import REG_CN
    from qlib.data.dataset.handler import DataHandlerLP
    from qlib.utils import init_instance_by_config

    import protocol_eval as pe

    qlib.init(provider_uri="~/.qlib/qlib_data/cn_data", region=REG_CN)
    out = {}
    labels = {}
    for exp in ("A", "B"):
        cfg = json.loads((OUT_DIR / f"experiment_{exp}_dataset_config.json").read_text(encoding="utf-8"))
        ds = init_instance_by_config(cfg)
        lab = ds.prepare("test", col_set="label", data_key=DataHandlerLP.DK_R)  # 与 SignalRecord.generate_label 相同
        labels[exp] = lab.iloc[:, 0].sort_index()
    a, b = labels["A"], labels["B"]
    out["A_B_label_identical"] = bool(a.index.equals(b.index) and np.array_equal(a.to_numpy(), b.to_numpy(), equal_nan=True))

    df = a.rename("label").to_frame()
    df.index = df.index.set_names(["datetime", "instrument"])
    df["label_valid"] = df["label"].notna().astype(int)
    path = OUT_DIR / "oos_eval_reference.csv.gz"
    df.reset_index().to_csv(path, index=False, float_format="%.9g", compression={"method": "gzip", "mtime": 0})

    # 回读校验：float32 往返无损、计数与预注册常量一致
    ref = pe.load_reference(path)
    out.update(
        {
            "rows": int(len(ref)),
            "valid_rows": int(ref["label_valid"].sum()),
            "invalid_rows": int((ref["label_valid"] == 0).sum()),
            "signal_days": int(ref.index.get_level_values("datetime").nunique()),
            "keys_unique": bool(ref.index.is_unique),
            "float32_roundtrip_exact": bool(np.array_equal(ref["label"].to_numpy(), df["label"].astype("float32").to_numpy(), equal_nan=True)),
            "matches_expected_constants": int(len(ref)) == pe.EXPECTED["pred_rows"]
            and int(ref["label_valid"].sum()) == pe.EXPECTED["valid_label_rows"]
            and int((ref["label_valid"] == 0).sum()) == pe.EXPECTED["invalid_label_rows"]
            and int(ref.index.get_level_values("datetime").nunique()) == pe.EXPECTED["signal_days"],
            "first_last_signal_date": [str(ref.index.get_level_values("datetime").min().date()), str(ref.index.get_level_values("datetime").max().date())],
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    )
    (OUT_DIR / "OOS_EVAL_REFERENCE.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
