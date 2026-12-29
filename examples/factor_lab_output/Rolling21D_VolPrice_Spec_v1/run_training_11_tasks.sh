#!/usr/bin/env bash
# Rolling21D_VolPrice 冻结协议训练执行器（START_ROLLING21D_VOLPRICE_TRAINING_11_TASKS）。
# 只按冻结顺序串行调用 Qlib 原生 qrun，不含任何自制训练 / 回测逻辑：
#   A_Ridge → A_LightGBM seed0..4 → B_LSTM seed0..4，每个任务只运行一次。
# 每个任务开始前校验冻结清单 sha256；校验失败或任务失败立即中止（后续任务不启动），
# 失败 recorder 保留不删，修复须走变更说明 + 独立审查流程。
# 运行过程中不读取、不分析任何 OOS 指标；只记录退出码与耗时到 RUN_LOG.jsonl。
set -u

QLIB_ROOT="/Users/900game/Desktop/ai/qlib"
PKG="$QLIB_ROOT/examples/factor_lab_output/Rolling21D_VolPrice_Spec_v1"
PY="$QLIB_ROOT/.venv/bin/python"
QRUN="$QLIB_ROOT/.venv/bin/qrun"
EXP_NAME="Rolling21D_VolPrice_v1"   # 冻结协议约定的实验名（qrun 运行参数，不改冻结文件）
LOG_DIR="$PKG/run_logs"
RUN_LOG="$PKG/RUN_LOG.jsonl"
FORWARD_DIR="/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1"

TASKS=(A_Ridge A_LightGBM_seed0 A_LightGBM_seed1 A_LightGBM_seed2 A_LightGBM_seed3 A_LightGBM_seed4
       B_LSTM_seed0 B_LSTM_seed1 B_LSTM_seed2 B_LSTM_seed3 B_LSTM_seed4)

mkdir -p "$LOG_DIR"
cd "$QLIB_ROOT" || exit 2

# 追加一行 JSON 事件日志
log_event() { printf '{"time":"%s","task":"%s","event":"%s","detail":"%s"}\n' "$(date '+%Y-%m-%dT%H:%M:%S')" "$1" "$2" "$3" >> "$RUN_LOG"; }

# 执行前确认 Forward 未改
if ! (cd "$FORWARD_DIR" && shasum -c --quiet /tmp/ep_forward_before.sha >/dev/null 2>&1); then
  log_event "-" "ABORT" "forward_changed_before_run"; exit 3
fi
log_event "-" "START_ALL" "forward_unchanged"

for t in "${TASKS[@]}"; do
  # 每个任务开始前校验冻结清单；任何 sha256 变化即中止
  if ! "$PY" "$PKG/freeze_protocol_v1.py" --verify > "$LOG_DIR/${t}.verify.json" 2>&1; then
    log_event "$t" "ABORT" "freeze_manifest_verify_failed"; exit 4
  fi
  log_event "$t" "VERIFY_OK" "freeze_manifest_unchanged"
  start=$(date +%s)
  log_event "$t" "QRUN_START" "workflows/${t}.yaml"
  "$QRUN" "$PKG/workflows/${t}.yaml" --experiment_name "$EXP_NAME" > "$LOG_DIR/${t}.log" 2>&1
  rc=$?
  dur=$(( $(date +%s) - start ))
  if [ $rc -ne 0 ]; then
    # 失败即停：不启动后续任务，不重试，不删除 recorder
    log_event "$t" "QRUN_FAILED" "rc=${rc};seconds=${dur}"; exit 5
  fi
  log_event "$t" "QRUN_DONE" "rc=0;seconds=${dur}"
done

# 结束后再次确认 Forward 未改
if (cd "$FORWARD_DIR" && shasum -c --quiet /tmp/ep_forward_before.sha >/dev/null 2>&1); then
  log_event "-" "END_ALL" "all_11_done;forward_unchanged"
else
  log_event "-" "END_ALL" "all_11_done;FORWARD_CHANGED"
fi
