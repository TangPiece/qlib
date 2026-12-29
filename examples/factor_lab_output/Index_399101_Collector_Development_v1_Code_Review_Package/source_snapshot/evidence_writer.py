"""EvidenceWriter：temp -> fsync -> SHA256 -> 最终 raw/manifest/parsed，禁止覆盖。"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Optional

from .isolation_guard import GuardDenied, IsolationGuard


class EvidenceError(RuntimeError):
    """证据写入失败。"""


class EvidenceWriter:
    """只追加/新建证据文件。所有写入经过 IsolationGuard。"""

    def __init__(self, guard: IsolationGuard, capture_root: Path):
        self.guard = guard
        self.capture_root = Path(capture_root)
        self.inject_fsync_fail = False
        self.inject_hash_mismatch = False
        self.inject_crash_after_raw = False
        self.inject_parsed_fail = False

    def sha256_bytes(self, data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    def raw_path(self, trade_date: str, capture_id: str, started_stamp: str, sha256: str) -> Path:
        # 目录规范要求文件名包含完整 SHA256，且不得短于前 16 位。
        name = f"detail_{capture_id}_{started_stamp}_{sha256}.json"
        return self.capture_root / "raw" / trade_date / name

    def manifest_path(self, trade_date: str, capture_id: str) -> Path:
        return self.capture_root / "manifest" / trade_date / f"{capture_id}.json"

    def parsed_path(self, trade_date: str, capture_id: str) -> Path:
        return self.capture_root / "parsed" / trade_date / f"{capture_id}.parquet"

    def commit_raw(self, trade_date: str, capture_id: str, started_stamp: str, raw_bytes: bytes) -> dict:
        """按临时文件提交 raw；失败不得留下成功语义。"""
        digest = self.sha256_bytes(raw_bytes)
        final_path = self.raw_path(trade_date, capture_id, started_stamp, digest)
        tmp_path = final_path.with_name(final_path.name + f".tmp.{capture_id}")
        if final_path.exists():
            raise EvidenceError("OVERWRITE_DENIED")
        if self.inject_fsync_fail:
            raise EvidenceError("DISK_WRITE_FAILED")
        # 同名临时文件若残留，视为未完成提交，不得覆盖后假装首次写入。
        if tmp_path.exists():
            raise EvidenceError("INCOMPLETE_TMP_EXISTS")
        self.guard.write_new_bytes(tmp_path, raw_bytes)
        tmp_digest = self.sha256_bytes(tmp_path.read_bytes())
        if self.inject_hash_mismatch:
            tmp_digest = "0" * 64
        if tmp_digest != digest:
            raise EvidenceError("SHA256_MISMATCH")
        # 同文件系统内以新建方式提交最终 raw。
        self.guard.write_new_bytes(final_path, tmp_path.read_bytes())
        final_digest = self.sha256_bytes(final_path.read_bytes())
        if final_digest != digest:
            raise EvidenceError("SHA256_MISMATCH")
        return {"path": str(final_path), "sha256": digest, "tmp_path": str(tmp_path)}

    def commit_manifest(self, trade_date: str, capture_id: str, manifest: dict) -> Path:
        path = self.manifest_path(trade_date, capture_id)
        payload = dict(manifest)
        payload["commit_status"] = "COMMITTED"
        data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        return self.guard.write_new_bytes(path, data)

    def commit_parsed_parquet(self, trade_date: str, capture_id: str, table_bytes: bytes) -> Path:
        if self.inject_parsed_fail:
            raise EvidenceError("PARSED_WRITE_FAILED")
        path = self.parsed_path(trade_date, capture_id)
        return self.guard.write_new_bytes(path, table_bytes)

    def detect_incomplete(self, trade_date: str) -> list:
        """识别半文件或未完成提交。"""
        findings = []
        raw_dir = self.capture_root / "raw" / trade_date
        man_dir = self.capture_root / "manifest" / trade_date
        parsed_dir = self.capture_root / "parsed" / trade_date
        if raw_dir.exists():
            for path in raw_dir.iterdir():
                if ".tmp." in path.name:
                    findings.append({"type": "TMP_RAW", "path": str(path)})
                elif path.suffix == ".json":
                    # 从文件名无法直接还原 capture_id 时，至少检查是否存在任意对应关系。
                    pass
        if man_dir.exists():
            for path in man_dir.glob("*.json"):
                try:
                    obj = json.loads(path.read_text(encoding="utf-8"))
                except Exception:
                    findings.append({"type": "MANIFEST_UNREADABLE", "path": str(path)})
                    continue
                if obj.get("commit_status") != "COMMITTED":
                    findings.append({"type": "MANIFEST_NOT_COMMITTED", "path": str(path)})
                raw_hash = obj.get("raw_payload_hash")
                capture_id = obj.get("capture_id")
                if raw_hash and capture_id:
                    matches = list((self.capture_root / "raw" / trade_date).glob(f"detail_{capture_id}_*.json"))
                    matches = [p for p in matches if ".tmp." not in p.name]
                    if not matches:
                        findings.append({"type": "RAW_MISSING_FOR_MANIFEST", "path": str(path)})
        # raw 存在但无任何 manifest
        if raw_dir.exists():
            finals = [p for p in raw_dir.glob("detail_*.json") if ".tmp." not in p.name]
            for path in finals:
                capture_id = self._capture_id_from_raw_name(path.name)
                if capture_id and not self.manifest_path(trade_date, capture_id).exists():
                    findings.append({"type": "RAW_WITHOUT_MANIFEST", "path": str(path), "capture_id": capture_id})
        if parsed_dir.exists():
            for path in parsed_dir.glob("*.parquet"):
                capture_id = path.stem
                man = self.manifest_path(trade_date, capture_id)
                if not man.exists():
                    findings.append({"type": "PARSED_WITHOUT_MANIFEST", "path": str(path)})
                else:
                    obj = json.loads(man.read_text(encoding="utf-8"))
                    if obj.get("status") != "SUCCESS_CAPTURED" and obj.get("decision") != "SUCCESS":
                        findings.append({"type": "PARSED_WITHOUT_SUCCESS", "path": str(path)})
        return findings

    def _capture_id_from_raw_name(self, name: str) -> Optional[str]:
        """从 raw 文件名还原 capture_id。公式为 399101_<date>_<attempt>_<utcstamp>。"""
        # detail_399101_2026-12-18_1_20261218T083000Z_<sha256>.json
        if not name.startswith("detail_") or not name.endswith(".json"):
            return None
        body = name[len("detail_") : -len(".json")]
        parts = body.split("_")
        # 399101, date, attempt, utcstamp, sha256
        if len(parts) < 5 or parts[0] != "399101":
            return None
        return "_".join(parts[:4])

    def append_review(self, record: dict) -> None:
        path = self.capture_root / "review_append.jsonl"
        self.guard.append_bytes(path, (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))
