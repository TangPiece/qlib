# -*- coding: utf-8 -*-
"""生成 P1 采购前置条件方案的三张 CSV 表。

只写入本包目录，不访问外部接口，也不读取或修改生产数据。
"""
import csv
from pathlib import Path

OUT = Path(__file__).resolve().parent

NAMES = {
    "A01": "A01 指数历史成分",
    "A04": "A04 指数调整公告、公布日和生效日",
    "A05": "A05 财报首次披露版本",
    "A06": "A06 财报更正、修订及版本链",
    "A07": "A07 历史 ST 状态",
    "B05": "B05 行业历史成分及权重",
}

PROTO = "trading_research_protocol_v1"
CAND = "候选研究用途（无既有研究包）"

# (数据集, 研究项目, 依据包, 宇宙, 研究窗口起, 研究窗口止, 回看需求, 最低覆盖起点, 最低覆盖终点, 窗口来源, 备注)
WIN = [
    ("A01", "CSI300 历史成分选股研究", PROTO, "CSI300", "2017-01-03", "数据末日", "无额外成分回看", "2017-01-03", "数据末日", PROTO, "协议主窗口"),
    ("A01", "CSI300 历史成分选股研究", "LOW_*_21D_CSI300_OOS_01 系列（23 个脚本）", "CSI300", "2017-01-03", "2026-12-15", "行情自 2016-01-04 加载，成分仅在信号日使用", "2017-01-03", "2026-12-15", "研究脚本常量", "23 个脚本窗口一致"),
    ("A01", "CSI300 历史成分选股研究", "Rolling21D_VolPrice_Spec_v1", "CSI300", "2017-01-03", "2026-11-19", "21 日量价特征回看", "2017-01-03", "2026-11-19", "FINAL_SPEC 时间切分", "标签区间至 2026-12-18"),
    ("A01", "CSI300 历史成分选股研究", "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2006_2026_01", "CSI300", "2006-03-14", "2026-12-15", "行情自 2005-01-04 加载", "2006-03-14", "2026-12-15", "研究脚本常量", "长窗历史对照"),
    ("A01", "CSI300 历史成分选股研究", "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2007_2016_01", "CSI300", "2007-01-04", "2016-12-30", "行情自 2005-01-04 加载", "2007-01-04", "2016-12-30", "研究脚本常量", "历史对照"),
    ("A01", "个股截面量价方向评分研究", "Stock_CS_Direction_Score_TopK_v1", "CSI300", "2017-01-03", "2026-11-12", "无额外成分回看", "2017-01-03", "2026-11-12", "REPORT 冻结规格", "主组合宇宙"),
    ("A01", "指数调整事件与成分变更研究", CAND, "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "无冻结协议", "立项时另行冻结窗口"),
    ("A04", "指数调整事件与成分变更研究", CAND, "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "无冻结协议", "立项时另行冻结窗口"),
    ("A04", "CSI300 历史成分选股研究", PROTO, "CSI300", "2017-01-03", "数据末日", "需包含窗口起点前最近一次调整事件，以确定起点成分", "2017-01-03 前最近一次调整事件", "数据末日", PROTO, "用于校准成分切换日"),
    ("A04", "CSI300 历史成分选股研究", "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2006_2026_01", "CSI300", "2006-03-14", "2026-12-15", "需包含窗口起点前最近一次调整事件", "2006-03-14 前最近一次调整事件", "2026-12-15", "研究脚本常量", "长窗历史对照"),
    ("A05", "A 股历史财报选股研究", "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_OOS_01", "CSI300", "2017-01-03", "2026-12-15", "EP 面板自 2017-01-03 计算，按可得年份回看 2 年", "可得时间自 2015-01-01 起的披露记录", "2026-12-15", "研究脚本常量", "OOS 为 2023-01-03 至 2026-12-15"),
    ("A05", "A 股历史财报选股研究", "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2006_2026_01", "CSI300", "2006-03-14", "2026-12-15", "按可得年份回看 2 年", "可得时间自 2004-01-01 起的披露记录", "2026-12-15", "研究脚本常量", "2007-2009 既有结论为 NOT_RECOVERABLE"),
    ("A05", "A 股历史财报选股研究", "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2007_2016_01", "CSI300", "2007-01-04", "2016-12-30", "按可得年份回看 2 年", "可得时间自 2005-01-01 起的披露记录", "2016-12-30", "研究脚本常量", "2007-2009 既有结论为 NOT_RECOVERABLE"),
    ("A05", "A 股历史财报选股研究", "Earnings_Quality_Factor_Materialization_v1", "CSI300", "2007-01-01", "2025-12-31", "持续性因子需最近 12 个日历季", "2007-01-01 时点可见的最近 12 个日历季及其差分所需上一期", "2025-12-31", "compute_config 覆盖评估窗口", "四因子历史路径 BLOCKED_PIT_DATA"),
    ("A05", "A 股历史财报选股研究", "TripleSleeve_WH_ETF_SC_HIST_v1 白马腿", "CSI300", "2021-10-15", "2026-12-24", "首个信号日为 2021-09-30；TTM 和同比需对应历史报告期", "2021-09-30 时点可见的 TTM 与同比所需报告期", "2026-12-24", "FROZEN_SPEC", "实际共同末日 2026-11-12"),
    ("A05", "A 股历史财报选股研究", "Zhipu_VALUE_CSI800_v1", "CSI800", "2008-07-31", "2026-12-15", "因子取 T-63 交易日的 pe_ttm 和 pb", "2008-07-31 前 63 个交易日时点可见的 TTM 所需报告期", "2026-12-15", "REPORT 与脚本常量", "该包直接读取 Qlib 估值字段"),
    ("A05", "财报首次披露及修订影响研究", CAND, "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "无冻结协议", "既有公告时间诊断覆盖 2007-2025，仅作诊断参考"),
    ("A06", "A 股历史财报选股研究", "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_OOS_01", "CSI300", "2017-01-03", "2026-12-15", "与 A05 相同的披露记录", "可得时间自 2015-01-01 起的披露记录", "2026-12-15", "研究脚本常量", "独立验收"),
    ("A06", "A 股历史财报选股研究", "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_HIST_2006_2026_01", "CSI300", "2006-03-14", "2026-12-15", "与 A05 相同的披露记录", "可得时间自 2004-01-01 起的披露记录", "2026-12-15", "研究脚本常量", "独立验收"),
    ("A06", "A 股历史财报选股研究", "Earnings_Quality_Factor_Materialization_v1", "CSI300", "2007-01-01", "2025-12-31", "与 A05 相同的报告期", "2007-01-01 时点可见的最近 12 个日历季及其差分所需上一期", "2025-12-31", "compute_config 覆盖评估窗口", "独立验收"),
    ("A06", "A 股历史财报选股研究", "TripleSleeve_WH_ETF_SC_HIST_v1 白马腿", "CSI300", "2021-10-15", "2026-12-24", "与 A05 相同的报告期", "2021-09-30 时点可见的 TTM 与同比所需报告期", "2026-12-24", "FROZEN_SPEC", "独立验收"),
    ("A06", "财报首次披露及修订影响研究", CAND, "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "无冻结协议", "立项时另行冻结窗口"),
    ("A07", "历史 ST 与可交易性研究", "TripleSleeve_WH_ETF_SC_HIST_v1", "CSI300", "2021-10-15", "2026-12-24", "需包含窗口起点时仍有效的 ST 状态", "2021-09-30 时点仍有效的 ST 事件", "2026-12-24", "FROZEN_SPEC", "白马腿过滤"),
    ("A07", "历史 ST 与可交易性研究", "DeepSeek_CSI800_REV5_TURN_WEEKLY_v1", "CSI800", "2010-01-04", "2026-11-12", "需包含窗口起点时仍有效的 ST 状态", "2010-01-04 时点仍有效的 ST 事件", "2026-11-12", "研究脚本常量", "现用简称代理"),
    ("A07", "历史 ST 与可交易性研究", "DeepSeek_CSI1000_LGBM_N20M20_v1", "CSI1000", "2014-10-31", "2026-11-12", "训练窗自成分起点开始", "2014-10-31 时点仍有效的 ST 事件", "2026-11-12", "研究脚本常量", "OOS 自 2017-01-03"),
    ("A07", "个股截面量价方向评分研究", "Stock_CS_Direction_T6_v1", "全市场（剔除北交所）", "2005-01-04", "2026-11-12", "需包含窗口起点时仍有效的 ST 状态", "2005-01-04 时点仍有效的 ST 事件", "2026-11-12", "T3 脚本常量，T6 复用", "当前 ST 过滤为 OFF"),
    ("A07", "399101 小市值研究", "TripleSleeve_SC_PIT_DATA_QUALIFICATION_v1", "399101", "2021-10-15", "2026-12-24", "需包含窗口起点时仍有效的 ST 状态", "2021-10-15 时点仍有效的 ST 事件", "2026-12-24", "REPORT 冻结规格", "该研究仍因 399101 成分 FAIL 而受阻"),
    ("B05", "行业历史成分和权重研究", "EP_Industry_PIT_Coverage_Audit_v1 / EP_LEAN_Industry_Constraint_Audit_v1", "CSI300", "2017-01-03", "数据末日", "无额外行业回看", "2017-01-03", "数据末日", PROTO, "原输出目录不在当前输出区，窗口按协议引用"),
    ("B05", "行业历史成分和权重研究", "EP_Value_Industry_Cycle_Attribution_v1", "CSI300", "2017-01-03", "2026-12-02", "252 日滚动统计", "2017-01-03", "2026-12-02", "研究脚本分段", "行业归因"),
    ("B05", "行业轮动及行业趋势研究", "Sector_Momentum_QC_v1 / Sector_Momentum_Conditional_v1", "CSI300", "2017-01-03", "数据末日", "行业动量回看 252 个交易日", "2017-01-03 前 252 个交易日", "数据末日", "研究脚本常量", "合成行业收益需要回看期内的行业归属"),
    ("B05", "CSI300 历史成分选股研究", "DeepSeek_CSI1000_LGBM_N20M20_v2", "CSI1000", "2017-01-03", "2026-11-12", "无额外行业回看", "2017-01-03", "2026-11-12", "研究脚本常量", "该包行业暴露诊断记为不可计算"),
    ("B05", "行业历史成分和权重研究", "Earnings_Quality_Factor_Spec_v1 行业切面", "CSI300", "2007-01-01", "2025-12-31", "无额外行业回看", "2007-01-01", "2025-12-31", "compute_config 覆盖评估窗口", "覆盖率按行业-年度切面统计"),
]

# 验收标准：每个数据集一行
CRIT = [
    ("A01", "CSI300 历史成分选股研究；个股截面量价方向评分研究；指数调整事件与成分变更研究",
     "按 research_window_requirements.csv 逐项目确定；协议主窗口 2017-01-03 至数据末日，长窗对照自 2006-03-14",
     "index_code、constituent_code、membership_start、membership_end、event_id、version_id、source_document_id",
     "announcement_time、publish_time、available_time、effective_time、retrieved_at",
     "每次调整形成独立版本；任意 KT 可还原当时已公布且已生效的成分；历史版本不被覆盖",
     "指数 × 成分股 × 生效区间", "事件驱动，调整公告后更新",
     "目标指数窗口内全部定期调整事件逐次核对官方生效日；临时调整至少抽 10 次，不足则全查；另从官方公告反向抽取 10 条检查遗漏",
     "G1 目标窗口交易日覆盖率 100%；G2 每个成分区间均关联 event_id，关联率 100%；G3 available_time ≥ publish_time 且有独立来源说明；G4 生效日一致率 100%，名单一致率 100%，反向抽查遗漏 0；CSI300 每日成分数等于 300 或有官方解释",
     "只有月末快照；区间由相邻快照推断；任一已核对事件生效日或名单不一致；以 Qlib instruments 区间存在作为证据；无法还原历史版本"),
    ("A04", "指数调整事件与成分变更研究；CSI300 历史成分选股研究",
     "校准 CSI300 时覆盖 2017-01-03 前最近一次调整至数据末日；长窗对照自 2006-03-14 前最近一次调整；事件研究窗口 UNKNOWN",
     "event_id、index_code、event_type、added_codes、removed_codes、announcement_title、announcement_text_or_uri、attachment_uri、document_sha256、version_id",
     "announcement_time、publish_time、available_time、effective_time、effective_session、retrieved_at",
     "公告原文和附件按版本保存；更正公告另立版本并指向原公告",
     "指数 × 调整事件", "事件驱动",
     "目标指数窗口内全部定期调整逐次核对官方原文；临时调整至少抽 10 次；另从官方公告列表反向抽取 10 条检查是否遗漏",
     "G1 官方列表反向抽查遗漏 0；G2 原文和附件可得率 100%；G3 公布时间与官方一致率 100%，生效时间和生效时段一致率 100%；G4 调入调出名单一致率 100%",
     "无原文或附件；由规则惯例或快照差异推断事件；反向抽查发现遗漏；生效时段缺失且无法判定收盘前后"),
    ("A05", "A 股历史财报选股研究；财报首次披露及修订影响研究",
     "按项目确定：EP 主窗口需 2015-01-01 起可得的披露记录；Earnings_Quality 需 2007-01-01 前的 12 个日历季；白马腿自 2021-09-30 信号所需报告期；长窗对照需 2004-01-01 起可得的披露记录",
     "instrument_code、report_period_end、report_type、consolidation_scope、statement_item_code、value、unit、version_id、is_first_disclosure、source_document_id；科目至少含归母净利润、扣非归母净利润、经营现金流净额、总资产、归母权益、营业收入、股本",
     "report_period_end、announcement_time、publish_time、available_time、retrieved_at",
     "首发版本独立保存，后续修订不得覆盖首发值",
     "证券 × 报告期 × 科目 × 版本", "按披露事件",
     "分层随机抽取至少 100 个证券-报告期，覆盖每个目标年份、四类报告期和沪深两市，并包含 002682 2025 年报锚点；逐项核对官方首发原文；另从官方首发公告反向抽取 20 条检查遗漏",
     "三项分别验收：首发科目值一致率 100%（容差为原文披露精度）；首次披露日期一致率 100%；首次可得时间有独立依据且不早于 publish_time 的比例 100%。G1 目标宇宙内报告期覆盖率 ≥ 99%，缺失须逐条说明原因；反向抽查遗漏 0",
     "首发值等于修订后值而与官方首发原文不符；用 report_period_end 代替披露时间；available_time 仅由 publish_time 复制且无依据；仅提供 pit_usable 类标记；任一分项不通过"),
    ("A06", "财报首次披露及修订影响研究；A 股历史财报选股研究",
     "与对应 A05 项目相同的报告期范围；修订影响研究窗口 UNKNOWN",
     "instrument_code、report_period_end、statement_item_code、version_id、previous_version_id、value_before、value_after、revision_type、revision_document_id",
     "revision_time、announcement_time、publish_time、available_time、retrieved_at",
     "完整版本链从首发到最新版本连续；每次修订保存前后值；版本序号与时间顺序一致",
     "证券 × 报告期 × 科目 × 修订版本", "按更正事件",
     "从官方更正公告反向抽取至少 50 个修订事件，覆盖各目标年份并包含 002682 2026-04-30 更正；另从供应商修订记录抽取 50 个核对官方原文",
     "G2 版本链断链数 0，时间倒序数 0；G4 官方修订事件召回率 100%，供应商修订记录可对应官方原文比例 100%，修订前后值一致率 100%；任意 KT 回放结果与当时已公布的最新版本一致率 100%",
     "只有修订标记；无法还原修订前值；混入供应商自身更新日期；版本链断裂；用最新版本覆盖历史；以 A05 通过代替 A06 验收"),
    ("A07", "历史 ST 与可交易性研究；个股截面量价方向评分研究；399101 小市值研究",
     "按项目确定：白马腿自 2021-09-30；CSI800 自 2010-01-04；CSI1000 自 2014-10-31；全市场评分自 2005-01-04；均需包含起点时仍有效的 ST 状态",
     "instrument_code、st_event_id、st_type、event_action、state_start、state_end、source_document_id、version_id",
     "announcement_time、publish_time、available_time、effective_time、revocation_announcement_time、revocation_effective_time、retrieved_at",
     "实施、变更和撤销分别记录为事件；历史事件不被当前状态覆盖",
     "证券 × ST 事件", "事件驱动",
     "分层抽取至少 60 个 ST 事件，实施和撤销各至少 25 个，覆盖各目标年份和沪深两市；另从官方风险警示公告反向抽取 20 条检查遗漏",
     "G1 目标宇宙证券覆盖率 100%，含已退市证券；G3 公告日、实施日、撤销日一致率 100%；G4 事件类型一致率 100%，反向抽查遗漏 0",
     "只有当前 ST 截面；仅由简称推断；缺少实施日或撤销日；不包含已退市证券；反向抽查发现遗漏"),
    ("B05", "行业历史成分和权重研究；行业轮动及行业趋势研究；CSI300 历史成分选股研究",
     "按项目确定：EP 行业归因自 2017-01-03；行业动量需 2017-01-03 前 252 个交易日；Earnings_Quality 行业切面自 2007-01-01",
     "classification_system、classification_version、industry_level、industry_code、industry_name、instrument_code、membership_start、membership_end、weight、weight_date、weight_basis、source_document_id",
     "publish_time、available_time、effective_time、weight_date、weight_available_time、retrieved_at",
     "保留当时生效的分类体系版本；跨版本映射单独提供，不覆盖原分类；权重按日期和版本保存",
     "分类体系 × 版本 × 行业 × 证券 × 生效区间；权重按权重日期", "成分按事件驱动；权重至少月度",
     "每个分类版本至少抽取 30 个行业变更事件核对官方分类记录；权重至少抽取 12 个权重日期核对官方权重；另从官方分类变更反向抽取 20 条检查遗漏",
     "G1 目标宇宙每日行业归属覆盖率 ≥ 99%；G2 分类版本可识别率 100%；G3 生效日一致率 100%；G4 行业归属一致率 100%，权重与官方差异不超过披露精度，单行业权重合计偏差 ≤ 0.5 个百分点，反向抽查遗漏 0",
     "只有当前行业归属；用新版分类回填旧时期；退出日仅为推断；缺少权重日期或可得时间；以 CSI300 推断式区间作为全市场证据"),
]

# 时间字段语义
TS = [
    ("announcement_time", "发布主体正式作出公告的时间", "官方公告原文载明的公告时间", "日期级；有时刻则保留到分钟", "Asia/Shanghai", "事件识别", "不得用报告期或抓取时间代替", "A01、A04、A05、A06、A07"),
    ("publish_time", "信息在官方披露渠道对外发布的时间", "官方披露渠道的发布时间记录", "日期级；有时刻则保留到分钟", "Asia/Shanghai", "确定信息公开起点", "不得用供应商入库时间或更新时间代替", "全部六个"),
    ("available_time", "研究系统最早可以使用该信息的时间", "publish_time 加上有依据的传递延迟，或供应商独立记录的可得时间", "须能与 KT（交易日 07:00 UTC）比较", "UTC", "唯一的 as-of 门控字段", "不得早于 publish_time；不得无依据地复制 publish_time；不得用 retrieved_at 代替", "全部六个"),
    ("effective_time", "事件开始生效的时间", "官方公告载明的生效日及生效时段", "交易日级，并标明开盘前、盘中或收盘后", "Asia/Shanghai", "确定成分或状态何时生效", "不得用公布时间代替；收盘后生效的事件不得用于当日收盘前", "A01、A04、A07、B05"),
    ("retrieved_at", "数据被抓取或接收的时间", "采集端系统时钟", "秒级", "UTC", "审计数据来源和延迟", "不得作为官方发布时间或历史可得时间", "全部六个"),
    ("report_period_end", "财务报告所属期间的截止日", "财务报告", "日期级", "不适用", "标识报告期", "不得作为披露时间或可得时间", "A05、A06"),
    ("revision_time", "某次修订发生并对外披露的时间", "官方更正或修订公告", "日期级；有时刻则保留到分钟", "Asia/Shanghai", "排列版本顺序", "不得用供应商数据更新时间代替；修订值只能在该版本 available_time 之后使用", "A06"),
]


def write(name, header, rows):
    """写出 CSV；空单元格视为不完整。"""
    for r in rows:
        assert len(r) == len(header) and all(str(c).strip() for c in r), r
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def main():
    """生成三张规格表。"""
    assert {r[0] for r in WIN} == set(NAMES) == {r[0] for r in CRIT}
    write("research_window_requirements.csv",
          ["数据集", "研究项目", "依据研究包", "宇宙", "研究窗口起点", "研究窗口终点", "回看需求", "最低覆盖起点", "最低覆盖终点", "窗口来源", "备注"],
          [[NAMES[k], *r] for k, *r in WIN])
    write("p1_dataset_acceptance_criteria.csv",
          ["数据集", "关联研究项目", "最低历史覆盖窗口", "必需字段", "必需时间字段", "版本要求", "数据粒度", "更新频率", "官方交叉验证要求", "PIT验收条件", "不通过条件", "门槛状态"],
          [[NAMES[k], *r, "PROPOSED"] for k, *r in CRIT])
    write("timestamp_semantics_matrix.csv",
          ["时间字段", "定义", "可信来源", "最低精度", "时区", "用途", "禁止替代", "适用数据集"],
          TS)


if __name__ == "__main__":
    main()
