"""冻结常量：主源参数、调度时刻、异常阈值与保护区。"""

from pathlib import Path

INDEX_CODE = "399101"
PRIMARY_URL = "https://www.cnindex.com.cn/sample-detail/detail"
PRIMARY_PARAMS = {"indexcode": "399101", "page": "1", "rows": "1000"}
TIMEOUT_SECONDS = 40
MAX_ATTEMPTS_PER_DAY = 3
SCHEDULE_SLOTS = ("16:30", "16:50", "17:10")
SLOT_ATTEMPT = {"16:30": 1, "16:50": 2, "17:10": 3}
N_CODES_MIN = 900
N_CODES_MAX = 1100
N_CODES_CHANGE_MAX = 30
TIMEZONE_SCHEDULE = "Asia/Shanghai"

# 默认运行环境禁止真实网络；只有未来另案授权后才允许改此开关。
ALLOW_REAL_NETWORK = False

QLIB_CALENDAR = Path("/Users/900game/.qlib/qlib_data/cn_data/calendars/day.txt")

PROTECTED_ROOTS = [
    Path("/Users/900game/Desktop/ai/qlib/data/registry"),
    Path("/Users/900game/Desktop/ai/qlib/data/instruments/index_members"),
    Path("/Users/900game/Desktop/ai/qlib/data/instruments"),
    Path("/Users/900game/Desktop/ai/qlib/data"),
    Path("/Users/900game/.qlib/qlib_data"),
    Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1"),
    Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Index_399101_Future_Daily_PIT_Capture_Readiness_v1"),
    Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Index_399101_Future_Daily_PIT_Capture_Readiness_v1.1"),
    Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Index_399101_Daily_Capture_Execution_Spec_v1"),
    Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Index_399101_Collector_Development_Spec_v1"),
    Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Index_399101_Collector_Development_Spec_v1_Technical_Review_Prep"),
    Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Index_399101_Collector_Development_Spec_v1_Technical_Revision_v1"),
]
