"""EvidenceWriter：temp -> fsync -> SHA256 -> 最终 raw/manifest/parsed，禁止覆盖。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Optional

from .isolation_guard import GuardDenied, IsolationGuard


class EvidenceError(RuntimeError):
    """证据写入失败。"""


class EvidenceWriter:
    """只追加/新建证据文件。读写都经过 IsolationGuard。"""

    def __init__(self, guard: IsolationGuard, capture_root: Path):
        self.guard = guard
        self.capture_root = Path(capture_root)
        self.inject_fsync_fail = False
        self.inject_hash_mismatch = False
        self.inject_crash_after_raw = False
        self.inject_crash_during_parsed = False
        self.inject_crash_during_manifest = False
        self.inject_parsed_fail = False
        self.inject_tmp_cleanup_fail = False
        self.last_tmp_cleanup = None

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

    def _read(self, path: Path) -> bytes:
        return self.guard.read_bytes(path)

    def commit_raw(self, trade_date: str, capture_id: str, started_stamp: str, raw_bytes: bytes) -> dict:
        """按临时文件提交 raw；失败不得留下成功语义。"""
        digest = self.sha256_bytes(raw_bytes)
        final_path = self.raw_path(trade_date, capture_id, started_stamp, digest)
        tmp_path = final_path.with_name(final_path.name + f".tmp.{capture_id}")
        if self.guard.exists_nofollow(final_path):
            raise EvidenceError("OVERWRITE_DENIED")
        if self.inject_fsync_fail:
            raise EvidenceError("DISK_WRITE_FAILED")
        # 同名临时文件若残留，视为未完成提交，不得覆盖后假装首次写入。
        if self.guard.exists_nofollow(tmp_path):
            raise EvidenceError("INCOMPLETE_TMP_EXISTS")
        self.guard.write_new_bytes(tmp_path, raw_bytes)
        tmp_bytes = self.guard.read_bytes(tmp_path)
        tmp_digest = self.sha256_bytes(tmp_bytes)
        if self.inject_hash_mismatch:
            tmp_digest = "0" * 64
        if tmp_digest != digest:
            raise EvidenceError("SHA256_MISMATCH")
        # 提交最终 raw 必须使用刚从 Guard fd 读出的字节，避免路径替换后校验对象不一致。
        self.guard.write_new_bytes(final_path, tmp_bytes)
        final_digest = self.sha256_bytes(self.guard.read_bytes(final_path))
        if final_digest != digest:
            raise EvidenceError("SHA256_MISMATCH")
        # 最终 raw 已提交后，残留 tmp 只允许经 Guard 清理或隔离，不得改写 raw。
        cleanup = self.cleanup_tmp(tmp_path)
        return {"path": str(final_path), "sha256": digest, "tmp_path": str(tmp_path), "tmp_cleanup": cleanup}

    def cleanup_tmp(self, tmp_path: Path) -> dict:
        """清理已提交事务的临时文件；失败时保留 raw 并返回残留状态。"""
        result = {"path": str(tmp_path), "cleaned": False, "residual": False, "error": None}
        if self.inject_tmp_cleanup_fail:
            result["residual"] = self.guard.exists_nofollow(tmp_path)
            result["error"] = "TMP_CLEANUP_FAILED"
            self.last_tmp_cleanup = result
            return result
        try:
            if self.guard.exists_nofollow(tmp_path):
                self.guard.unlink_tmp(tmp_path)
            result["cleaned"] = not self.guard.exists_nofollow(tmp_path)
            result["residual"] = self.guard.exists_nofollow(tmp_path)
        except Exception as exc:
            result["residual"] = self.guard.exists_nofollow(tmp_path)
            result["error"] = f"TMP_CLEANUP_FAILED:{exc}"
        self.last_tmp_cleanup = result
        return result

    def commit_manifest(self, trade_date: str, capture_id: str, manifest: dict) -> Path:
        if self.inject_crash_during_manifest:
            raise EvidenceError("CRASH_DURING_MANIFEST")
        path = self.manifest_path(trade_date, capture_id)
        payload = dict(manifest)
        payload["commit_status"] = "COMMITTED"
        data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        return self.guard.write_new_bytes(path, data)

    def commit_parsed_parquet(self, trade_date: str, capture_id: str, table_bytes: bytes) -> Path:
        if self.inject_parsed_fail:
            raise EvidenceError("PARSED_WRITE_FAILED")
        if self.inject_crash_during_parsed:
            raise EvidenceError("CRASH_DURING_PARSED")
        path = self.parsed_path(trade_date, capture_id)
        return self.guard.write_new_bytes(path, table_bytes)

    def _list_names(self, directory: Path) -> list:
        """枚举必须走 Guard 目录 fd，禁止 Path.glob/iterdir 旁路。"""
        return self.guard.listdir_nofollow(directory)

    def detect_incomplete(self, trade_date: str) -> list:
        """识别半文件或未完成提交。"""
        findings = []
        raw_dir = self.capture_root / "raw" / trade_date
        man_dir = self.capture_root / "manifest" / trade_date
        parsed_dir = self.capture_root / "parsed" / trade_date
        raw_names = self._list_names(raw_dir)
        for name in raw_names:
            path = raw_dir / name
            if ".tmp." in name:
                findings.append(self._classify_tmp(trade_date, path))
            elif name.endswith(".json"):
                mismatch = self._hash_mismatch_finding(path)
                if mismatch:
                    findings.append(mismatch)
        for name in self._list_names(man_dir):
            if not name.endswith(".json"):
                continue
            path = man_dir / name
            try:
                obj = json.loads(self.guard.read_bytes(path).decode("utf-8"))
            except Exception:
                findings.append({"type": "MANIFEST_UNREADABLE", "path": str(path), "blocking": True})
                continue
            if obj.get("commit_status") != "COMMITTED":
                findings.append({"type": "MANIFEST_NOT_COMMITTED", "path": str(path), "blocking": True})
            raw_hash = obj.get("raw_payload_hash")
            capture_id = obj.get("capture_id")
            if raw_hash and capture_id:
                matches = [
                    n for n in raw_names
                    if n.startswith(f"detail_{capture_id}_") and n.endswith(".json") and ".tmp." not in n
                ]
                if not matches:
                    findings.append({"type": "RAW_MISSING_FOR_MANIFEST", "path": str(path), "capture_id": capture_id, "blocking": True})
            if capture_id and (obj.get("status") == "SUCCESS_CAPTURED" or obj.get("decision") == "SUCCESS"):
                if not self.guard.exists_nofollow(self.parsed_path(trade_date, capture_id)):
                    findings.append({"type": "MANIFEST_WITHOUT_PARSED", "path": str(path), "capture_id": capture_id, "blocking": True})
        finals = [n for n in raw_names if n.startswith("detail_") and n.endswith(".json") and ".tmp." not in n]
        for name in finals:
            path = raw_dir / name
            capture_id = self._capture_id_from_raw_name(name)
            if capture_id and not self.guard.exists_nofollow(self.manifest_path(trade_date, capture_id)):
                findings.append({"type": "RAW_WITHOUT_MANIFEST", "path": str(path), "capture_id": capture_id, "blocking": True})
        for name in self._list_names(parsed_dir):
            if not name.endswith(".parquet"):
                continue
            path = parsed_dir / name
            capture_id = path.stem
            man = self.manifest_path(trade_date, capture_id)
            if not self.guard.exists_nofollow(man):
                findings.append({"type": "PARSED_WITHOUT_MANIFEST", "path": str(path), "capture_id": capture_id, "blocking": True})
            else:
                obj = json.loads(self.guard.read_bytes(man).decode("utf-8"))
                if obj.get("status") != "SUCCESS_CAPTURED" and obj.get("decision") != "SUCCESS":
                    findings.append({"type": "PARSED_WITHOUT_SUCCESS", "path": str(path), "blocking": True})
        return findings

    def _classify_tmp(self, trade_date: str, path: Path) -> dict:
        """区分未完成 tmp 与成功提交后的无害残留 tmp。"""
        name = path.name
        capture_id = None
        if ".tmp." in name:
            capture_id = name.split(".tmp.", 1)[1]
        final_exists = False
        manifest_success = False
        parsed_exists = False
        if capture_id:
            raw_dir = self.capture_root / "raw" / trade_date
            finals = [
                n for n in self._list_names(raw_dir)
                if n.startswith(f"detail_{capture_id}_") and n.endswith(".json") and ".tmp." not in n
            ]
            final_exists = bool(finals)
            man = self.manifest_path(trade_date, capture_id)
            if self.guard.exists_nofollow(man):
                try:
                    obj = json.loads(self.guard.read_bytes(man).decode("utf-8"))
                    manifest_success = obj.get("status") == "SUCCESS_CAPTURED" or obj.get("decision") == "SUCCESS"
                except Exception:
                    manifest_success = False
            parsed_exists = self.guard.exists_nofollow(self.parsed_path(trade_date, capture_id))
        if final_exists and manifest_success and parsed_exists:
            return {"type": "RESIDUAL_TMP_AFTER_COMMIT", "path": str(path), "capture_id": capture_id, "blocking": False}
        return {"type": "TMP_RAW", "path": str(path), "capture_id": capture_id, "blocking": True}

    def _hash_mismatch_finding(self, path: Path) -> Optional[dict]:
        """最终 raw 内容哈希必须与文件名中的 SHA256 一致。"""
        capture_id = self._capture_id_from_raw_name(path.name)
        if not capture_id:
            return None
        digest = self.sha256_bytes(self.guard.read_bytes(path))
        if digest not in path.name:
            return {"type": "HASH_MISMATCH", "path": str(path), "capture_id": capture_id, "blocking": True}
        return None

    def blocking_findings(self, trade_date: str) -> list:
        """只返回会阻断对应事务成功状态的未完成项。"""
        return [item for item in self.detect_incomplete(trade_date) if item.get("blocking", True) and item.get("type") != "RESIDUAL_TMP_AFTER_COMMIT"]

    def _capture_id_from_raw_name(self, name: str) -> Optional[str]:
        """从 raw 文件名还原 capture_id。公式为 399101_<date>_<attempt>_<utcstamp>。"""
        if not name.startswith("detail_") or not name.endswith(".json"):
            return None
        body = name[len("detail_") : -len(".json")]
        parts = body.split("_")
        if len(parts) < 5 or parts[0] != "399101":
            return None
        return "_".join(parts[:4])

    def append_review(self, record: dict) -> None:
        path = self.capture_root / "review_append.jsonl"
        self.guard.append_bytes(path, (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))
