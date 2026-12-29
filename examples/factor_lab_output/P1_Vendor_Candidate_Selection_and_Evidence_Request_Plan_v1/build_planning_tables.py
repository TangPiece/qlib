#!/usr/bin/env python3
"""生成本包只读规划用的候选矩阵、询证对象和询证清单。

本脚本只写入本包输出目录，不访问供应商，不修改保护区数据。
候选范围仅来自既有审计与本地已购资产登记，不新增外部来源搜索。
"""

from __future__ import annotations

import csv
from pathlib import Path

OUT = Path(__file__).resolve().parent

# 六个 P1 数据集的当前资格状态，沿用 v6，不因本轮规划改写
CURRENT = "INSUFFICIENT_EVIDENCE"


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    """把规划表写成 UTF-8 CSV；空值一律写成 UNKNOWN，避免静默留空。"""
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            clean = {k: (row.get(k) if row.get(k) not in (None, "") else "UNKNOWN") for k in fieldnames}
            writer.writerow(clean)


def candidate_rows() -> list[dict[str, str]]:
    """列出六个数据集的候选来源。未联系来源的能力保持 UNKNOWN。"""
    rows: list[dict[str, str]] = []

    def add(**kwargs: str) -> None:
        base = {
            "current_dataset_decision": CURRENT,
            "contact_this_round": "NO",
            "fee_status": "UNKNOWN",
            "license_status": "UNKNOWN",
            "historical_authorization_status": "UNKNOWN",
            "vendor_first_available_evidence_status": "UNKNOWN",
            "sample_status": "NO_SAMPLE",
        }
        base.update(kwargs)
        rows.append(base)

    # A01：官方最新名单、商业历史库未知、本地快照和 Qlib 区间都不是 PIT 证据
    add(
        dataset_id="A01",
        inquiry_object="A01_INDEX_MEMBERSHIP",
        candidate_id="A01_C01",
        candidate_name="中证指数有限公司官网最新样本列表",
        candidate_class="OFFICIAL_PRIMARY",
        officiality="OFFICIAL",
        documented_capability="FAQ 写明官网免费公开最新一期股票指数样本列表",
        known_gap="公开口径是最新一期，不是完整历史日频成分库；无公开版本档案",
        evaluation_status="RETAIN_FOR_FUTURE_EVIDENCE_REQUEST",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 E01",
        notes="当前名单不能回填历史成分",
    )
    add(
        dataset_id="A01",
        inquiry_object="A01_INDEX_MEMBERSHIP",
        candidate_id="A01_C02",
        candidate_name="中证指数商业数据产品",
        candidate_class="OFFICIAL_COMMERCIAL_UNKNOWN",
        officiality="OFFICIAL_OWNER_UNCONTACTED",
        documented_capability="FAQ 写明商业数据产品需联系市场服务部",
        known_gap="是否提供历史成分、版本链和首次可得时间均未验证",
        evaluation_status="RETAIN_FOR_FUTURE_EVIDENCE_REQUEST",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 E01",
        notes="本轮未联系；不得假设其具备 PIT 能力",
    )
    add(
        dataset_id="A01",
        inquiry_object="A01_INDEX_MEMBERSHIP",
        candidate_id="A01_C03",
        candidate_name="本地购买 index_members 月度快照",
        candidate_class="LOCAL_PURCHASED_BASELINE",
        officiality="PURCHASED_LOCAL",
        documented_capability="仓库成分多为月末附近 asof 快照",
        known_gap="无公布时间和版本链；不能证明历史 PIT",
        evaluation_status="BASELINE_ONLY_NOT_PIT",
        pit_use_this_round="NO",
        evidence_refs="DATA_CATALOG index_members；source_registry index_members",
        notes="Registry 已标明 current_snapshot_not_historical_pit",
    )
    add(
        dataset_id="A01",
        inquiry_object="A01_INDEX_MEMBERSHIP",
        candidate_id="A01_C04",
        candidate_name="Qlib instruments CSI300 区间",
        candidate_class="LOCAL_DERIVED_NOT_AUTHORITY",
        officiality="ENGINE_INTERVAL",
        documented_capability="协议主窗口使用 csi300.txt 区间",
        known_gap="v6 规定 Qlib instruments 区间存在不构成历史成分 PIT 证据；历史切换日未逐次核对官方生效日",
        evaluation_status="NOT_ELIGIBLE_AS_SOLE_SOURCE",
        pit_use_this_round="NO",
        evidence_refs="P1 v6 p1_dataset_acceptance_criteria A01 不通过条件",
        notes="研究可继续使用该区间做引擎宇宙，但不能把它写成 PIT 合格证据",
    )
    add(
        dataset_id="A01",
        inquiry_object="A01_INDEX_MEMBERSHIP",
        candidate_id="A01_C05",
        candidate_name="第三方转载或接口线索",
        candidate_class="THIRD_PARTY_CLUE_ONLY",
        officiality="UNVERIFIED_THIRD_PARTY",
        documented_capability="既有审计只允许第三方作线索",
        known_gap="本轮未搜索新供应商；授权链和首次可得证据未知",
        evaluation_status="NOT_ELIGIBLE_AS_SOLE_SOURCE",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 source_qualification_matrix",
        notes="不能单独证明官方资格",
    )

    # A04：官方公告渠道存在，本地无事件表
    add(
        dataset_id="A04",
        inquiry_object="A04_INDEX_ADJUSTMENT_EVENT",
        candidate_id="A04_C01",
        candidate_name="中证指数有限公司官方调整公告",
        candidate_class="OFFICIAL_PRIMARY",
        officiality="OFFICIAL",
        documented_capability="官网披露样本调整信息；2026-11-27 附件给出调入调出名单",
        known_gap="完整历史归档、公告时刻精度和自动化许可未验证；本地无事件表",
        evaluation_status="RETAIN_FOR_FUTURE_EVIDENCE_REQUEST",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 E02 E03",
        notes="单次公告核验不等于完整历史事件研究",
    )
    add(
        dataset_id="A04",
        inquiry_object="A04_INDEX_ADJUSTMENT_EVENT",
        candidate_id="A04_C02",
        candidate_name="深圳证券信息有限公司 / 国证指数官方调整公告",
        candidate_class="OFFICIAL_PRIMARY",
        officiality="OFFICIAL",
        documented_capability="2026-11-27 公告、2026-12-14 实施，公告日与生效日分离",
        known_gap="完整历史归档和自动化许可未验证",
        evaluation_status="RETAIN_FOR_FUTURE_EVIDENCE_REQUEST",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 E04 E19",
        notes="当前 A04 正式窗口以 CSI300 研究为主，国证公告保留为官方对照渠道",
    )
    add(
        dataset_id="A04",
        inquiry_object="A04_INDEX_ADJUSTMENT_EVENT",
        candidate_id="A04_C03",
        candidate_name="本地调整事件表",
        candidate_class="LOCAL_PURCHASED_BASELINE",
        officiality="LOCAL_ABSENT",
        documented_capability="既有审计确认本地无调整公告事件表，也无生效日事件表",
        known_gap="本地无事件表；不得由 asof_date 或相邻快照推断事件",
        evaluation_status="BASELINE_ONLY_NOT_PIT",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 qualification_report",
        notes="缺口本身被登记为基线事实，不构成候选能力",
    )
    add(
        dataset_id="A04",
        inquiry_object="A04_INDEX_ADJUSTMENT_EVENT",
        candidate_id="A04_C04",
        candidate_name="媒体转载公告",
        candidate_class="THIRD_PARTY_CLUE_ONLY",
        officiality="MEDIA_REPRINT",
        documented_capability="中证 2026-12-11 收市后生效目前主要来自媒体转载",
        known_gap="转载不能代替官方原文和附件哈希",
        evaluation_status="NOT_ELIGIBLE_AS_SOLE_SOURCE",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 E03",
        notes="只能提示去核官方原文",
    )

    # A05：官方披露与已购报表分开
    add(
        dataset_id="A05",
        inquiry_object="A05_FIRST_DISCLOSURE_VERSION",
        candidate_id="A05_C01",
        candidate_name="巨潮资讯官方披露",
        candidate_class="OFFICIAL_PRIMARY",
        officiality="OFFICIAL_DISCLOSURE_CHANNEL",
        documented_capability="证监会指定信息披露网站；公开公告含标题和时间",
        known_gap="商业授权需申请；自动访问、频率、原文保存未验证；无独立首发版本库",
        evaluation_status="RETAIN_FOR_FUTURE_EVIDENCE_REQUEST",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 E16 E17",
        notes="公开可读不等于历史 PIT 合格",
    )
    add(
        dataset_id="A05",
        inquiry_object="A05_FIRST_DISCLOSURE_VERSION",
        candidate_id="A05_C02",
        candidate_name="上交所 / 深交所官方披露",
        candidate_class="OFFICIAL_PRIMARY",
        officiality="OFFICIAL_DISCLOSURE_CHANNEL",
        documented_capability="交易所披露渠道存在",
        known_gap="自动访问与完整历史下载未验证",
        evaluation_status="RETAIN_FOR_FUTURE_EVIDENCE_REQUEST",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 E17",
        notes="与巨潮一并作为官方原文对照",
    )
    add(
        dataset_id="A05",
        inquiry_object="A05_FIRST_DISCLOSURE_VERSION",
        candidate_id="A05_C03",
        candidate_name="北京证券交易所官方披露",
        candidate_class="OFFICIAL_PRIMARY",
        officiality="OFFICIAL_DISCLOSURE_CHANNEL",
        documented_capability="既有合规审计将 BSE 自动访问记为 UNVERIFIED",
        known_gap="访问、覆盖和授权均未验证",
        evaluation_status="RETAIN_FOR_FUTURE_EVIDENCE_REQUEST",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 E17",
        notes="当前正式窗口以 CSI300/CSI800 为主，BSE 不因未验证而被静默排除出官方渠道清单",
    )
    add(
        dataset_id="A05",
        inquiry_object="A05_FIRST_DISCLOSURE_VERSION",
        candidate_id="A05_C04",
        candidate_name="本地购买三表最终值",
        candidate_class="LOCAL_PURCHASED_BASELINE",
        officiality="PURCHASED_LOCAL",
        documented_capability="利润表 247888 行 / 5891 代码",
        known_gap="最终值可能含修订；无首发版本库；披露时钟未独立验证",
        evaluation_status="BASELINE_ONLY_NOT_PIT",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 E08",
        notes="报告期数值存在不等于首发版本可恢复",
    )
    add(
        dataset_id="A05",
        inquiry_object="A05_FIRST_DISCLOSURE_VERSION",
        candidate_id="A05_C05",
        candidate_name="本地已购 CSMAR",
        candidate_class="LOCAL_PURCHASED_BASELINE",
        officiality="PURCHASED_LOCAL",
        documented_capability="本地有季度合并宽表和原始分子库",
        known_gap="无独立首发公告日；版权声明存在；使用限制 UNKNOWN",
        evaluation_status="BASELINE_ONLY_NOT_PIT",
        pit_use_this_round="NO",
        evidence_refs="Earnings_Quality_Announcement_Time_Source_Audit_v1；DATA_CATALOG csmar",
        notes="不能把 CSMAR 最终值当成首发版本",
    )
    add(
        dataset_id="A05",
        inquiry_object="A05_FIRST_DISCLOSURE_VERSION",
        candidate_id="A05_C06",
        candidate_name="本地 fund_announce / 东方财富 NOTICE_DATE",
        candidate_class="LOCAL_DERIVED_NOT_AUTHORITY",
        officiality="VENDOR_OR_PURCHASED_STAGING",
        documented_capability="publish_time 与 available_time 全表相等，由日期映射到 UTC 16:00",
        known_gap="独立首发披露日 UNVERIFIABLE；2010 年前 EM NOTICE_DATE 不是可靠首发披露日",
        evaluation_status="NOT_ELIGIBLE_AS_SOLE_SOURCE",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 E06 E07",
        notes="不得用 publish_time 推断真实首发披露日",
    )
    add(
        dataset_id="A05",
        inquiry_object="A05_FIRST_DISCLOSURE_VERSION",
        candidate_id="A05_C07",
        candidate_name="本地 fund_pit 长表",
        candidate_class="LOCAL_DERIVED_NOT_AUTHORITY",
        officiality="DERIVED",
        documented_capability="available_time 继承公告映射",
        known_gap="时钟继承不合格公告映射，HISTORICAL_PIT 为 NOT_PIT_QUALIFIED",
        evaluation_status="NOT_ELIGIBLE_AS_SOLE_SOURCE",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 source_qualification_matrix fund_pit",
        notes="派生表不能修复上游时钟",
    )

    # A06：必须独立于 A05
    add(
        dataset_id="A06",
        inquiry_object="A06_RESTATEMENT_VERSION_CHAIN",
        candidate_id="A06_C01",
        candidate_name="巨潮 / 交易所官方更正或修订公告",
        candidate_class="OFFICIAL_PRIMARY",
        officiality="OFFICIAL_DISCLOSURE_CHANNEL",
        documented_capability="更正和补充公告在官方披露渠道理论上存在",
        known_gap="完整修订事件库和版本还原能力 UNKNOWN；自动化许可 UNVERIFIED",
        evaluation_status="RETAIN_FOR_FUTURE_EVIDENCE_REQUEST",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 financial_restatement_events",
        notes="A06 必须独立验收，不能沿用 A05 结论",
    )
    add(
        dataset_id="A06",
        inquiry_object="A06_RESTATEMENT_VERSION_CHAIN",
        candidate_id="A06_C02",
        candidate_name="本地 CSMAR 差错更正披露日期",
        candidate_class="LOCAL_PURCHASED_BASELINE",
        officiality="PURCHASED_LOCAL",
        documented_capability="csmar_correct_declare r1 共 14647 条",
        known_gap="只有更正披露日期，不能证明可还原旧版本科目",
        evaluation_status="BASELINE_ONLY_NOT_PIT",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 E09",
        notes="DeclareDate 不是完整版本链",
    )
    add(
        dataset_id="A06",
        inquiry_object="A06_RESTATEMENT_VERSION_CHAIN",
        candidate_id="A06_C03",
        candidate_name="本地东方财富 UPDATE_DATE>NOTICE_DATE 修订标记",
        candidate_class="LOCAL_DERIVED_NOT_AUTHORITY",
        officiality="VENDOR_OR_PURCHASED_STAGING",
        documented_capability="em_notice r1 共 231284 条",
        known_gap="标记来自更新日晚于公告日，不是已证明的官方更正版本库",
        evaluation_status="NOT_ELIGIBLE_AS_SOLE_SOURCE",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 E06 E09",
        notes="不得把供应商更新时间写成官方修订时间",
    )

    # A07：官方风险警示公告 vs 当前截面/简称代理
    add(
        dataset_id="A07",
        inquiry_object="A07_HISTORICAL_ST_EVENT",
        candidate_id="A07_C01",
        candidate_name="上交所 / 深交所风险警示公告",
        candidate_class="OFFICIAL_PRIMARY",
        officiality="OFFICIAL_RULES_AND_DISCLOSURE",
        documented_capability="公开样本同时给出公告日、停牌日和实施起始日",
        known_gap="完整历史事件库、首次可得时间和自动化许可未验证",
        evaluation_status="RETAIN_FOR_FUTURE_EVIDENCE_REQUEST",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 E12",
        notes="规则要求披露，不等于本地已有事件链",
    )
    add(
        dataset_id="A07",
        inquiry_object="A07_HISTORICAL_ST_EVENT",
        candidate_id="A07_C02",
        candidate_name="巨潮资讯上市公司风险警示公告",
        candidate_class="OFFICIAL_PRIMARY",
        officiality="OFFICIAL_DISCLOSURE_CHANNEL",
        documented_capability="公开公告样本可区分公告日与实施日",
        known_gap="完整历史归档和商业授权 UNKNOWN",
        evaluation_status="RETAIN_FOR_FUTURE_EVIDENCE_REQUEST",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 E12 E16",
        notes="须包含已退市证券",
    )
    add(
        dataset_id="A07",
        inquiry_object="A07_HISTORICAL_ST_EVENT",
        candidate_id="A07_C03",
        candidate_name="本地 security_master 当前 ST 截面",
        candidate_class="LOCAL_PURCHASED_BASELINE",
        officiality="PURCHASED_LOCAL",
        documented_capability="当前特别处理字段可描述当前截面",
        known_gap="无独立历史 ST 表；当前截面不可回填",
        evaluation_status="BASELINE_ONLY_NOT_PIT",
        pit_use_this_round="NO",
        evidence_refs="DATA_CATALOG security_master；Market_Data_Source_Qualification_v1",
        notes="只能描述当前 ST 分布",
    )
    add(
        dataset_id="A07",
        inquiry_object="A07_HISTORICAL_ST_EVENT",
        candidate_id="A07_C04",
        candidate_name="本地 name_changes 历史简称",
        candidate_class="LOCAL_DERIVED_NOT_AUTHORITY",
        officiality="PURCHASED_LOCAL",
        documented_capability="13749 行简称变更，含变更日期和公告日期",
        known_gap="简称变更不是独立 ST 事件链；不得由简称推断历史 ST",
        evaluation_status="NOT_ELIGIBLE_AS_SOLE_SOURCE",
        pit_use_this_round="NO",
        evidence_refs="DATA_CATALOG name_changes；v6 A07 不通过条件",
        notes="现用简称代理必须继续披露限制",
    )

    # B05 成分
    add(
        dataset_id="B05",
        inquiry_object="B05_INDUSTRY_MEMBERSHIP",
        candidate_id="B05_M01",
        candidate_name="申万宏源研究官方行业分类",
        candidate_class="OFFICIAL_PRIMARY",
        officiality="OFFICIAL",
        documented_capability="官网有行业分类下载页；2021 版一级 31、二级 134、三级 346",
        known_gap="本轮未下载；历史版本还原、使用许可和首次可得时间 UNKNOWN",
        evaluation_status="RETAIN_FOR_FUTURE_EVIDENCE_REQUEST",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 E13 E14",
        notes="分类标准切换后不得用新版回填旧时期",
    )
    add(
        dataset_id="B05",
        inquiry_object="B05_INDUSTRY_MEMBERSHIP",
        candidate_id="B05_M02",
        candidate_name="中证指数有限公司行业分类查询",
        candidate_class="OFFICIAL_PRIMARY",
        officiality="OFFICIAL",
        documented_capability="FAQ 写明中证行业分类标准和分类结果可查询下载",
        known_gap="本轮未下载；历史分类版本还原未验证",
        evaluation_status="RETAIN_FOR_FUTURE_EVIDENCE_REQUEST",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 E20",
        notes="须保留当时生效的分类体系版本",
    )
    add(
        dataset_id="B05",
        inquiry_object="B05_INDUSTRY_MEMBERSHIP",
        candidate_id="B05_M03",
        candidate_name="中信证券研究部行业分类渠道",
        candidate_class="OFFICIAL_PRIMARY",
        officiality="OFFICIAL_OWNER_CHANNEL_UNVERIFIED_ACCESS",
        documented_capability="官方页面称一二三级行业系列指数 484 条",
        known_gap="分类历史、下载路径、授权和费用未验证；本地中信行业为 0",
        evaluation_status="RETAIN_FOR_FUTURE_EVIDENCE_REQUEST",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 E15",
        notes="行业指数条数不能代替历史成分",
    )
    add(
        dataset_id="B05",
        inquiry_object="B05_INDUSTRY_MEMBERSHIP",
        candidate_id="B05_M04",
        candidate_name="本地 CSI300 申万一级推断区间",
        candidate_class="LOCAL_PURCHASED_BASELINE",
        officiality="LOCAL_INFERRED",
        documented_capability="覆盖 948/949 只，退出日为推断",
        known_gap="退出日推断；无权重；不能代表全市场历史分类 PIT",
        evaluation_status="BASELINE_ONLY_NOT_PIT",
        pit_use_this_round="NO",
        evidence_refs="Data_Acquisition_and_Research_Value_Decision_v1 local_recon_facts",
        notes="只可用于 CSI300 推断式行业诊断并披露限制",
    )
    add(
        dataset_id="B05",
        inquiry_object="B05_INDUSTRY_MEMBERSHIP",
        candidate_id="B05_M05",
        candidate_name="本地 fund_industry_map",
        candidate_class="LOCAL_DERIVED_NOT_AUTHORITY",
        officiality="LOCAL_STAGING",
        documented_capability="每只股票仅 1 行，as_of 最大 2025-03-31",
        known_gap="不是历史行业成分区间",
        evaluation_status="NOT_ELIGIBLE_AS_SOLE_SOURCE",
        pit_use_this_round="NO",
        evidence_refs="DATA_CATALOG fund_industry_map",
        notes="不能默认用当前行业回填",
    )
    add(
        dataset_id="B05",
        inquiry_object="B05_INDUSTRY_MEMBERSHIP",
        candidate_id="B05_M06",
        candidate_name="本地行业类指数快照或行业指数日线",
        candidate_class="LOCAL_DERIVED_NOT_AUTHORITY",
        officiality="MIXED_LOCAL",
        documented_capability="仓库 28 只名称含行业的指数；行业日线部分覆盖",
        known_gap="行业指数日线不是行业历史成分",
        evaluation_status="NOT_ELIGIBLE_AS_SOLE_SOURCE",
        pit_use_this_round="NO",
        evidence_refs="Market_Data_Source_Qualification_v1 E18",
        notes="B06 不进入本包询证对象",
    )

    # B05 权重：必须独立询证
    add(
        dataset_id="B05",
        inquiry_object="B05_INDUSTRY_WEIGHT",
        candidate_id="B05_W01",
        candidate_name="申万 / 中证 / 中信官方行业权重",
        candidate_class="OFFICIAL_PRIMARY",
        officiality="OFFICIAL_UNVERIFIED_WEIGHT_ARCHIVE",
        documented_capability="既有审计确认本地无历史行业权重",
        known_gap="是否存在带 weight_date 和首次可得时间的官方历史权重档案 UNKNOWN",
        evaluation_status="RETAIN_FOR_FUTURE_EVIDENCE_REQUEST",
        pit_use_this_round="NO",
        evidence_refs="Data_Acquisition_and_Research_Value_Decision_v1 B05 缺口",
        notes="即使成分来自官方，权重仍须单独证明",
    )
    add(
        dataset_id="B05",
        inquiry_object="B05_INDUSTRY_WEIGHT",
        candidate_id="B05_W02",
        candidate_name="本地指数成分权重 index_weights",
        candidate_class="LOCAL_PURCHASED_BASELINE",
        officiality="PURCHASED_LOCAL",
        documented_capability="本地有指数样本权重快照，source_date 可能不等于 asof_date",
        known_gap="这是指数成分权重，不是行业权重；且无完整 PIT 版本链",
        evaluation_status="NOT_ELIGIBLE_AS_SOLE_SOURCE",
        pit_use_this_round="NO",
        evidence_refs="DATA_CATALOG index_weights；source_registry index_weights",
        notes="不得把指数权重表改记为行业权重",
    )
    add(
        dataset_id="B05",
        inquiry_object="B05_INDUSTRY_WEIGHT",
        candidate_id="B05_W03",
        candidate_name="由行业成分等权或市值推算的权重",
        candidate_class="LOCAL_DERIVED_NOT_AUTHORITY",
        officiality="DERIVED_NOT_OFFICIAL",
        documented_capability="本地没有已验收的行业权重推算协议",
        known_gap="推算权重不能代替官方或供应商权重记录",
        evaluation_status="NOT_ELIGIBLE_AS_SOLE_SOURCE",
        pit_use_this_round="NO",
        evidence_refs="P1 v6 B05 权重独立验收规则",
        notes="weight_available_time 不能由推算日代替",
    )
    return rows


def inquiry_rows() -> list[dict[str, str]]:
    """登记询证对象。B05 成分与权重必须分开。"""
    return [
        {
            "inquiry_object": "A01_INDEX_MEMBERSHIP",
            "dataset_id": "A01",
            "object_name": "指数历史成分",
            "independent_of": "A04_INDEX_ADJUSTMENT_EVENT",
            "current_research_need": "EXISTING_RESEARCH_REQUIREMENT",
            "depends_on": "A04 事件记录；A04 未通过或 A01_EVENT_LINKAGE 不为 PASS 时不能 SAMPLE_PASS",
            "current_decision": CURRENT,
            "window_unknown_objects_excluded_from_sample_stats": "指数调整事件与成分变更研究窗口 UNKNOWN，不得补造",
            "notes": "Qlib 区间和月度快照只作基线",
        },
        {
            "inquiry_object": "A04_INDEX_ADJUSTMENT_EVENT",
            "dataset_id": "A04",
            "object_name": "指数调整公告、公布日和生效日",
            "independent_of": "NONE",
            "current_research_need": "EXISTING_RESEARCH_REQUIREMENT",
            "depends_on": "须能支持 A01 历史成分版本回放",
            "current_decision": CURRENT,
            "window_unknown_objects_excluded_from_sample_stats": "指数调整事件与成分变更研究窗口 UNKNOWN，不得补造",
            "notes": "须保留原文、附件、公布时间和生效时段",
        },
        {
            "inquiry_object": "A05_FIRST_DISCLOSURE_VERSION",
            "dataset_id": "A05",
            "object_name": "财报首次披露版本",
            "independent_of": "A06_RESTATEMENT_VERSION_CHAIN",
            "current_research_need": "EXISTING_RESEARCH_REQUIREMENT",
            "depends_on": "历史财报选股需要 A05 与 A06 分别通过",
            "current_decision": CURRENT,
            "window_unknown_objects_excluded_from_sample_stats": "财报首次披露及修订影响研究窗口 UNKNOWN，不得补造",
            "notes": "触及 2007-2009 公告时间的窗口继续 BLOCKED_PIT_DATA",
        },
        {
            "inquiry_object": "A06_RESTATEMENT_VERSION_CHAIN",
            "dataset_id": "A06",
            "object_name": "财报更正、修订及版本链",
            "independent_of": "A05_FIRST_DISCLOSURE_VERSION",
            "current_research_need": "EXISTING_RESEARCH_REQUIREMENT",
            "depends_on": "版本链必须能从 A05 first_version_id 开始",
            "current_decision": CURRENT,
            "window_unknown_objects_excluded_from_sample_stats": "财报首次披露及修订影响研究窗口 UNKNOWN，不得补造",
            "notes": "不得用 A05 通过代替 A06",
        },
        {
            "inquiry_object": "A07_HISTORICAL_ST_EVENT",
            "dataset_id": "A07",
            "object_name": "历史 ST 状态",
            "independent_of": "NONE",
            "current_research_need": "EXISTING_RESEARCH_REQUIREMENT",
            "depends_on": "可独立评估；取得 ST 数据不能解除 399101 成分 PIT FAIL",
            "current_decision": CURRENT,
            "window_unknown_objects_excluded_from_sample_stats": "全市场评分 ST 过滤为潜在用途，不构成当前采购需求",
            "notes": "必须包含已退市证券和窗口起点时仍有效的 ST 状态",
        },
        {
            "inquiry_object": "B05_INDUSTRY_MEMBERSHIP",
            "dataset_id": "B05",
            "object_name": "行业历史成分",
            "independent_of": "B05_INDUSTRY_WEIGHT",
            "current_research_need": "EXISTING_RESEARCH_REQUIREMENT",
            "depends_on": "当前 G1 只覆盖已确认正式研究需求；CSI1000 D4 不进入当前分母",
            "current_decision": CURRENT,
            "window_unknown_objects_excluded_from_sample_stats": "CSI1000 D4 为潜在用途，不构成当前采购需求",
            "notes": "须保留当时分类版本，退出日不能只靠推断",
        },
        {
            "inquiry_object": "B05_INDUSTRY_WEIGHT",
            "dataset_id": "B05",
            "object_name": "行业历史权重",
            "independent_of": "B05_INDUSTRY_MEMBERSHIP",
            "current_research_need": "EXISTING_RESEARCH_REQUIREMENT",
            "depends_on": "每条权重记录独立保存渠道、三个来源时间、weight_available_time 和证据",
            "current_decision": CURRENT,
            "window_unknown_objects_excluded_from_sample_stats": "CSI1000 D4 为潜在用途，不构成当前采购需求",
            "notes": "成分官方、权重供应商必须允许分开判定",
        },
    ]


def request_rows() -> list[dict[str, str]]:
    """每个询证对象共用的前置材料和专项材料。"""
    common = [
        ("R01", "字段字典", "逐项说明字段来源、精度和时区；分别定义 official_public_available_time、vendor_first_available_time、research_source_available_time 和 research_data_source_channel"),
        ("R02", "历史覆盖证明", "按目标研究窗口、年份和宇宙给出覆盖清单；窗口 UNKNOWN 的候选研究不得补造窗口"),
        ("R03", "版本机制说明", "说明是否覆盖旧值；更正改变生效时间或科目值时如何保留前后版本"),
        ("R04", "同期首次可得证据", "说明历史记录首次向客户提供的时间是否可核验；日期级同期证据可以接受，不要求小时或分钟"),
        ("R05", "供应商日期级原始证据字段", "若只能提供日期，须能保存 vendor_first_available_raw、vendor_date_semantics、vendor_timezone_basis、vendor_evidence_id、vendor_evidence_sha256"),
        ("R06", "更新频率和延迟", "说明更新频率、数据延迟，以及不能核验首次可得时间时如何明示"),
        ("R07", "官方原文可核对性", "说明记录能否回溯到官方原文、附件、原文哈希和公告版本"),
        ("R08", "商业许可", "研究用途、再分发、衍生数据和审计留存是否被允许"),
        ("R09", "历史数据授权", "历史窗口是否包含在授权范围内，过期后历史数据能否继续用于既有研究复核"),
        ("R10", "续期费用", "首次费用、续期费用、历史回补费用；本轮不询价，全部保持 UNKNOWN"),
        ("R11", "本地存储限制", "是否允许本地落盘、保留哈希和样本底稿，以及保存期限"),
    ]
    objects = [r["inquiry_object"] for r in inquiry_rows()]
    dataset_of = {r["inquiry_object"]: r["dataset_id"] for r in inquiry_rows()}
    extra = {
        "A01_INDEX_MEMBERSHIP": [
            ("R12", "事件关联", "每个成分区间须能关联调入调出事件；不得只提供月末快照"),
            ("R13", "已退市成分", "历史成分须包含后来调出或退市的证券"),
        ],
        "A04_INDEX_ADJUSTMENT_EVENT": [
            ("R12", "公告原文和附件", "逐次保留公告原文、附件、公布时间和生效时段"),
            ("R13", "盘中生效时刻", "INTRADAY 事件须能提供官方原始时间字符串、原始时区和公告版本；该精度要求不扩展为供应商首次可得时间必须有时刻"),
        ],
        "A05_FIRST_DISCLOSURE_VERSION": [
            ("R12", "首发版本科目", "至少覆盖归母净利润、扣非归母净利润、经营现金流净额、总资产、归母权益、营业收入、股本的首发值"),
            ("R13", "三项覆盖分开证明", "分别证明数值覆盖、披露时间覆盖和首发版本覆盖；不得把 2007-2009 NOT_RECOVERABLE 改写为可恢复"),
        ],
        "A06_RESTATEMENT_VERSION_CHAIN": [
            ("R12", "修订前后值", "每次修订保存 value_before、value_after 和 previous_version_id"),
            ("R13", "官方更正对照", "修订记录须能对应官方更正公告；供应商更新时间不能代替官方修订时间"),
        ],
        "A07_HISTORICAL_ST_EVENT": [
            ("R12", "实施与撤销分列", "实施、变更、撤销分别记录；撤销生效日不得用撤销公告日代替"),
            ("R13", "窗口起点仍有效状态", "须包含窗口起点时仍有效的 ST 状态，并包含已退市证券"),
        ],
        "B05_INDUSTRY_MEMBERSHIP": [
            ("R12", "分类体系版本", "保留当时 classification_system、classification_version 和行业代码，跨版本映射单独提供"),
            ("R13", "成分生效证据", "划入划出须有生效日和时段；不得用新版分类回填旧时期"),
        ],
        "B05_INDUSTRY_WEIGHT": [
            ("R12", "权重日期与权重口径", "每条权重须有 weight_date、weight_basis、classification_version，并与成分分开交付"),
            ("R13", "权重独立时间证据", "每条权重记录独立保存渠道、三个来源时间、weight_available_time、证据等级和证据哈希；不得继承成分记录"),
        ],
    }
    rows: list[dict[str, str]] = []
    for obj in objects:
        for req_id, title, detail in common + extra[obj]:
            rows.append(
                {
                    "request_id": f"{obj}_{req_id}",
                    "dataset_id": dataset_of[obj],
                    "inquiry_object": obj,
                    "request_item": title,
                    "required_content": detail,
                    "date_only_vendor_time_allowed": "YES",
                    "missing_consequence": "INSUFFICIENT_EVIDENCE",
                    "contact_this_round": "NO",
                    "status": "PLANNED_NOT_SENT",
                }
            )
    return rows


def main() -> None:
    """写出三张规划表。"""
    cand_fields = [
        "dataset_id",
        "inquiry_object",
        "candidate_id",
        "candidate_name",
        "candidate_class",
        "officiality",
        "documented_capability",
        "known_gap",
        "evaluation_status",
        "pit_use_this_round",
        "current_dataset_decision",
        "vendor_first_available_evidence_status",
        "sample_status",
        "fee_status",
        "license_status",
        "historical_authorization_status",
        "contact_this_round",
        "evidence_refs",
        "notes",
    ]
    inq_fields = [
        "inquiry_object",
        "dataset_id",
        "object_name",
        "independent_of",
        "current_research_need",
        "depends_on",
        "current_decision",
        "window_unknown_objects_excluded_from_sample_stats",
        "notes",
    ]
    req_fields = [
        "request_id",
        "dataset_id",
        "inquiry_object",
        "request_item",
        "required_content",
        "date_only_vendor_time_allowed",
        "missing_consequence",
        "contact_this_round",
        "status",
    ]
    write_csv(OUT / "vendor_candidate_matrix.csv", cand_fields, candidate_rows())
    write_csv(OUT / "inquiry_object_register.csv", inq_fields, inquiry_rows())
    write_csv(OUT / "evidence_request_checklist.csv", req_fields, request_rows())
    print("candidates", len(candidate_rows()))
    print("inquiry_objects", len(inquiry_rows()))
    print("requests", len(request_rows()))


if __name__ == "__main__":
    main()
