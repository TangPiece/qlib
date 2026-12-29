# R05 原始测试运行证据

本包未重跑 V4 测试，也未重建新的运行日志。

## 核查结果

1. V4 测试脚本 tests/run_targeted_fix_v4.py 545-547：stdout 只打印摘要 JSON 和 FAILS 列表，不逐项打印 26 条结果。逐项结果由同一次运行写入 TEST_REPORT_TARGETED_FIX_V4.json。
2. 当前终端目录中没有该次运行的原始 stdout/stderr 文件。
3. 会话记录中保留了该次命令的摘要输出：exit code 0，耗时 3307 ms，内容为 26 PASS / 0 FAIL 的摘要和 `FAILS []`。这是会话捕获，不是包内原始日志文件。
4. 包内 TEST_RUN.log 内容与该摘要一致，但 v4 报告已写明：该文件由测试报告摘要重建，不是现场 stdout 原文。
5. 因此：
   - 原始进程退出码：会话记录为 0；包内没有独立保存的退出码文件
   - 实际运行命令：会话记录为直接运行 tests/run_targeted_fix_v4.py
   - 逐项结果：仅 TEST_REPORT_TARGETED_FIX_V4.json
   - 包内 TEST_RUN.log：重建摘要，不得称为现场 stdout

## 标记

ORIGINAL_TEST_OUTPUT_NOT_AVAILABLE

说明：原始终端日志文件当前不可得。会话捕获只证明当时摘要 stdout 与退出码，不能替代逐项原始运行记录。本包没有把重建日志改称为原始日志。

本项：REVIEW_PENDING。测试实现与 JSON 报告可核对，原始运行记录不完整。
