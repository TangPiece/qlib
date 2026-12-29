# EvidenceWriter 事务状态与 recover 行为

## 提交顺序

1. 写 raw tmp（Guard，O_EXCL）。
2. 校验 tmp SHA256。
3. 新建最终 raw，禁止覆盖已有 raw。
4. 校验最终 raw SHA256。
5. 经 Guard 清理 tmp；清理失败保留 raw。
6. 成功路径再写 parsed，再写 manifest。

`commit_raw` 成功返回时 raw 已提交；即使 tmp 清理失败，也不把本次提交改判为未写 raw。

## recover 规则

- `RESIDUAL_TMP_AFTER_COMMIT`：清理或告警，保持 `SUCCESS_CAPTURED`。
- 重复 recover：成功日状态保持。
- `RAW_WITHOUT_MANIFEST` / `TMP_RAW` / `HASH_MISMATCH` / `MANIFEST_WITHOUT_PARSED`：可识别；若当日已是成功，则改记 `DAY_FAILED`。
- 半提交不得升格为成功。

## 定点测试事实

| 测试 | 结果 |
|---|---|
| FIX-02-01 成功后残留 tmp 并 recover | PASS，成功不降级，raw/manifest 哈希不变 |
| FIX-02-02 清理成功 | PASS |
| FIX-02-03 清理失败 | PASS，成功保持，tmp 残留 |
| FIX-02-01 含重复 recover | PASS |
| FIX-02-04 RAW_WITHOUT_MANIFEST | PASS，触发结果 `INCOMPLETE` |
| FIX-02-05 仅 TMP_RAW | PASS |
| FIX-02-06 parsed 失败 | PASS，状态 `RETRY_WAIT`，未记成功 |
| FIX-02-07 哈希不一致 | PASS，`HASH_MISMATCH`，成功日 recover 后为 `DAY_FAILED` |
| FIX-02-08 DUPLICATE 独立 raw | PASS，判定 `DUPLICATE`，两份 raw 保留，首份哈希不变 |
