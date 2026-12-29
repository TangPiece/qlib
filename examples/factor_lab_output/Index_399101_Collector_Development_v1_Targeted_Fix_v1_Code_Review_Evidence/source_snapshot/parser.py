"""Parser：仅在成功提交 raw/manifest 后写 parsed 表。"""

from __future__ import annotations

from io import BytesIO
from typing import List

import pandas as pd


class Parser:
    """把成功名单转成 parquet 字节；code 固定 6 位。"""

    def to_parquet_bytes(
        self,
        *,
        asof_date: str,
        codes: List[str],
        retrieved_at: str,
        available_time: str,
        source: str,
        raw_payload_hash: str,
        capture_id: str,
    ) -> bytes:
        rows = []
        for code in codes:
            rows.append(
                {
                    "asof_date": asof_date,
                    "index_code": "399101",
                    "code": str(code).zfill(6),
                    "retrieved_at": retrieved_at,
                    "available_time": available_time,
                    "source": source,
                    "raw_payload_hash": raw_payload_hash,
                    "capture_id": capture_id,
                }
            )
        df = pd.DataFrame(rows)
        buf = BytesIO()
        df.to_parquet(buf, index=False)
        return buf.getvalue()
