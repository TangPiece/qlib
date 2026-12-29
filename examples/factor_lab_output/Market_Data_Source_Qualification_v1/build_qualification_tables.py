#!/usr/bin/env python3
"""根据只读本地对账与公开文档证据，写出资格矩阵和行业目录。不请求数据接口。"""
from __future__ import annotations

import csv
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent
SUPP = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Market_Data_Collection_Platform_Scope_Review_v1/audit_facts_supplement.json")
TAX = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Market_Data_Collection_Platform_Scope_Review_v1/INDUSTRY_INDEX_TAXONOMY_AUDIT.json")


def write_csv(name: str, rows: list[dict], fieldnames: list[str]) -> None:
    """把审查表写成 CSV，字段顺序固定，便于独立复核。"""
    with (OUT / name).open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, "") for k in fieldnames})


SRC_FIELDS = [
    "dataset_id",
    "candidate_source",
    "source_owner",
    "source_role",
    "officiality",
    "documented_fields_or_time_fields",
    "history_coverage_claim",
    "revision_restore_claim",
    "official_announce_time_verifiable",
    "auto_update",
    "manual_update",
    "paid_or_license",
    "fallback",
    "local_gap_vs_candidate",
    "evidence_grade",
    "data_access_qualification",
    "unverified",
]

PIT_FIELDS = [
    "dataset_id",
    "historical_pit_qualification",
    "publish_time",
    "available_time",
    "effective_date",
    "retrieved_at",
    "reason",
    "false_pit_risk",
]

EVI_FIELDS = [
    "evidence_id",
    "checked_at",
    "evidence_grade",
    "source_owner",
    "title",
    "url_or_local_ref",
    "fact",
    "used_for",
]


def main() -> None:
    sources = [
        {
            "dataset_id": "index_adjustment_announce_events",
            "candidate_source": "csindex_official_notices",
            "source_owner": "中证指数有限公司",
            "source_role": "PRIMARY_CANDIDATE",
            "officiality": "OFFICIAL",
            "documented_fields_or_time_fields": "FAQ 写明官网披露调整信息，生效日前可查拟生效样本；官方附件给出调入调出名单。公告时刻精度未在本轮官方 HTML 核验",
            "history_coverage_claim": "官网有新闻与公告栏目；完整历史可下载范围本轮未验证",
            "revision_restore_claim": "UNKNOWN",
            "official_announce_time_verifiable": "DATE_LEVEL_DOCUMENTED_INTRADAY_UNKNOWN",
            "auto_update": "UNKNOWN_AUTOMATION_PERMISSION",
            "manual_update": "DOCUMENTED_PUBLIC_PAGE_ONLY",
            "paid_or_license": "页面公开；批量/商业使用授权 UNKNOWN",
            "fallback": "上交所/国证对应指数公告；第三方转载只能作线索",
            "local_gap_vs_candidate": "本地无调整公告事件表",
            "evidence_grade": "OFFICIAL_PUBLIC_DOC_AND_SEARCH_SNIPPET",
            "data_access_qualification": "UNKNOWN",
            "unverified": "历史公告完整下载、时刻精度、自动化许可",
        },
        {
            "dataset_id": "index_adjustment_effective_events",
            "candidate_source": "csindex_and_cnindex_official_notices",
            "source_owner": "中证指数有限公司 / 深圳证券信息有限公司",
            "source_role": "PRIMARY_CANDIDATE",
            "officiality": "OFFICIAL",
            "documented_fields_or_time_fields": "国证官方公告写明 2026-11-27 发布、2026-12-14 实施；中证 FAQ 写明生效日前披露拟生效样本。中证 2026-12-11 收市后生效目前主要来自媒体转载公告，官方 HTML 未成功抓取",
            "history_coverage_claim": "近期公告可公开检索；全历史事件库未验证",
            "revision_restore_claim": "UNKNOWN",
            "official_announce_time_verifiable": "EFFECTIVE_DATE_DOCUMENTED_ON_NOTICE",
            "auto_update": "UNKNOWN_AUTOMATION_PERMISSION",
            "manual_update": "DOCUMENTED_PUBLIC_PAGE_ONLY",
            "paid_or_license": "UNKNOWN",
            "fallback": "指数编制规则中的定期调整惯例不能替代逐次公告",
            "local_gap_vs_candidate": "本地无生效日事件表；不得由 asof_date 推断",
            "evidence_grade": "OFFICIAL_PUBLIC_NOTICE_PDF",
            "data_access_qualification": "UNKNOWN",
            "unverified": "全市场全部指数生效事件能否完整归档",
        },
        {
            "dataset_id": "index_members",
            "candidate_source": "csindex_official_site",
            "source_owner": "中证指数有限公司",
            "source_role": "PRIMARY_CANDIDATE",
            "officiality": "OFFICIAL",
            "documented_fields_or_time_fields": "FAQ：官网免费公开最新一期股票指数样本列表",
            "history_coverage_claim": "FAQ 写明最新一期样本列表，不是完整历史日频成分库",
            "revision_restore_claim": "NO_PUBLIC_VERSION_ARCHIVE_DOCUMENTED",
            "official_announce_time_verifiable": "NO_FOR_HISTORICAL_MEMBER_SNAPSHOT",
            "auto_update": "UNKNOWN_AUTOMATION_PERMISSION",
            "manual_update": "CURRENT_LIST_PUBLIC_HISTORICAL_UNKNOWN",
            "paid_or_license": "商业数据产品需联系市场服务部；完整历史授权 UNKNOWN",
            "fallback": "购买月度 asof 快照仅可作历史快照描述",
            "local_gap_vs_candidate": "本地 698 只/431 asof，无 publish/available",
            "evidence_grade": "OFFICIAL_FAQ_PDF",
            "data_access_qualification": "QUALIFIED_WITH_LIMITATIONS",
            "unverified": "付费历史库是否含首次可得时间",
        },
        {
            "dataset_id": "index_weights",
            "candidate_source": "csindex_official_site",
            "source_owner": "中证指数有限公司",
            "source_role": "PRIMARY_CANDIDATE",
            "officiality": "OFFICIAL",
            "documented_fields_or_time_fields": "FAQ：截至上月末的股票指数样本权重；部分指数不能下载权重",
            "history_coverage_claim": "公开口径偏当前/上月末，不是完整历史权重 PIT",
            "revision_restore_claim": "UNKNOWN",
            "official_announce_time_verifiable": "NO",
            "auto_update": "UNKNOWN_AUTOMATION_PERMISSION",
            "manual_update": "PARTIAL_PUBLIC",
            "paid_or_license": "部分权重不提供下载；商业授权 UNKNOWN",
            "fallback": "本地购买权重快照含 source_date，仍非完整 PIT",
            "local_gap_vs_candidate": "本地 728 只，source_date 不等于 asof 共 505497 行",
            "evidence_grade": "OFFICIAL_FAQ_PDF",
            "data_access_qualification": "QUALIFIED_WITH_LIMITATIONS",
            "unverified": "历史权重版本还原",
        },
        {
            "dataset_id": "index_399101_members",
            "candidate_source": "cnindex_detail_and_notices",
            "source_owner": "深圳证券信息有限公司",
            "source_role": "PRIMARY_CANDIDATE",
            "officiality": "OFFICIAL",
            "documented_fields_or_time_fields": "国证公告含公告日与实施日；既有探测 detail 返回当前名单",
            "history_coverage_claim": "既有探测：带历史日期仍返回当前截面；调样文件不存在",
            "revision_restore_claim": "FAIL_PRIOR_PROBE",
            "official_announce_time_verifiable": "NOTICE_DATE_DOCUMENTED_MEMBER_SNAPSHOT_NO",
            "auto_update": "RUNTIME_NOT_AUTHORIZED",
            "manual_update": "CANNOT_BYPASS_1630_1650_1710",
            "paid_or_license": "UNKNOWN",
            "fallback": "无；不得用当前名单回填",
            "local_gap_vs_candidate": "254 asof 至 2026-12-11；10 个缺口日永久保留",
            "evidence_grade": "PRIOR_LOCAL_PROBE_PLUS_OFFICIAL_NOTICE",
            "data_access_qualification": "QUALIFIED_WITH_LIMITATIONS",
            "unverified": "本轮未重跑接口；日频 PIT 继续 FAIL",
        },
        {
            "dataset_id": "financial_statements_and_announce",
            "candidate_source": "cninfo_sse_szse_official_disclosure",
            "source_owner": "巨潮资讯 / 上交所 / 深交所",
            "source_role": "PRIMARY_CANDIDATE",
            "officiality": "OFFICIAL_DISCLOSURE_CHANNEL",
            "documented_fields_or_time_fields": "官方披露含公告标题与公告时间；本轮未抓取列表接口",
            "history_coverage_claim": "公开披露渠道存在；完整历史自动下载未验证",
            "revision_restore_claim": "更正/补充公告理论上存在；版本还原能力 UNKNOWN",
            "official_announce_time_verifiable": "CHANNEL_EXISTS_AUTOMATION_UNVERIFIED",
            "auto_update": "UNVERIFIED_TOS_AND_AUTOMATION",
            "manual_update": "PUBLIC_DISCLOSURE_READ_ONLY",
            "paid_or_license": "巨潮信息商业授权需向深圳证券信息申请；自动化条款 UNKNOWN",
            "fallback": "购买报表含公告日期，但是第三方/购买口径",
            "local_gap_vs_candidate": "本地公告日到 2026-10-30；无独立官方原文库",
            "evidence_grade": "OFFICIAL_CHANNEL_PLUS_PRIOR_UNVERIFIED_COMPLIANCE",
            "data_access_qualification": "UNKNOWN",
            "unverified": "ToS、频率、BSE、原文保存",
        },
        {
            "dataset_id": "fund_announce",
            "candidate_source": "local_em_notice_and_csmar_correct_declare",
            "source_owner": "东方财富 NOTICE/UPDATE 与 CSMAR 差错更正披露日期",
            "source_role": "LOCAL_STAGING_NOT_OFFICIAL_ARCHIVE",
            "officiality": "VENDOR_OR_PURCHASED",
            "documented_fields_or_time_fields": "publish_time/available_time 由日期映射到 UTC 16:00，且二者被写成相等",
            "history_coverage_claim": "本地至 2026-11-14",
            "revision_restore_claim": "仅有 revision/is_restatement 标记，无历史版本科目库",
            "official_announce_time_verifiable": "NO_INDEPENDENT_OFFICIAL_CLOCK",
            "auto_update": "NOT_IMPLEMENTED",
            "manual_update": "NOT_IMPLEMENTED",
            "paid_or_license": "CSMAR 本地已购；EM 自动化许可 UNKNOWN",
            "fallback": "官方披露原文",
            "local_gap_vs_candidate": "publish==available 581550/581550",
            "evidence_grade": "LOCAL_CODE_AND_PRIOR_LINEAGE_AUDIT",
            "data_access_qualification": "QUALIFIED_WITH_LIMITATIONS",
            "unverified": "NOTICE_DATE 是否等于官方首发披露日",
        },
        {
            "dataset_id": "financial_restatement_events",
            "candidate_source": "local_revision_flags_plus_official_correction_notices",
            "source_owner": "混合",
            "source_role": "LOCAL_FLAG_NOT_VERSION_ARCHIVE",
            "officiality": "MIXED",
            "documented_fields_or_time_fields": "em_notice r1=231284 来自 UPDATE_DATE>NOTICE_DATE；csmar r1=14647 来自差错更正披露日期",
            "history_coverage_claim": "标记存在，不等于可还原旧版本",
            "revision_restore_claim": "NOT_PROVEN",
            "official_announce_time_verifiable": "CSMAR_CORRECTION_DATE_ONLY",
            "auto_update": "UNKNOWN",
            "manual_update": "UNKNOWN",
            "paid_or_license": "UNKNOWN",
            "fallback": "交易所/巨潮更正公告原文",
            "local_gap_vs_candidate": "True 合计 245931，语义未拆成官方更正 vs 供应商更新日期",
            "evidence_grade": "LOCAL_CODE_AND_RECON",
            "data_access_qualification": "UNKNOWN",
            "unverified": "能否恢复修订前报表版本",
        },
        {
            "dataset_id": "fund_pit",
            "candidate_source": "local_pit_long_table",
            "source_owner": "本地 staging",
            "source_role": "DERIVED",
            "officiality": "DERIVED_FROM_LOCAL_ANNOUNCE",
            "documented_fields_or_time_fields": "available_time 继承 announce；metrics 末日 2026-06-06",
            "history_coverage_claim": "落后于公告表",
            "revision_restore_claim": "依赖修订标记，版本还原未证明",
            "official_announce_time_verifiable": "NO",
            "auto_update": "NOT_IN_ROUND1",
            "manual_update": "NOT_IMPLEMENTED",
            "paid_or_license": "N/A_LOCAL",
            "fallback": "先修复公告时钟与版本库",
            "local_gap_vs_candidate": "report_period_end max 2026-03-31",
            "evidence_grade": "LOCAL_SCAN",
            "data_access_qualification": "QUALIFIED_WITH_LIMITATIONS",
            "unverified": "registry 记载 2026-11-14 与 metrics 实测差异原因",
        },
        {
            "dataset_id": "astock_st_suspend_delist_name_share",
            "candidate_source": "sse_szse_listing_rules_and_disclosure",
            "source_owner": "上交所 / 深交所 / 上市公司公告",
            "source_role": "PRIMARY_CANDIDATE",
            "officiality": "OFFICIAL_RULES_AND_DISCLOSURE",
            "documented_fields_or_time_fields": "公开风险警示公告样本同时给出公告日、停牌日和实施起始日；上交所 2026 上市规则现行有效，但规则正文附件本轮未完整抓取",
            "history_coverage_claim": "规则证明事件应披露；完整历史事件库本轮未下载验证",
            "revision_restore_claim": "UNKNOWN",
            "official_announce_time_verifiable": "RULES_REQUIRE_ANNOUNCEMENT_CLOCK_UNVERIFIED",
            "auto_update": "UNVERIFIED",
            "manual_update": "PUBLIC_DISCLOSURE_READ_ONLY",
            "paid_or_license": "UNKNOWN",
            "fallback": "本地购买日线停牌/股本与 name_changes；当前 ST 截面不可回填",
            "local_gap_vs_candidate": "无独立历史 ST 表；share_capital 空目录",
            "evidence_grade": "OFFICIAL_RULE_TEXT",
            "data_access_qualification": "UNKNOWN",
            "unverified": "历史事件链完整性与首次可得时间",
        },
        {
            "dataset_id": "etf_nav",
            "candidate_source": "fund_manager_and_exchange_nav_disclosure",
            "source_owner": "基金管理人 / 证监会披露规则 / 交易所",
            "source_role": "PRIMARY_CANDIDATE",
            "officiality": "OFFICIAL_RULE",
            "documented_fields_or_time_fields": "开放式基金不晚于每个开放日次日披露开放日净值；净值日期不等于公布日",
            "history_coverage_claim": "规则不提供历史净值档案下载证明",
            "revision_restore_claim": "UNKNOWN",
            "official_announce_time_verifiable": "DEADLINE_RULE_ONLY_NOT_ACTUAL_CLOCK",
            "auto_update": "UNKNOWN",
            "manual_update": "PUBLIC_DISCLOSURE_READ_ONLY",
            "paid_or_license": "UNKNOWN",
            "fallback": "本地购买净值表无 publish/available",
            "local_gap_vs_candidate": "本地独立表至 2026-11-09，无公布时间",
            "evidence_grade": "OFFICIAL_REGULATION",
            "data_access_qualification": "UNKNOWN",
            "unverified": "历史净值修订与实际首次公布时刻",
        },
        {
            "dataset_id": "etf_share",
            "candidate_source": "sse_etf_scale_page",
            "source_owner": "上海证券交易所",
            "source_role": "PRIMARY_CANDIDATE_SSE_ONLY",
            "officiality": "OFFICIAL_PAGE",
            "documented_fields_or_time_fields": "上交所 ETF 规模/份额页面按日展示；页面抓取未返回可用历史表",
            "history_coverage_claim": "页面存在；历史按日档案与深交所对称渠道本轮未验证",
            "revision_restore_claim": "UNKNOWN",
            "official_announce_time_verifiable": "NO_PUBLISH_CLOCK_ON_LOCAL_TABLE",
            "auto_update": "UNKNOWN_AUTOMATION_PERMISSION",
            "manual_update": "PAGE_EXISTS_DOWNLOAD_UNVERIFIED",
            "paid_or_license": "UNKNOWN",
            "fallback": "深交所份额渠道 UNKNOWN；购买表 share 字段",
            "local_gap_vs_candidate": "份额所属日不能当成公布日；本地无 publish_time",
            "evidence_grade": "OFFICIAL_PAGE_TITLE_ONLY",
            "data_access_qualification": "UNKNOWN",
            "unverified": "首次公布时间、深市覆盖、2026-11-09 之后更新渠道",
        },
        {
            "dataset_id": "industry_index_daily_sw",
            "candidate_source": "swsresearch_official_site",
            "source_owner": "申万宏源研究 / 上海申银万国证券研究所有限公司",
            "source_role": "PRIMARY_CANDIDATE",
            "officiality": "OFFICIAL",
            "documented_fields_or_time_fields": "官网指数发布页与行业分类下载页公开；2021 版一级 31、二级 134、三级 346",
            "history_coverage_claim": "官网展示行业分类下载入口；本轮未下载历史行情文件",
            "revision_restore_claim": "分类标准 2021 年切换，历史版本还原 UNKNOWN",
            "official_announce_time_verifiable": "NOT_APPLICABLE_BAR",
            "auto_update": "UNKNOWN_AUTOMATION_PERMISSION",
            "manual_update": "PUBLIC_PAGE_DOCUMENTED",
            "paid_or_license": "完整数据授权 UNKNOWN",
            "fallback": "第三方接口只能作线索，不能单独证明资格",
            "local_gap_vs_candidate": "本地无 801/SI；仅 4 只名称含申万的 SH/SZ 指数",
            "evidence_grade": "OFFICIAL_PUBLIC_PAGE_AND_STANDARD_PDF",
            "data_access_qualification": "UNKNOWN",
            "unverified": "历史日线完整下载与使用许可",
        },
        {
            "dataset_id": "industry_index_daily_citic",
            "candidate_source": "citics_research_index_channel",
            "source_owner": "中信证券研究部",
            "source_role": "PRIMARY_CANDIDATE",
            "officiality": "OFFICIAL_OWNER_CHANNEL_UNVERIFIED_ACCESS",
            "documented_fields_or_time_fields": "中信证券研究业务页称一二三级行业系列指数 484 条",
            "history_coverage_claim": "第三方库声称有历史日线；官方完整下载未验证",
            "revision_restore_claim": "行业分类按月维护；历史版本还原 UNKNOWN",
            "official_announce_time_verifiable": "NOT_APPLICABLE_BAR",
            "auto_update": "UNKNOWN",
            "manual_update": "UNKNOWN",
            "paid_or_license": "LIKELY_REQUIRES_AUTHORIZATION_UNCONFIRMED",
            "fallback": "Wind/第三方需其自身授权链，不能替代中信官方资格",
            "local_gap_vs_candidate": "本地中信行业指数 0",
            "evidence_grade": "OFFICIAL_OWNER_PAGE_PLUS_SECONDARY_CLUE",
            "data_access_qualification": "UNKNOWN",
            "unverified": "官方历史下载、授权与费用",
        },
        {
            "dataset_id": "industry_index_daily_csi_cnindex_sz",
            "candidate_source": "csindex_cnindex_local_purchased_bars",
            "source_owner": "中证指数 / 国证 / 购买指数日线",
            "source_role": "PARTIAL_LOCAL_PLUS_OFFICIAL",
            "officiality": "MIXED",
            "documented_fields_or_time_fields": "FAQ：官网近五年历史点位；本地购买日线部分行业类指数已停更",
            "history_coverage_claim": "本地部分覆盖，不是完整中证/国证行业体系",
            "revision_restore_claim": "BAR_HISTORY_NOT_MEMBERSHIP_PIT",
            "official_announce_time_verifiable": "NOT_APPLICABLE_BAR",
            "auto_update": "NOT_IMPLEMENTED",
            "manual_update": "NOT_IMPLEMENTED",
            "paid_or_license": "超过官网免费窗口的历史与商业使用可能需授权",
            "fallback": "官方行情页",
            "local_gap_vs_candidate": "中证行业类多条停在 2020-04-22 或 2021-02-05",
            "evidence_grade": "LOCAL_SCAN_PLUS_OFFICIAL_FAQ",
            "data_access_qualification": "QUALIFIED_WITH_LIMITATIONS",
            "unverified": "停更是源端停编还是本地缺数",
        },
    ]
    write_csv("source_qualification_matrix.csv", sources, SRC_FIELDS)

    pit_rows = [
        {"dataset_id": "index_adjustment_announce_events", "historical_pit_qualification": "UNKNOWN", "publish_time": "OFFICIAL_NOTICE_DATE_DOCUMENTED_NOT_LOCALLY_CAPTURED", "available_time": "UNKNOWN", "effective_date": "SEPARATE_FIELD_REQUIRED", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "官方公告渠道存在，但本地无事件表，历史完整归档未验证", "false_pit_risk": "把当前成分差异反推公告日"},
        {"dataset_id": "index_adjustment_effective_events", "historical_pit_qualification": "UNKNOWN", "publish_time": "MUST_NOT_REPLACE_EFFECTIVE_DATE", "available_time": "UNKNOWN", "effective_date": "DOCUMENTED_ON_OFFICIAL_NOTICES", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "公告日与生效日常分离，本地无表", "false_pit_risk": "用 asof_date 或检索日代替生效日"},
        {"dataset_id": "index_members", "historical_pit_qualification": "NOT_PIT_QUALIFIED", "publish_time": "UNAVAILABLE_LOCALLY", "available_time": "UNAVAILABLE_LOCALLY", "effective_date": "NOT_IN_MEMBER_TABLE", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "本地仅 asof 快照；官网 FAQ 公开最新一期样本，不是历史日频 PIT", "false_pit_risk": "当前名单回填历史"},
        {"dataset_id": "index_weights", "historical_pit_qualification": "NOT_PIT_QUALIFIED", "publish_time": "UNAVAILABLE", "available_time": "UNAVAILABLE", "effective_date": "UNKNOWN", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "source_date 不等于完整 PIT；官网公开口径偏上月末权重", "false_pit_risk": "把 source_date 当成 available_time"},
        {"dataset_id": "index_399101_members", "historical_pit_qualification": "NOT_PIT_QUALIFIED", "publish_time": "UNAVAILABLE", "available_time": "UNAVAILABLE", "effective_date": "PRIOR_ADJUSTMENT_FILE_MISSING", "retrieved_at": "PRIOR_PROBE_ONLY", "reason": "既有 FAIL 保持；缺口不回补", "false_pit_risk": "当前 956 只名单冒充历史"},
        {"dataset_id": "financial_statements_and_announce", "historical_pit_qualification": "NOT_PIT_QUALIFIED", "publish_time": "LOCAL_DATE_ONLY", "available_time": "UNAVAILABLE_ON_STATEMENTS", "effective_date": "NOT_APPLICABLE", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "购买报表有公告日，但官方原文时钟与版本库未建立", "false_pit_risk": "报告期替代公告日"},
        {"dataset_id": "fund_announce", "historical_pit_qualification": "NOT_PIT_QUALIFIED", "publish_time": "MAPPED_FROM_VENDOR_DATE_TO_UTC16", "available_time": "COPIED_FROM_PUBLISH_TIME", "effective_date": "NOT_APPLICABLE", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "两字段数值相等是写入逻辑，不是独立可得证据；既有审计认定 EM NOTICE_DATE 不能独立证明首发日", "false_pit_risk": "因数值相等而认为语义相同"},
        {"dataset_id": "financial_restatement_events", "historical_pit_qualification": "NOT_PIT_QUALIFIED", "publish_time": "REVISION_FLAG_TIME_ONLY", "available_time": "COPIED_FROM_PUBLISH_TIME", "effective_date": "NOT_APPLICABLE", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "修订标记混合 EM 更新日期与 CSMAR 差错更正日，且无旧版本科目", "false_pit_risk": "把 True 标记当成可还原历史版本"},
        {"dataset_id": "fund_pit", "historical_pit_qualification": "NOT_PIT_QUALIFIED", "publish_time": "INHERITED", "available_time": "INHERITED_AND_EQUAL_TO_PUBLISH", "effective_date": "NOT_APPLICABLE", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "长表结构虽按 available_time 使用，但时钟继承自不合格公告映射，且覆盖落后，不能判定 PIT 合格", "false_pit_risk": "因存在 available_time 字段判定 PIT 合格"},
        {"dataset_id": "astock_st_history", "historical_pit_qualification": "NOT_PIT_QUALIFIED", "publish_time": "UNAVAILABLE_LOCALLY", "available_time": "UNAVAILABLE", "effective_date": "RULES_REQUIRE_START_DATE_BUT_LOCAL_EVENT_TABLE_MISSING", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "仅有当前特别处理截面", "false_pit_risk": "当前 ST 回填历史"},
        {"dataset_id": "astock_suspend_history", "historical_pit_qualification": "PIT_QUALIFIED_WITH_LIMITATIONS", "publish_time": "UNAVAILABLE", "available_time": "UNAVAILABLE", "effective_date": "TRADE_DATE_FLAG_IN_PURCHASED_PANEL", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "购买日线有停牌标记，但是否等于当时已公告状态未用官方事件核验", "false_pit_risk": "把日线标记当成公告 PIT"},
        {"dataset_id": "astock_delist_history", "historical_pit_qualification": "UNKNOWN", "publish_time": "UNAVAILABLE", "available_time": "UNAVAILABLE", "effective_date": "DELIST_DATE_IN_CURRENT_MASTER", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "主数据含退市日，完整事件链未核验", "false_pit_risk": "仅凭退市日推断全过程"},
        {"dataset_id": "name_changes", "historical_pit_qualification": "PIT_QUALIFIED_WITH_LIMITATIONS", "publish_time": "ANNOUNCE_DATE_PRESENT", "available_time": "UNAVAILABLE", "effective_date": "CHANGE_DATE_PRESENT", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "事件表区分变更日与公告日，但是否覆盖全部简称变更未独立核验", "false_pit_risk": "只用当前简称"},
        {"dataset_id": "astock_share_capital_history", "historical_pit_qualification": "PIT_QUALIFIED_WITH_LIMITATIONS", "publish_time": "UNAVAILABLE", "available_time": "UNAVAILABLE", "effective_date": "DAILY_SHARE_FIELDS_IN_PURCHASED_PANEL", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "购买日线有股本，无股本变动公告时钟；独立目录为空", "false_pit_risk": "流通股本替代总股本"},
        {"dataset_id": "etf_nav", "historical_pit_qualification": "NOT_PIT_QUALIFIED", "publish_time": "UNAVAILABLE_LOCALLY", "available_time": "UNAVAILABLE_LOCALLY", "effective_date": "NAV_DATE_ONLY", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "规则要求次日披露，本地表无公布时间", "false_pit_risk": "净值日期当成公布日"},
        {"dataset_id": "etf_share", "historical_pit_qualification": "NOT_PIT_QUALIFIED", "publish_time": "UNAVAILABLE_LOCALLY", "available_time": "UNAVAILABLE_LOCALLY", "effective_date": "SHARE_DATE_ONLY", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "份额首次公布时间未验证", "false_pit_risk": "份额所属日当成公布日"},
        {"dataset_id": "industry_index_daily_sw", "historical_pit_qualification": "UNKNOWN", "publish_time": "NOT_APPLICABLE_BAR", "available_time": "NOT_APPLICABLE_BAR", "effective_date": "NOT_APPLICABLE_BAR", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "行情条本身不是成分 PIT；官方历史日线本轮未下载验证", "false_pit_risk": "用行业日线存在推断行业成分 PIT"},
        {"dataset_id": "industry_index_daily_citic", "historical_pit_qualification": "UNKNOWN", "publish_time": "NOT_APPLICABLE_BAR", "available_time": "NOT_APPLICABLE_BAR", "effective_date": "NOT_APPLICABLE_BAR", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "本地缺失，官方历史获取未验证", "false_pit_risk": "第三方库可下载即视为官方资格"},
        {"dataset_id": "industry_index_daily_csi_cnindex_sz", "historical_pit_qualification": "PIT_QUALIFIED_WITH_LIMITATIONS", "publish_time": "NOT_APPLICABLE_BAR", "available_time": "NOT_APPLICABLE_BAR", "effective_date": "NOT_APPLICABLE_BAR", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "本地部分行业类日线可作为行情历史，但分类不完整且多条停更；成分/权重仍非 PIT", "false_pit_risk": "28 只名称含行业指数代表完整体系"},
        {"dataset_id": "industry_members_history", "historical_pit_qualification": "NOT_PIT_QUALIFIED", "publish_time": "UNAVAILABLE", "available_time": "UNAVAILABLE", "effective_date": "UNKNOWN", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "仅部分指数成分快照，申万/中信完整行业成分本地不存在", "false_pit_risk": "行业日线替代行业成分"},
        {"dataset_id": "industry_weights_history", "historical_pit_qualification": "NOT_PIT_QUALIFIED", "publish_time": "UNAVAILABLE", "available_time": "UNAVAILABLE", "effective_date": "UNKNOWN", "retrieved_at": "NOT_COLLECTED_THIS_ROUND", "reason": "与行业成分同样缺少公布时间与完整分类", "false_pit_risk": "当前行业归属回填"},
    ]
    write_csv("pit_qualification_matrix.csv", pit_rows, PIT_FIELDS)

    evidence = [
        {"evidence_id": "E01", "checked_at": "2026-12-28", "evidence_grade": "OFFICIAL_FAQ_PDF", "source_owner": "中证指数有限公司", "title": "业务常见问题答疑", "url_or_local_ref": "https://oss-ch.csindex.com.cn/offenquestion/常见问题答疑.pdf", "fact": "官网免费公开编制方案、最新一期样本列表、截至上月末样本权重、近五年历史点位；商业数据产品需联系市场服务部；部分指数不能下载权重；历史行情从发布日起展示", "used_for": "index_members/index_weights/industry_index_daily"},
        {"evidence_id": "E02", "checked_at": "2026-12-28", "evidence_grade": "OFFICIAL_FAQ_PDF", "source_owner": "中证指数有限公司", "title": "FAQ 第16条 定期调样提前公告", "url_or_local_ref": "https://oss-ch.csindex.com.cn/offenquestion/常见问题答疑.pdf", "fact": "官网首页或指数信息页披露样本调整信息；生效日前可在指数页查阅拟生效样本。官网公告 HTML 本轮抓取超时", "used_for": "index_adjustment_announce_events"},
        {"evidence_id": "E03", "checked_at": "2026-12-28", "evidence_grade": "OFFICIAL_NOTICE_PDF_PLUS_MEDIA_REPRINT", "source_owner": "中证指数有限公司", "title": "部分指数样本调整名单附件", "url_or_local_ref": "https://oss-ch.csindex.com.cn/notice/20261127153013-附件：部分指数样本调整名单.pdf", "fact": "官方附件给出调入调出名单，OSS 文件名含 20261127153013；该附件本身未写生效日。生效日 2026-12-11 收市后来自媒体转载的官方公告文本，官方公告 HTML 本轮未成功抓取", "used_for": "index_adjustment_effective_events"},
        {"evidence_id": "E04", "checked_at": "2026-12-28", "evidence_grade": "OFFICIAL_NOTICE_PDF", "source_owner": "深圳证券交易所 / 深圳证券信息有限公司", "title": "关于调整深证成指、创业板指等样本股的公告", "url_or_local_ref": "https://www.cnindex.com.cn/zh_information/notices_news/2026/202611/P020261127658591088278.pdf", "fact": "2026-11-27 公告，2026-12-14 实施样本定期调整；公告日与生效日分离", "used_for": "index_adjustment_effective_events"},
        {"evidence_id": "E05", "checked_at": "2026-12-28", "evidence_grade": "PRIOR_LOCAL_PROBE", "source_owner": "深圳证券信息有限公司", "title": "399101 既有只读探测", "url_or_local_ref": "Index_399101_Future_Daily_PIT_Capture_Readiness_v1", "fact": "detail 可取当前名单；带历史日期仍返回当前截面；历史调样文件不存在；日频 PIT FAIL。本轮未重跑", "used_for": "index_399101_members"},
        {"evidence_id": "E06", "checked_at": "2026-12-28", "evidence_grade": "LOCAL_CODE", "source_owner": "local fund_cn adapters", "title": "EmNoticeAnnounceAdapter / as_utc", "url_or_local_ref": "qlib/contrib/data/fund_cn/adapters/em_announce.py and announce.py", "fact": "NOTICE_DATE 写入 revision=0 且 available_time=publish_time；UPDATE_DATE>NOTICE 写入 revision=1 且 is_restatement=True；纯日期映射到 UTC 16:00", "used_for": "fund_announce/financial_restatement_events"},
        {"evidence_id": "E07", "checked_at": "2026-12-28", "evidence_grade": "PRIOR_LOCAL_AUDIT", "source_owner": "Earnings_Quality_Announcement_Time_Source_Audit_v1", "title": "公告时间字段来源链", "url_or_local_ref": "Earnings_Quality_Research_v1/Earnings_Quality_Announcement_Time_Source_Audit_v1", "fact": "publish≡available 率 1.0；CSMAR 无独立首发公告日；独立首发披露日 UNVERIFIABLE；EM NOTICE_DATE 对 2010 年前历史期不是可靠首发披露日", "used_for": "fund_announce"},
        {"evidence_id": "E08", "checked_at": "2026-12-28", "evidence_grade": "LOCAL_RECON", "source_owner": "purchased statements", "title": "三表键对账", "url_or_local_ref": "local_recon_facts.json", "fact": "income 247888 / balance 239392 / cashflow 247502；ledger 资产负债表缺 8496、现金流量表缺 386；income 键包含另外两表", "used_for": "financial_statements_and_announce"},
        {"evidence_id": "E09", "checked_at": "2026-12-28", "evidence_grade": "LOCAL_RECON", "source_owner": "local announce.parquet", "title": "修订标记拆分", "url_or_local_ref": "local_recon_facts.json", "fact": "em_notice r0=335619；em_notice r1=231284；csmar_correct_declare r1=14647；True 合计 245931", "used_for": "financial_restatement_events"},
        {"evidence_id": "E10", "checked_at": "2026-12-28", "evidence_grade": "OFFICIAL_REGULATION", "source_owner": "中国证监会", "title": "公开募集证券投资基金信息披露管理办法 第十四条", "url_or_local_ref": "https://www.csrc.gov.cn/csrc/c106256/c1653985/content.shtml", "fact": "开放式基金不晚于每个开放日的次日披露开放日基金份额净值；净值日期与披露日分离", "used_for": "etf_nav"},
        {"evidence_id": "E11", "checked_at": "2026-12-28", "evidence_grade": "OFFICIAL_PUBLIC_PAGE", "source_owner": "上海证券交易所", "title": "ETF规模页面", "url_or_local_ref": "https://www.sse.com.cn/market/funddata/volumn/etfvolumn/", "fact": "官方存在 ETF 规模/份额披露页；本轮页面抓取未返回可用历史表，未调用 query.sse.com.cn 数据接口", "used_for": "etf_share"},
        {"evidence_id": "E12", "checked_at": "2026-12-28", "evidence_grade": "OFFICIAL_NOTICE_PLUS_DISCLOSURE_SAMPLE", "source_owner": "上海证券交易所 / 上市公司公告", "title": "2026年上市规则发布页与风险警示公告样本", "url_or_local_ref": "https://www.sse.com.cn/lawandrules/sselawsrules2025/stocks/mainipo/c/c_20260424_10816589.shtml ; http://static.cninfo.com.cn/finalpage/2026-08-01/1225452476.PDF", "fact": "上交所 2026-04-24 发布现行上市规则；官方规则正文附件本轮未完整抓取。巨潮公开公告样本显示公告日 2026-08-01、停牌日 2026-08-03、实施起始日 2026-08-04，公告日与生效日分离", "used_for": "astock_st_history"},
        {"evidence_id": "E13", "checked_at": "2026-12-28", "evidence_grade": "OFFICIAL_PUBLIC_PAGE", "source_owner": "申万宏源研究", "title": "行业分类下载页", "url_or_local_ref": "https://www.swsresearch.com/institute_sw/allIndex/downloadCenter/industryType", "fact": "官网列出农林牧渔等一级行业下载项，本轮页面日期 2026-12-27；未下载文件，未调用行情 API。指数发布页当前表主要展示风格/规模类指数，不是完整行业家族", "used_for": "industry_index_daily_sw"},
        {"evidence_id": "E14", "checked_at": "2026-12-28", "evidence_grade": "OFFICIAL_STANDARD_PDF", "source_owner": "申万宏源研究", "title": "申万行业分类标准 2021 版说明", "url_or_local_ref": "https://wxweb.swsresearch.com/swsreport/2021_08/328340.pdf", "fact": "2021-07-30 推出；一级 31、二级 134、三级 346；配套申银万国行业指数调整时间另行确定。本轮直接 PDF 抓取超时，全文由检索落盘核对", "used_for": "industry_index_daily_sw"},
        {"evidence_id": "E15", "checked_at": "2026-12-28", "evidence_grade": "OFFICIAL_OWNER_PAGE", "source_owner": "中信证券", "title": "研究业务页指数体系", "url_or_local_ref": "https://www.citics.com/newsite/business/research/research_yjfw/index.html", "fact": "官方页面称一二三级行业系列指数 484 条；历史下载、授权与费用未验证", "used_for": "industry_index_daily_citic"},
        {"evidence_id": "E16", "checked_at": "2026-12-28", "evidence_grade": "OFFICIAL_LICENSE_PAGE", "source_owner": "深圳证券信息有限公司", "title": "巨潮信息授权", "url_or_local_ref": "http://www.szsi.cn/cpfw/fwsq/hq/xxsj/jcxx.htm", "fact": "巨潮资讯网是证监会指定信息披露网站；巨潮公告商业授权需向数据营销部申请。页面未给出自动化采集许可结论", "used_for": "financial_statements_and_announce"},
        {"evidence_id": "E17", "checked_at": "2026-12-28", "evidence_grade": "PRIOR_COMPLIANCE_AUDIT", "source_owner": "Earnings_Quality_Prospective_Announcement_Source_Authorization_Decision_v1", "title": "公告源合规状态", "url_or_local_ref": "Earnings_Quality_Research_v1/Earnings_Quality_Prospective_Announcement_Source_Authorization_Decision_v1", "fact": "CNINFO/SSE/SZSE/BSE 自动访问、频率、原文保存、官方 API 均为 UNVERIFIED", "used_for": "financial_statements_and_announce"},
        {"evidence_id": "E18", "checked_at": "2026-12-28", "evidence_grade": "LOCAL_SCAN", "source_owner": "purchased warehouse", "title": "范围盘点行业分类结果", "url_or_local_ref": "Market_Data_Collection_Platform_Scope_Review_v1", "fact": "本地无 801/SI/CI；名称含行业 28 只；中信 0；不得用 28 只代表完整行业体系", "used_for": "industry_index_catalog"},
        {"evidence_id": "E19", "checked_at": "2026-12-28", "evidence_grade": "OFFICIAL_PUBLIC_PAGE", "source_owner": "深圳证券信息有限公司", "title": "国证指数网首页公告", "url_or_local_ref": "https://www.cnindex.com.cn/", "fact": "首页可见 2026-12-17 样本调整公告等近期公告日期；完整历史归档与自动化许可未验证。本轮未请求成分或调样数据接口", "used_for": "index_adjustment_announce_events"},
        {"evidence_id": "E20", "checked_at": "2026-12-28", "evidence_grade": "OFFICIAL_FAQ_PDF", "source_owner": "中证指数有限公司", "title": "中证行业分类查询", "url_or_local_ref": "https://oss-ch.csindex.com.cn/offenquestion/常见问题答疑.pdf", "fact": "FAQ 写明中证行业分类标准和分类结果可在官网行业分类查询页查询和下载；本轮未下载分类结果文件", "used_for": "industry_index_daily_csi_cnindex_sz"},
    ]
    write_csv("source_evidence_register.csv", evidence, EVI_FIELDS)

    # 行业指数目录：本地已有条目 + 官方体系缺口行
    catalog = []
    items = json.loads(SUPP.read_text())["industry_all_years"]["industry_word"]["items"]
    for it in items:
        name = it["name"]
        if "申万" in name:
            tax, level = "CSI_SHENWAN_RELATED", "UNKNOWN"
        elif "国证" in name:
            tax, level = "CNINDEX", "INDUSTRY_NAMED"
        elif "深成" in name:
            tax, level = "SZSE_COMPONENT", "INDUSTRY_NAMED"
        elif "中证" in name or "沪深300" in name:
            tax, level = "CSI", "INDUSTRY_NAMED"
        else:
            tax, level = "OTHER_LOCAL", "UNKNOWN"
        catalog.append({
            "taxonomy": tax,
            "level": level,
            "index_code": it["code"],
            "index_name": name,
            "local_present": "YES",
            "first_date": it["first"],
            "last_date": it["last"],
            "status": "LIVE" if it["last"] == "2026-12-25" else "STOPPED_OR_STALE",
            "members_pit": "NOT_PIT_QUALIFIED",
            "notes": "名称含行业；不是完整分类体系证明",
        })
    tax = json.loads(TAX.read_text())
    for label, rows in [
        ("CSI", tax["csi_sector_partial"]["csi_000928_000937_live"] + tax["csi_sector_partial"]["csi_000928_000937_stopped"]),
        ("CSI_ALLSHARE", tax["csi_sector_partial"]["allshare_sector_live"] + tax["csi_sector_partial"]["allshare_sector_stopped"]),
    ]:
        for raw in rows:
            parts = raw.split()
            code, name = parts[0], parts[1]
            last = parts[2] if len(parts) > 2 else "2026-12-25"
            catalog.append({
                "taxonomy": label,
                "level": "SECTOR_OR_INDUSTRY_LIKE",
                "index_code": code,
                "index_name": name,
                "local_present": "YES",
                "first_date": "UNKNOWN",
                "last_date": last,
                "status": "LIVE" if last == "2026-12-25" else "STOPPED_OR_STALE",
                "members_pit": "NOT_PIT_QUALIFIED",
                "notes": "行业类日线；与行业成分分开判定",
            })
    catalog.extend([
        {"taxonomy": "SW", "level": "L1_L2_L3_FAMILY", "index_code": "801xxx.SI", "index_name": "申万2021版完整行业指数体系", "local_present": "NO", "first_date": "UNKNOWN", "last_date": "UNKNOWN", "status": "MISSING_LOCALLY", "members_pit": "NOT_PIT_QUALIFIED", "notes": "官方标准一级31/二级134/三级346；本地无完整体系"},
        {"taxonomy": "CITIC", "level": "L1_L2_L3_FAMILY", "index_code": "CIxxxxxx", "index_name": "中信完整行业指数体系", "local_present": "NO", "first_date": "UNKNOWN", "last_date": "UNKNOWN", "status": "MISSING_LOCALLY", "members_pit": "NOT_PIT_QUALIFIED", "notes": "本地 0；官方历史下载与授权未验证"},
        {"taxonomy": "CSI", "level": "FULL_INDUSTRY_FAMILY", "index_code": "UNKNOWN", "index_name": "中证完整行业分类指数体系", "local_present": "PARTIAL", "first_date": "UNKNOWN", "last_date": "UNKNOWN", "status": "INCOMPLETE_AND_PARTLY_STOPPED", "members_pit": "NOT_PIT_QUALIFIED", "notes": "现有中证/全指行业类指数不能代表完整体系"},
    ])
    write_csv(
        "industry_index_catalog.csv",
        catalog,
        ["taxonomy", "level", "index_code", "index_name", "local_present", "first_date", "last_date", "status", "members_pit", "notes"],
    )
    print("sources", len(sources), "pit", len(pit_rows), "evidence", len(evidence), "industry", len(catalog))


if __name__ == "__main__":
    main()
