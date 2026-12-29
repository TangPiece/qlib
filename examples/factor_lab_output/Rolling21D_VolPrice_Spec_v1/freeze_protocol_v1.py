"""
Rolling21D_VolPrice_Training_Protocol_Freeze_v1 —— 冻结清单生成与校验（不实例化、不运行任何模型）。

依据 ChatGPT 冻结裁决（TRAINING_PROTOCOL_FREEZE_APPROVED = TRUE，TRAINING_AUTHORIZATION = FALSE）：
- 生成 FROZEN_PROTOCOL_MANIFEST.json：冻结版本内全部协议文件、qrun 配置、研究代码、评价代码、评价参照、
  dataset 配置与 Qlib 原生依赖源码的 sha256；
- 校验清单与 PROTOCOL_FINGERPRINTS.json 逐项一致、裁决中给出的三个指纹前缀一致、原生源码相对 commit 无改动。
冻结后任何训练前都应先运行本脚本的 --verify 模式：任一 sha256 变化即判定协议被改动。

运行（qlib 仓库根目录）：
    .venv/bin/python examples/factor_lab_output/Rolling21D_VolPrice_Spec_v1/freeze_protocol_v1.py          # 生成
    .venv/bin/python examples/factor_lab_output/Rolling21D_VolPrice_Spec_v1/freeze_protocol_v1.py --verify # 校验
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
QLIB_ROOT = OUT_DIR.parents[2]
MANIFEST = OUT_DIR / "FROZEN_PROTOCOL_MANIFEST.json"

# 冻结范围内的包内文件（协议正文、评价定义、研究模型、评价参照、dataset 配置、规格与架构文档）
FROZEN_FILES = [
    "TRAINING_PROTOCOL.md", "protocol_eval.py", "research_models.py", "oos_eval_reference.csv.gz",
    "experiment_A_dataset_config.json", "experiment_B_dataset_config.json", "FINAL_SPEC.md", "EXPB_ARCHITECTURE.md",
]
# ChatGPT 冻结裁决中点名的指纹前缀（必须与实际文件一致）
DECISION_PREFIXES = {"protocol_eval.py": "fc099797", "oos_eval_reference.csv.gz": "4f8bdc4b"}
DECISION_QLIB_COMMIT_PREFIX = "f4700caf"


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def collect() -> dict:
    """计算冻结范围内全部文件的 sha256（包内文件 + workflows/*.yaml + 原生依赖源码）。"""
    fp = json.loads((OUT_DIR / "PROTOCOL_FINGERPRINTS.json").read_text(encoding="utf-8"))
    files = {f: sha256_file(OUT_DIR / f) for f in FROZEN_FILES}
    files.update({f"workflows/{p.name}": sha256_file(p) for p in sorted((OUT_DIR / "workflows").glob("*.yaml"))})
    native = {s: sha256_file(QLIB_ROOT / s) for s in fp["native_sources"]}
    git = lambda *a: subprocess.run(["git", "-C", str(QLIB_ROOT), *a], capture_output=True, text=True).stdout.strip()  # noqa: E731
    return {"files": files, "native_sources": native, "qlib_git_commit": git("rev-parse", "HEAD"),
            "native_sources_dirty": bool(git("status", "--porcelain", "--", *fp["native_sources"])), "fp": fp}


def checks(cur: dict) -> dict:
    """冻结一致性检查：与 PROTOCOL_FINGERPRINTS.json 逐项一致 + 裁决指纹前缀 + 原生源码无改动。"""
    fp = cur["fp"]
    fp_files = {("workflows/" + k if k.endswith(".yaml") else k): v for k, v in fp["files"].items()}
    overlap = {k: cur["files"][k] == v for k, v in fp_files.items() if k in cur["files"]}
    return {
        "fingerprints_file_overlap_identical": all(overlap.values()) and len(overlap) == len(fp_files),
        "native_sources_identical_to_fingerprints": cur["native_sources"] == fp["native_sources"],
        "native_sources_clean_vs_commit": not cur["native_sources_dirty"],
        "decision_prefixes_match": all(cur["files"][k].startswith(v) for k, v in DECISION_PREFIXES.items()),
        "qlib_commit_matches_decision": cur["qlib_git_commit"].startswith(DECISION_QLIB_COMMIT_PREFIX),
        "n_workflows": sum(k.startswith("workflows/") for k in cur["files"]),
    }


def main() -> None:
    cur = collect()
    chk = checks(cur)
    ok = all(v for k, v in chk.items() if k != "n_workflows") and chk["n_workflows"] == 11
    if "--verify" in sys.argv:
        frozen = json.loads(MANIFEST.read_text(encoding="utf-8"))
        same = frozen["files"] == cur["files"] and frozen["native_sources"] == cur["native_sources"]
        print(json.dumps({"frozen_manifest_unchanged": same, "consistency_checks": chk, "ok": bool(ok and same)}, indent=2))
        sys.exit(0 if ok and same else 1)
    manifest = {
        "decision": "TRAINING_PROTOCOL_FREEZE_APPROVED = TRUE / TRAINING_AUTHORIZATION = FALSE",
        "frozen_version": "Final_Protocol_Clarification_v1",
        "qlib_git_commit": cur["qlib_git_commit"],
        "versions": cur["fp"]["versions"],
        "files": cur["files"],
        "native_sources": cur["native_sources"],
        "consistency_checks": chk,
        "all_pass": bool(ok),
        "change_control": "冻结后修改任何文件须先提交变更说明并经独立审查；不得以 OOS 表现为由修改协议",
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"all_pass": ok, "consistency_checks": chk, "n_files": len(cur["files"])}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
