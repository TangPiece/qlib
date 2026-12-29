# -*- coding: utf-8 -*-
"""生成 Data_Acquisition_and_Research_Value_Decision_v1 的六张决策矩阵。

只把已冻结的只读评估写入本包目录，不读取外部接口，也不改动任何生产数据。
"""
import csv
from pathlib import Path

OUT = Path(__file__).resolve().parent

# 研究项目名称，与 FROZEN_SPEC 一致
R_CSI = "CSI300 历史成分选股研究"
R_IDXEV = "指数调整事件与成分变更研究"
R_FIN = "A 股历史财报选股研究"
R_REV = "财报首次披露及修订影响研究"
R_ST = "历史 ST 与可交易性研究"
R_SUS = "停复牌及证券生命周期研究"
R_ETFS = "ETF 规模与产品结构研究"
R_ETFF = "ETF 历史资金流相关研究的可行性边界"
R_INDR = "行业轮动及行业趋势研究"
R_INDM = "行业历史成分和权重研究"
R_FUT = "股指期货与期权市场结构研究"
R_MKT = "全市场方向、广度和波动观察"
R_399 = "399101 小市值研究"
R_ETFT = "ETF 趋势与轮动研究"
R_CS = "个股截面量价方向评分研究"

CAND = "候选研究用途（无既有研究包）"
SCOPE = "Market_Data_Collection_Platform_Scope_Review_v1"
QUAL = "Market_Data_Source_Qualification_v1"
GAP = "Market_Data_Source_Evidence_Gap_Closure_v1"

# 数据集标识
D = {
    "mem": "A01 指数历史成分",
    "399": "A02 399101 历史成分",
    "wgt": "A03 指数历史权重",
    "evt": "A04 指数调整公告、公布日和生效日",
    "fin": "A05 财报首次披露版本",
    "rev": "A06 财报更正、修订及版本链",
    "st": "A07 历史 ST 状态",
    "sus": "A08 停牌、复牌历史",
    "cap": "A09 历史股本及证券状态",
    "del": "A10 退市及证券生命周期事件",
    "nav": "B01 ETF 历史 NAV",
    "shr": "B02 ETF 历史份额",
    "adj": "B03 ETF 复权因子",
    "auc": "B04 ETF 集合竞价数据",
    "inm": "B05 行业历史成分及权重",
    "ind": "B06 行业指数日线",
    "fut": "B07 股指期货历史结构数据",
    "opt": "B08 期权历史结构数据",
    "idx": "C01 指数日线",
    "etf": "C02 ETF 原始 OHLCV",
    "stk": "C03 A 股原始 OHLCV",
    "tec": "C04 技术指标",
    "brd": "C05 部分市场广度指标",
    "drv": "C06 其他可由可靠原始数据重算的派生指标",
}

# 每个数据集统一的允许/禁止研究用途
USE = {
    "mem": ("在取得可靠 PIT 证据（公布日、生效日、可得时间）后，用于历史成分选股宇宙；当前仓库快照仅可描述快照日名单构成",
            "用当前成分回填历史并声称无幸存者偏差；把月度 asof 快照当作日频 PIT 成分"),
    "399": ("仅在 399101 月度 asof 快照口径下做名单构成描述和差异诊断",
            "用当前 399101 名单、全部 002 或中证1000 回填历史；回补 2026-12-14 至 2026-12-25 缺口；据此运行小市值回测"),
    "wgt": ("在权重所属日与可得时间均可信后，用于基准权重暴露和指数复制；当前快照仅可描述快照日权重集中度",
            "把 source_date 或 asof_date 当作可得时间；用当前权重回填历史基准暴露"),
    "evt": ("逐次核验官方公告原文后，用于成分变更事件研究和成分区间校准",
            "用编制规则惯例或快照差异反推公告日；把收市后生效的新成分在当日收盘前使用"),
    "fin": ("首发版本与可信披露时间齐备后，用于历史财报选股；当前最终值仅可做财务结构描述",
            "把最终或修订后的财务值当作首发值用于历史选股或预测；用报告期末代替公告日"),
    "rev": ("版本内容与各版本可得时间可信时，研究修订幅度和修订影响",
            "在修订公布前使用修订值；把本地混合修订标记当作官方更正事件"),
    "st": ("有可靠公告日和实施日的历史 ST 事件时，用于可交易性过滤和风险研究；当前截面仅描述当前 ST 分布",
           "用当前 ST 状态回填历史；把未经完整性核验的简称代理当作完整 ST 历史"),
    "sus": ("有可靠时间戳时用于可交易性和停复牌风险研究；购买日线停牌标记可作有限的当日停牌过滤",
            "用当前停牌状态回填历史；把日线停牌标记当作停牌公告时点"),
    "cap": ("购买日线股本可在披露限制下计算当日市值和换手；股本变动事件研究需独立公告时钟",
            "用当前股本回填历史市值；把日频股本变化日当作股本变动公告日；用流通股本替代总股本"),
    "del": ("有可靠事件链时研究退市整理和生命周期；当前退市日仅可做已退市样本清点",
            "仅凭当前主表退市日推断完整退市过程；剔除已退市股票后声称无幸存者偏差"),
    "nav": ("版本与可得时间可靠时研究历史净值和折溢价；当前无版本净值仅可做事后描述",
            "把无版本的最终净值当作历史当时可见；把净值所属日当作公布日"),
    "shr": ("当前份额用于当前规模比较；历史份额在披露限制下做事后规模变化描述",
            "由当前份额推断历史资金流；把份额变化直接解释为真实资金净流入流出"),
    "adj": ("在固定复权版本下计算 ETF 复权收益；后复权口径用于跨期收益比较",
            "混用不同复权版本；把前复权价格水平当作当时可见的原始价格"),
    "auc": ("取得真实集合竞价量价后研究开盘竞价容量；当前本地表仅等同日线开盘价",
            "把当前本地集合竞价表当作真实竞价成交量或竞价容量证据"),
    "inm": ("有可靠生效日和分类版本时用于行业中性化、行业约束和行业归因；现有 CSI300 申万一级区间仅在披露推断限制下作诊断",
            "用当前行业归属回填历史；用行业指数日线替代行业成分和权重"),
    "ind": ("观察具体行业指数的趋势、收益和波动",
            "冒充完整历史行业分类或行业成分和权重；用停更序列代表持续行业表现"),
    "fut": ("取得合约级历史数据并明确换月规则后，研究基差、期限结构和持仓",
            "把未说明换月规则的连续合约当作可交易价格；用 ETF 价格替代期货结构数据"),
    "opt": ("取得合约级历史数据后，研究隐含波动率曲面和持仓结构",
            "用海外 VIX 或指数已实现波动冒充境内期权历史结构"),
    "idx": ("观察指数方向、趋势、波动和收益，并作为基准收益",
            "替代指数历史成分 PIT；把指数点位当作可直接成交价格"),
    "etf": ("观察 ETF 价格、成交和流动性，并作为原始成交价",
            "跨分红或拆分日直接用未复权价格计算收益；用 ETF 价格推断历史份额或资金流"),
    "stk": ("观察个股价格、成交和流动性，并作为原始成交价和派生指标输入",
            "跨除权日直接用未复权价格计算收益；用日线面板替代成分、ST 或财报 PIT"),
    "tec": ("由可靠原始行情按冻结公式重算趋势、动量和波动指标",
            "使用包含未来数据的窗口；把来源和公式不明的外部指标直接并入信号"),
    "brd": ("由当日可观测股票池计算涨跌家数、均线上方占比等广度指标",
            "用当前存续股票池回算历史广度；把广度观察结论当作已验证的预测能力"),
    "drv": ("由可靠原始数据按冻结公式重算收益、波动、成交额和换手等派生指标",
            "静默填补缺失输入；把依赖未验证股本或财报的派生值当作独立 PIT 数据"),
}

# (数据集, 研究项目, 研究目的, 缺失影响, 替代数据, 依赖强度)
DEP = [
    ("mem", R_CSI, "确定每个信号日的 CSI300 可选股票池（既有：LOW_*_21D_CSI300_OOS_01 系列、REGIME_INDEX_MOM_VOLFILTER 系列、Rolling21D_FeatureSet_Comparison_v1）",
     "宇宙错配会引入幸存者偏差或调样时点偏差，影响全部 CSI300 选股结论", "部分：Qlib csi300.txt 区间可继续作为协议宇宙，但 2017 至 2026-06 的定期调整记录在月末，未逐次核验官方生效日", "HIGH"),
    ("mem", R_IDXEV, f"核对每次调整前后的成分名单（{CAND}）", "无法确认调整事件对应的完整成分变化", "部分：仓库月度 asof 快照只能近似描述", "HIGH"),
    ("mem", R_CS, "限定 Stock_CS_Direction_Score_TopK_v1 主组合的 CSI300 宇宙", "主组合宇宙失真", "部分：沿用 Qlib csi300.txt 区间", "HIGH"),
    ("399", R_399, "提供 TripleSleeve_WH_ETF_SC_HIST_v1 小市值腿必需的 399101 PIT 宇宙", "小市值腿数据资格 FAIL，回测未授权", "无：全部 002、中证1000 和当前名单均被禁止", "HIGH"),
    ("wgt", R_CSI, f"计算相对 CSI300 基准的权重暴露和主动偏离（{CAND}；既有主组合为 Top10 等权）", "无法做基准加权暴露归因；等权主组合不受阻", "部分：用流通市值近似权重，需披露近似误差", "LOW"),
    ("wgt", R_IDXEV, f"衡量调整事件涉及的权重规模（{CAND}）", "事件研究只能按只数统计", "部分：仓库权重快照仅可近似描述", "MEDIUM"),
    ("evt", R_IDXEV, f"以官方公布日和生效日为事件时点研究调入调出效应（{CAND}）", "事件时点无法确定，事件研究不能成立", "无：规则惯例和快照差异不能替代逐次公告", "HIGH"),
    ("evt", R_CSI, "校准 Qlib csi300.txt 历史成分切换日是否与官方生效日一致", "历史月末切换日的偏差无法量化", "无", "HIGH"),
    ("fin", R_FIN, "提供信号日当时可见的财务值（既有：EP_Qlib_Delta 及 REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D 系列、TripleSleeve_WH_ETF_SC_HIST_v1 白马腿、Earnings_Quality_Research_v1、Zhipu_VALUE_CSI800_v1）",
     "修订值和不可靠披露日会带来前视偏差；Earnings_Quality 四因子历史路径已 BLOCKED_PIT_DATA", "无合格替代：本地 fund_pit 继承未验证时钟", "HIGH"),
    ("fin", R_REV, "作为修订前后比较的首发基准（既有诊断：Earnings_Quality_Announcement_Time_Recovery_Feasibility_v1）", "无法计算修订幅度", "无", "HIGH"),
    ("rev", R_REV, "识别更正事件并还原各版本科目（既有诊断：Earnings_Quality_Announcement_Time_Recovery_Feasibility_v1）", "修订影响研究不能成立", "无：本地修订标记混合供应商更新日期", "HIGH"),
    ("rev", R_FIN, "保证信号日只使用当时最新的已披露版本（既有：EP_Qlib_Delta、TripleSleeve_WH_ETF_SC_HIST_v1 白马腿）", "可能提前使用更正后数值", "无合格替代", "HIGH"),
    ("st", R_ST, "按历史时点剔除 ST 股票（既有：TripleSleeve_WH_ETF_SC_HIST_v1、DeepSeek_CSI800_REV5_TURN_WEEKLY_v1、DeepSeek_CSI1000_LGBM_N20M20_v1）", "ST 过滤不完整或依赖简称代理", "部分：name_changes 简称代理，完整性未核验", "HIGH"),
    ("st", R_CS, "补充个股截面评分宇宙的 ST 过滤（既有：Stock_CS_Direction_Score_TopK_v1 中 ST 过滤为 OFF）", "全市场诊断臂可能包含 ST 股票", "部分：name_changes 简称代理", "MEDIUM"),
    ("st", R_399, "过滤 399101 小市值候选中的 ST 股票（既有：TripleSleeve_SC_PIT_DATA_QUALIFICATION_v1）", "小市值候选过滤不可靠", "部分：name_changes 简称代理，4 只代码缺失", "MEDIUM"),
    ("sus", R_SUS, f"研究停牌、复牌事件及其后的价格表现（{CAND}）", "无法区分停牌公告日与实际停牌日", "部分：购买日线停牌标记", "HIGH"),
    ("sus", R_CSI, "剔除停牌股票（既有：REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_OOS_01、TripleSleeve_WH_ETF_SC_HIST_v1 白马腿）", "可能把停牌股票计入可交易样本", "有：Qlib 可交易掩码和购买日线停牌标记", "MEDIUM"),
    ("sus", R_CS, "构造 suspend_days20 特征和停牌过滤（既有：Stock_CS_Direction_T6_v1）", "特征缺失", "有：购买日线停牌标记", "MEDIUM"),
    ("cap", R_CS, "提供流通市值和换手特征（既有：Stock_CS_Direction_T3_v1 至 T6_v1）", "市值和换手特征无法计算", "有：购买日线流通市值和换手字段，无事件时钟", "HIGH"),
    ("cap", R_399, "按总市值 5 至 50 亿筛选小市值候选（既有：TripleSleeve_WH_ETF_SC_HIST_v1）", "小市值排序无法计算", "有：购买日线总市值字段", "HIGH"),
    ("cap", R_FIN, "用股本把净利润换算为 EP（既有：EP_Qlib_Delta，公式 NI_TTM / (shares * raw_close)）", "估值比率失真", "部分：现用 fund_pit 中的股本指标，继承其时钟限制；购买日线股本可作对照", "MEDIUM"),
    ("del", R_SUS, f"还原退市整理期和终止上市事件链（{CAND}）", "生命周期事件研究不能成立", "部分：security_master 退市日和 name_changes", "HIGH"),
    ("del", R_399, "按退市整理期首日剔除 399101 成分（既有：TripleSleeve_SC_PIT_DATA_QUALIFICATION_v1、TripleSleeve_SC_399101_RULE_RECONSTRUCTION_RESEARCH_v1）", "退市剔除时点不准；研究窗后退市 42 只中简称代理仅覆盖 20 只", "部分：简称含“退”代理", "HIGH"),
    ("del", R_MKT, "确认历史广度分母包含当时存续、后来退市的股票（既有：Market_Direction_Turn_T1_v1）", "广度可能有幸存者偏差", "部分：购买日线面板中的历史行情", "MEDIUM"),
    ("nav", R_ETFS, f"计算 ETF 规模和折溢价（{CAND}）", "规模和折溢价无法计算", "部分：本地无版本净值可做事后描述", "HIGH"),
    ("nav", R_ETFF, f"把份额变化折算为金额（{CAND}）", "无法折算份额变化对应金额", "部分：本地无版本净值", "MEDIUM"),
    ("shr", R_ETFS, f"比较 ETF 份额和规模结构（{CAND}）", "无法描述规模结构", "部分：本地份额表覆盖不全", "HIGH"),
    ("shr", R_ETFF, f"评估份额变化能否作为申赎代理（{CAND}；退役归档 flow_monitor_v1 曾含少量份额观测）", "无法评估申赎代理的可行性", "无：成交额不能替代份额变化", "HIGH"),
    ("adj", R_ETFT, "计算 ETF 复权收益和趋势信号（既有：CSI300_ETF_SINGLE_ASSET_TREND_HIST_2017_2026_FROZEN_V2、DeepSeek_CTA_ETF_Trend_v1、TripleSleeve_WH_ETF_SC_HIST_v1 ETF 腿）", "分红拆分会造成虚假收益", "有：既有复权日线内嵌因子", "HIGH"),
    ("adj", R_ETFF, f"识别份额拆分或合并造成的份额跳变（{CAND}）", "拆分合并可能被误判为申赎", "部分：既有复权因子", "MEDIUM"),
    ("auc", R_ETFT, f"评估 T+1 开盘成交的竞价容量（{CAND}）", "开盘竞价容量无法验证", "无：本地表只有日线开盘价", "LOW"),
    ("inm", R_INDM, "提供历史行业归属和权重（既有：EP_Industry_PIT_Coverage_Audit_v1、EP_Value_Industry_Cycle_Attribution_v1、EP_LEAN_Industry_Constraint_Audit_v1）", "行业归因和行业约束可能建立在错误映射上", "部分：CSI300 申万一级区间表，退出日为推断且无权重", "HIGH"),
    ("inm", R_INDR, "构造行业动量和行业内相对强弱（既有：Sector_Momentum_QC_v1、Sector_Momentum_Conditional_v1）", "行业收益序列可能有分类回填偏差", "部分：CSI300 申万一级区间表", "HIGH"),
    ("inm", R_CSI, "行业中性化和行业暴露诊断（既有：EP_Value_Industry_Cycle_Attribution_v1；DeepSeek_CSI1000_LGBM_N20M20_v2 记为无 PIT 行业字段）", "CSI300 以外的行业暴露无法计算", "部分：仅 CSI300 有申万一级区间", "MEDIUM"),
    ("ind", R_INDR, "观察行业指数趋势和相对强弱（既有相关：Industry_ETF_Momentum_Rotation_v1 使用行业 ETF；Sector_Momentum_QC_v1 自行合成行业收益）", "缺少官方行业指数对照", "有：行业 ETF 行情、自行合成行业收益、退役归档申万一级收盘价", "MEDIUM"),
    ("ind", R_MKT, f"观察行业分化（{CAND}）", "缺少行业层面的市场观察", "部分：本地部分行业类指数日线", "LOW"),
    ("fut", R_FUT, f"研究股指期货基差、期限结构和持仓（{CAND}）", "该研究无法开展", "无", "HIGH"),
    ("fut", R_MKT, f"把期货基差作为市场情绪观察（{CAND}）", "缺少衍生品情绪维度", "无直接替代", "LOW"),
    ("opt", R_FUT, f"研究期权隐含波动率和持仓结构（{CAND}）", "该研究无法开展", "无", "HIGH"),
    ("opt", R_MKT, f"把隐含波动率作为市场风险观察（{CAND}）", "缺少隐含波动维度", "部分：指数已实现波动", "LOW"),
    ("idx", R_MKT, "计算指数收益、波动和均线偏离（既有：Market_Direction_Turn_T1_v1、Market_Direction_Turn_T2_v1）", "市场方向观察无法计算", "有：Qlib 指数行情和仓库指数日线", "HIGH"),
    ("idx", R_CSI, "作为基准收益和 Regime 输入（既有：REGIME_INDEX_MOM_VOLFILTER 系列、REGIME_INDEX_MOM_VOLFILTER_EPDELTA_MARKET_HEAT_INCREMENTAL_RESEARCH_v1）", "超额收益和 Regime 无法计算", "有：既有指数行情", "HIGH"),
    ("idx", R_INDR, "作为轮动研究的收益序列（既有同类：Zhipu_SR_IDX_v1 大小盘指数轮动）", "轮动收益无法计算", "有：既有指数行情", "HIGH"),
    ("etf", R_ETFT, "提供 ETF 原始成交价和成交额（既有：CSI300_ETF 趋势系列、DeepSeek_ETF 系列、Market_Direction_Turn_T2_v1）", "ETF 成交模拟和流动性筛选无法进行", "有：既有 ETF 未复权日线", "HIGH"),
    ("etf", R_ETFS, f"计算 ETF 折溢价中的市场价格（{CAND}）", "折溢价无法计算", "有：既有 ETF 未复权日线", "MEDIUM"),
    ("stk", R_CSI, "提供个股特征和成交价格（既有：全部 CSI300 选股包）", "选股研究无法进行", "有：购买日线面板和 Qlib 行情", "HIGH"),
    ("stk", R_MKT, "作为广度指标的个股输入（既有：Market_Direction_Turn_T1_v1）", "广度无法计算", "有：购买日线面板", "HIGH"),
    ("stk", R_CS, "提供个股量价特征输入（既有：Stock_CS_Direction_T3_v1 至 T7_v1）", "评分特征无法计算", "有：购买日线面板", "HIGH"),
    ("tec", R_ETFT, "构造均线、MACD、ATR 等趋势信号（既有：DeepSeek_ETF_MACD_ADX_ATR_v1、DeepSeek_ETF_MA_Cross_v1、CSI300_ETF_C2_MA5_MA60_HIST_2017_2026_FROZEN_V1）", "趋势信号无法计算", "有：由行情重算", "HIGH"),
    ("tec", R_MKT, "构造指数动量、波动和均线偏离（既有：Market_Direction_Turn_T1_v1）", "方向特征缺失", "有：由行情重算", "HIGH"),
    ("brd", R_MKT, "观察全市场参与度和涨跌停数量（既有：Market_Direction_Turn_T1_v1 的 breadth_ma20、adv_dec_20、limit_up_count）", "缺少广度维度", "有：由个股日线重算", "HIGH"),
    ("drv", R_CSI, "构造 21 日量价因子（既有：LOW_*_21D_CSI300_OOS_01 系列、Rolling21D_VolPrice_Spec_v1）", "因子无法计算", "有：由行情重算", "HIGH"),
    ("drv", R_CS, "构造收益、波动、换手和量比特征（既有：Stock_CS_Direction_T6_v1）", "评分特征缺失", "有：由行情和股本重算", "HIGH"),
]

# (数据集, 具体研究用途, 是否严格PIT, 必需时点字段, 时间精度, 当前PIT证据, 非PIT可开展, 非PIT禁止结论)
PIT = [
    ("mem", f"{R_CSI}：信号日可选股票池", "YES", "publish_time、effective_date、available_time、成分区间", "交易日级，并区分收盘前与收盘后",
     "仓库 index_members NOT_PIT_QUALIFIED；Qlib csi300.txt 仅 2026-12 一次调整与官方名单一致，历史定期切换记录在月末", "描述快照日成分构成", "无幸存者偏差；历史策略可按当时成分执行"),
    ("mem", f"{R_IDXEV}：调整前后名单核对", "YES", "publish_time、effective_date、调整前后名单", "交易日级", "P0-A NOT_PIT_QUALIFIED", "比较相邻快照的名单差异", "差异发生的准确日期"),
    ("399", f"{R_399}：小市值 PIT 宇宙", "YES", "publish_time、effective_date、available_time、日频成分", "交易日级", "日频 PIT FAIL；MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT", "月度快照构成描述和差异诊断", "小市值策略历史收益有效"),
    ("wgt", f"{R_CSI}：基准权重暴露归因", "YES", "weight_date、publish_time、available_time", "交易日级", "NOT_PIT_QUALIFIED；source_date 与 asof_date 不同 505497 行", "描述快照日权重集中度", "当时可据该权重构建组合"),
    ("wgt", f"{R_IDXEV}：调整涉及权重规模", "YES", "事件级权重、publish_time、effective_date", "交易日级", "2026-11-27 中证附件无权重", "用相邻快照近似描述权重变化", "精确的被动调仓规模"),
    ("evt", f"{R_IDXEV}：调入调出事件研究", "YES", "publish_time、effective_date、available_time、公告版本", "交易日级；事件研究需区分盘中与盘后", "本地无事件表；仅核验 2026-11-27 中证和国证公告，日期级", "无实质可开展的事件研究", "调整效应的因果或时序结论"),
    ("evt", f"{R_CSI}：校准成分切换日", "YES", "publish_time、effective_date", "交易日级", "历史逐次公告未核验", "列出引擎区间切换日分布", "引擎区间与官方生效日一致"),
    ("fin", f"{R_FIN}：信号日财务因子", "YES", "report_period_end、first_publish_time、available_time、version_id", "交易日级，需满足 KT=07:00 UTC",
     "P0-B NOT_PIT_QUALIFIED；仅 002682 单一样本核验；2007-2009 NOT_RECOVERABLE", "事后财务结构描述", "历史财报因子无前视偏差"),
    ("fin", f"{R_REV}：首发基准", "YES", "first_publish_time、version_id、首发科目", "交易日级", "本地 statements 对 002682 仅保留 revision=1", "无", "首发披露时的市场反应"),
    ("rev", f"{R_REV}：修订幅度与影响", "YES", "revision_publish_time、available_time、version_id、前后版本科目", "交易日级", "NOT_PIT_QUALIFIED；修订标记混合 EM 更新日期与 CSMAR 更正日", "统计本地修订标记的分布", "官方更正频率和修订影响"),
    ("rev", f"{R_FIN}：按版本取当时财务值", "YES", "version_id、各版本 available_time", "交易日级", "无历史版本科目库", "无", "因子未提前使用修订值"),
    ("st", f"{R_ST}：历史 ST 过滤", "YES", "announce_date、effective_date、end_date、available_time", "交易日级", "NOT_PIT_QUALIFIED；仅当前截面；name_changes PIT_QUALIFIED_WITH_LIMITATIONS", "描述当前 ST 分布", "历史回测已完整剔除 ST"),
    ("st", f"{R_CS}：评分宇宙 ST 过滤", "YES", "announce_date、effective_date、end_date", "交易日级", "NOT_PIT_QUALIFIED", "在披露未过滤 ST 的前提下观察评分", "评分结果不受 ST 影响"),
    ("sus", f"{R_SUS}：停复牌事件研究", "YES", "announce_time、suspend_date、resume_date、available_time", "交易日级", "日线标记 PIT_QUALIFIED_WITH_LIMITATIONS；无事件时钟", "统计日线停牌天数分布", "停牌公告的提前反应"),
    ("sus", f"{R_CSI}：当日停牌过滤", "CONDITIONAL", "trade_date、suspend_flag", "交易日级", "PIT_QUALIFIED_WITH_LIMITATIONS", "按日线停牌标记过滤并披露限制", "该过滤等同公告级可交易性"),
    ("cap", f"{R_CS}：市值和换手特征", "CONDITIONAL", "trade_date、share_capital；严格口径需 announce_date", "交易日级", "PIT_QUALIFIED_WITH_LIMITATIONS；独立股本目录为空", "使用购买日线股本计算并披露限制", "股本变化在公告前已被市场知晓"),
    ("cap", f"{R_399}：总市值筛选", "CONDITIONAL", "trade_date、total_share", "交易日级", "PIT_QUALIFIED_WITH_LIMITATIONS", "在披露限制下计算总市值", "小市值筛选整体满足 PIT"),
    ("del", f"{R_SUS}：退市事件链", "YES", "announce_date、delisting_period_start、delist_date、available_time", "交易日级", "UNKNOWN；主表含退市日，事件链未核验", "清点已退市股票", "退市过程中的可交易时点"),
    ("del", f"{R_399}：退市整理期剔除", "YES", "announce_date、delisting_period_start", "交易日级", "UNKNOWN；简称代理覆盖 20/42", "无合格替代", "399101 成分已按规则准确剔除"),
    ("nav", f"{R_ETFS}：历史折溢价信号", "YES", "nav_date、publish_time、available_time、version_id", "交易日级", "NOT_PIT_QUALIFIED；无公布时间", "事后描述净值和折溢价分布", "折溢价信号当时可执行"),
    ("nav", f"{R_ETFF}：份额变化金额折算", "YES", "nav_date、publish_time、available_time", "交易日级", "NOT_PIT_QUALIFIED", "事后折算份额变化金额", "该金额是当时可见的资金流"),
    ("shr", f"{R_ETFS}：当前规模比较", "NO", "share_date、retrieved_at", "交易日级", "NOT_PIT_QUALIFIED", "比较同一日期的当前规模", "历史资金流向"),
    ("shr", f"{R_ETFF}：申赎代理可行性", "YES", "share_date、publish_time、available_time、version_id", "交易日级", "NOT_PIT_QUALIFIED；share 空值 1778060/3306516", "事后描述份额变化", "份额变化等于真实资金流；份额信号可交易"),
    ("adj", f"{R_ETFT}：ETF 复权收益", "CONDITIONAL", "trade_date、adj_factor、adjustment_version", "交易日级", "版本敏感；独立表至 2026-10-23，其后仅内嵌因子", "固定版本下计算复权收益", "前复权价格水平是当时可见价格"),
    ("adj", f"{R_ETFF}：识别份额拆分合并", "CONDITIONAL", "trade_date、adj_factor、公司行为类型", "交易日级", "无公司行为类型字段", "标记复权因子跳变日", "跳变日的具体公司行为性质"),
    ("auc", f"{R_ETFT}：开盘竞价容量", "CONDITIONAL", "trade_date、auction_time、auction_volume、auction_amount", "集合竞价时点", "本地表 source 全部为 daily_open，量额字段全空", "无", "开盘竞价容量充足"),
    ("inm", f"{R_INDM}：行业归因与行业约束", "YES", "classification_version、entry_date、exit_date、publish_time、available_time、weight", "交易日级",
     "仓库 NOT_PIT_QUALIFIED；CSI300 申万一级区间退出日为推断，无公布时间和权重", "在披露推断限制下做 CSI300 行业诊断", "行业归因完全无分类回填偏差"),
    ("inm", f"{R_INDR}：合成行业收益", "YES", "classification_version、entry_date、exit_date、available_time", "交易日级", "同上；CSI300 以外无区间表", "仅限 CSI300 范围内的诊断", "全市场行业轮动结论"),
    ("ind", f"{R_INDR}：行业指数趋势观察", "NO", "trade_date、source、retrieved_at", "交易日级", "行情条不适用成分 PIT；仓库分类不完整且多条停更", "观察具体行业指数趋势、收益和波动", "完整行业分类历史已被覆盖"),
    ("ind", f"{R_MKT}：行业分化观察", "NO", "trade_date、source、retrieved_at", "交易日级", "同上", "观察已覆盖行业指数的分化", "全行业分化程度"),
    ("fut", f"{R_FUT}：基差与期限结构", "CONDITIONAL", "trade_date、contract_code、expiry_date、roll_rule、publish_time", "交易日级", "本地无数据；UNKNOWN", "取得数据后可做事后结构描述", "连续合约收益可直接交易"),
    ("opt", f"{R_FUT}：隐含波动率与持仓", "CONDITIONAL", "trade_date、contract_code、strike、expiry_date、publish_time", "交易日级", "本地无数据；UNKNOWN", "取得数据后可做事后结构描述", "期权信号当时可执行"),
    ("idx", f"{R_MKT}：指数方向和波动", "NO", "trade_date、source、retrieved_at", "交易日级", "行情条不适用成分 PIT", "观察指数方向、趋势、波动和收益", "指数历史成分 PIT 成立"),
    ("idx", f"{R_CSI}：基准收益和 Regime", "NO", "trade_date、source、retrieved_at", "交易日级", "行情条不适用成分 PIT", "计算基准收益和 Regime 输入", "指数点位可直接成交"),
    ("etf", f"{R_ETFT}：ETF 原始成交价", "NO", "trade_date、source、retrieved_at", "交易日级", "行情条不适用成分 PIT", "观察价格、成交和流动性", "未复权跨除权收益有效"),
    ("stk", f"{R_CSI}：个股特征和成交价", "NO", "trade_date、source、retrieved_at", "交易日级", "行情条不适用成分 PIT", "计算量价特征和原始成交价", "宇宙或财务数据因此满足 PIT"),
    ("stk", f"{R_MKT}：广度输入", "NO", "trade_date、source、retrieved_at", "交易日级", "行情条不适用成分 PIT", "计算广度指标", "广度已证明具有预测能力"),
    ("tec", f"{R_ETFT}：趋势信号", "NO", "trade_date、formula_version、input_version", "交易日级", "派生指标，取决于输入", "按冻结公式重算", "含未来窗口的指标有效"),
    ("brd", f"{R_MKT}：市场广度", "CONDITIONAL", "trade_date、当日股票池定义、formula_version", "交易日级", "取决于当日股票池是否包含后来退市股票", "用当日有行情的股票计算并披露分母", "广度无幸存者偏差"),
    ("drv", f"{R_CSI}：量价因子", "NO", "trade_date、formula_version、input_version", "交易日级", "派生指标，取决于输入", "按冻结公式重算", "因子所属宇宙因此满足 PIT"),
    ("drv", f"{R_CS}：换手和市值派生特征", "CONDITIONAL", "trade_date、formula_version、股本输入版本", "交易日级", "继承股本数据的限制", "在披露限制下重算", "派生值独立满足 PIT"),
]

U = "UNKNOWN"
# (数据集, 已知来源, 来源类型, 免费/付费/未知, 历史覆盖, 更新频率, 版本能力, 自动获取, 合同限制, 费用, 证据来源, 未知事项)
COST = [
    ("mem", "本地购买 index_members；Qlib instruments 区间；中证官网最新样本", "已购数据；引擎区间；官方公开页", "已购数据续期 UNKNOWN；官网最新样本免费；完整历史库 UNKNOWN",
     "仓库 698 只指数、431 个 asof，1991-04-30 至 2026-12-11；Qlib csi300 自 2005-04-08", "仓库多为月末快照；续期 UNKNOWN", "无公布时间和版本链", "UNAVAILABLE_AUTO", U, U, f"{SCOPE}；{QUAL}；{GAP}；本包只读检查", "付费历史库是否含首次可得时间；费用；授权"),
    ("399", "本地购买 index_members；国证官网", "已购数据；官方公开页", U, "254 个 asof，至 2026-12-11", "月度快照", "既有探测无法取得历史调样文件", "RUNTIME_NOT_AUTHORIZED", U, U, f"{QUAL}；TripleSleeve_SC_PIT_DATA_QUALIFICATION_v1", "是否存在可购买的 399101 历史日频成分"),
    ("wgt", "本地购买 index_weights；中证官网上月末权重", "已购数据；官方公开页", "官网部分权重免费；完整历史库 UNKNOWN", "仓库 728 只指数、263 个 asof，至 2026-12-11；CSI300 自 2005-04-29", "快照；续期 UNKNOWN", "无版本链", "UNAVAILABLE_AUTO", U, U, f"{SCOPE}；{QUAL}；{GAP}", "历史权重版本还原；费用；授权"),
    ("evt", "中证指数公告；国证指数公告", "官方公告", "公开页面可读；批量或商业使用 UNKNOWN", "仅核验 2026-11-27 两份公告；中证调样列表显示 2231 条，全历史完整性 UNKNOWN", "按调整事件", "UNKNOWN", "UNKNOWN_AUTOMATION_PERMISSION", U, U, f"{GAP}", "全历史正文和附件完整性；日内时刻；授权；费用"),
    ("fin", "巨潮资讯、上交所、深交所披露；本地购买报表；CSMAR", "官方披露；已购数据", "公开披露可读；商业授权 UNKNOWN", "本地公告日至 2026-10-30；披露账本自 2014；首发版本库不存在", "按报告期", "本地不保留首发版本", "UNVERIFIED_TOS_AND_AUTOMATION", "UNKNOWN；本地 CSMAR 文件附版权声明", U, f"{QUAL}；{GAP}；Earnings_Quality_Announcement_Time_Recovery_Feasibility_v1", "供应商能否提供首发版本和可信披露时间；费用；授权"),
    ("rev", "官方更正公告；本地 fund_announce 修订标记；CSMAR 差错更正披露日期", "官方披露；已购数据", U, "本地修订标记至 2026-11-14；无版本科目库", "按更正事件", "本地不可还原旧版本", U, "UNKNOWN；本地 CSMAR 文件附版权声明", U, f"{QUAL}；{GAP}", "供应商版本链完整性；费用；授权"),
    ("st", "交易所风险警示公告；本地 security_master；name_changes", "官方披露；已购数据", U, "无独立历史 ST 表；name_changes 13749 行至 2026-10-29", U, "UNKNOWN", "UNVERIFIED", U, U, f"{SCOPE}；{QUAL}", "历史 ST 事件库覆盖；费用；授权"),
    ("sus", "本地购买 A 股日线停牌标记；交易所公告", "已购数据；官方披露", "已购数据续期 UNKNOWN", "2000-01-04 至 2026-11-12", "日频", "无事件时钟", "UNAVAILABLE_FOR_INCREMENT_NON_OHLCV", U, U, f"{SCOPE}；{QUAL}", "停复牌事件库；费用；授权"),
    ("cap", "本地购买 A 股日线股本字段", "已购数据", "已购数据续期 UNKNOWN", "2000-01-04 至 2026-11-12", "日频", "无事件时钟", "UNAVAILABLE_FOR_INCREMENT_NON_OHLCV", U, U, f"{SCOPE}；{QUAL}", "股本变动事件库；费用；授权"),
    ("del", "本地 security_master；name_changes；交易所公告", "已购数据；官方披露", U, "主表已退市 342 只、未知 17 只", U, "事件链未核验", "UNAVAILABLE_AUTO", U, U, f"{SCOPE}；{QUAL}", "退市事件链覆盖；费用；授权"),
    ("nav", "本地购买 ETF 净值表；基金管理人披露；退役归档 etf_nav", "已购数据；官方规则；退役归档", "已购数据续期 UNKNOWN", "本地 2788 只，2001-08-29 至 2026-11-09；归档 30 只至 2026-12-11", "日频", "无版本和公布时间", "UNAVAILABLE_AUTO", U, U, f"{QUAL}；{GAP}；本包只读检查", "实际首次公布时刻；修订档案；费用"),
    ("shr", "本地购买 ETF 份额表；上交所和深交所 ETF 规模页；退役归档 etf_shares", "已购数据；官方公开页；退役归档", "交易所页面可读；批量使用 UNKNOWN", "本地份额自 2012-01-04 至 2026-10-15，空值 1778060/3306516；归档 26 只", "日频", "无版本和公布时间", "UNAVAILABLE_AUTO", U, U, f"{GAP}；本包只读检查", "首次公布时间；历史完整性；费用"),
    ("adj", "本地购买 ETF 复权因子", "已购数据", "已购数据续期 UNKNOWN", "独立表至 2026-10-23；内嵌因子至 2026-12-11", "日频", "单一购买版本", "UNAVAILABLE_AUTO", U, U, f"{SCOPE}；Registry source_registry", "续期费用；版本差异"),
    ("auc", "本地购买 ETF 集合竞价表", "已购数据", "已购数据续期 UNKNOWN", "2010-01-04 至 2026-11-30，共 3335108 行", "日频", "source 全部为 daily_open，量额字段全空", "UNAVAILABLE_AUTO", U, U, f"{SCOPE}；本包只读检查", "真实集合竞价量价的来源、覆盖和费用"),
    ("inm", "本地行业类指数快照；CSI300 申万一级区间；fund_industry_map；申万和中信官方渠道", "已购数据；控制台参考表；官方渠道", U, "CSI300 申万一级区间覆盖 948/949 只；仓库 28 只行业类指数快照；fund_industry_map 每只股票仅 1 行", U, "申万 2021 版切换；退出日为推断；无权重版本", U, U, U, f"{QUAL}；csi300_sw_l1_industry_meta.json；本包只读检查", "全市场历史行业成分和权重的可得性、费用和授权"),
    ("ind", "本地购买指数日线；退役归档申万一级；申万和中信官方渠道", "已购数据；退役归档；官方渠道", U, "仓库 28 只名称含行业的指数；归档申万一级 31 只 1999-12-30 至 2026-11-25，仅收盘价和成交额", "日频", "行情条；分类版本切换影响 UNKNOWN", U, U, U, f"{SCOPE}；{QUAL}；本包只读检查", "完整行业指数历史下载；授权；费用"),
    ("fut", "本地无数据；本轮未搜索外部来源", U, U, U, U, U, U, U, U, SCOPE, "来源、覆盖、费用、授权全部未知"),
    ("opt", "本地无数据；本轮未搜索外部来源", U, U, U, U, U, U, U, U, SCOPE, "来源、覆盖、费用、授权全部未知"),
    ("idx", "本地购买指数日线；Qlib 指数行情；中证官网近五年点位", "已购数据；引擎行情；官方公开页", "已购；官网近五年点位免费", "仓库 732 只，2005-01-04 至 2026-12-25", "日频", "行情条", "ROUND1_ALLOWED_RUNTIME_NOT_AUTHORIZED", U, U, f"{SCOPE}；{QUAL}", "续期费用和授权"),
    ("etf", "本地购买 ETF 未复权日线", "已购数据", "已购", "2010-01-04 至 2026-12-11", "日频", "行情条", "ROUND1_ALLOWED_RUNTIME_NOT_AUTHORIZED", U, U, f"{SCOPE}；DATA_CATALOG", "续期费用和授权"),
    ("stk", "本地购买 A 股日线；Qlib 行情", "已购数据；引擎行情", "已购", "购买面板 2000-01-04 至 2026-11-12", "日频", "行情条", "ROUND1_ALLOWED_RUNTIME_NOT_AUTHORIZED", U, U, f"{SCOPE}；DATA_CATALOG", "续期费用和授权"),
    ("tec", "由本地行情重算", "本地派生", "免费（本地重算）", "随输入行情", "随输入行情", "由公式版本和输入版本决定", "本地计算", "随输入数据的使用限制；输入限制 UNKNOWN", "NOT_APPLICABLE_LOCAL_COMPUTE", "既有研究脚本", "输入数据的续期条件"),
    ("brd", "由本地个股日线重算", "本地派生", "免费（本地重算）", "随输入行情", "随输入行情", "由公式版本和股票池定义决定", "本地计算", "随输入数据的使用限制；输入限制 UNKNOWN", "NOT_APPLICABLE_LOCAL_COMPUTE", "Market_Direction_Turn_T1_v1", "股票池分母完整性"),
    ("drv", "本地 astock_derived_daily；由行情重算", "本地派生", "免费（本地重算）", "2000-01-04 至 2026-11-12", "日频", "由公式版本和输入版本决定", "本地计算", "随输入数据的使用限制；输入限制 UNKNOWN", "NOT_APPLICABLE_LOCAL_COMPUTE", "DATA_CATALOG；Registry source_registry", "输入数据的续期条件"),
]

PRE_PIT = "供应商书面说明并提供样本：可信公布时间、可得时间、历史版本链、覆盖 2017 年起的完整性、更新机制、费用和许可范围"
# (数据集, 关联项目, 研究价值, PIT必要性, 当前缺口, 采购能否解决, 优先级, 前置条件, 决策建议)
PRI = [
    ("mem", f"{R_CSI}；{R_IDXEV}；{R_CS}", "HIGH：CSI300 选股主线的宇宙基础", "YES", "仓库为月度 asof 快照；引擎区间历史定期切换在月末", "UNCONFIRMED：仅当提供公布日和生效日时才能解决；再买快照不能解决", "P1", PRE_PIT, "列为优先评估对象；与指数调整事件合并评估；不授权采购"),
    ("399", R_399, "MEDIUM：仅支撑小市值单腿", "YES", "日频 PIT FAIL", "UNCONFIRMED：既有探测失败，未发现可购买的历史日频成分", "DEFER", "出现可验证的 399101 历史日频成分来源，并另行授权评估", "延期；保持 FAIL 和缺口不回补"),
    ("wgt", f"{R_CSI}；{R_IDXEV}", "LOW：既有主组合为等权，未发现脚本使用权重表", "YES", "无可得时间和事件级权重", "UNCONFIRMED", "P2", PRE_PIT, "暂不单独采购；可随成分和调整事件一并询问"),
    ("evt", f"{R_IDXEV}；{R_CSI}", "HIGH：决定成分切换时点和事件研究成立与否", "YES", "本地无事件表；仅核验一次调整", "UNCONFIRMED：官方公告存在，但全历史完整性、时刻精度和授权未确认", "P1", PRE_PIT + "；逐次保留公告原文和附件", "列为最优先评估对象；不授权采购"),
    ("fin", f"{R_FIN}；{R_REV}", "HIGH：EP 等基本面主线依赖", "YES", "无首发版本库；披露时钟未独立验证", "UNCONFIRMED：最终值报表不能解决；需首发版本和可信披露时间", "P1", PRE_PIT + "；用官方原文抽样核对首发值", "列为优先评估对象；不授权采购"),
    ("rev", f"{R_REV}；{R_FIN}", "HIGH：决定财务值是否被提前使用", "YES", "无版本链；修订标记语义混杂", "UNCONFIRMED：需完整版本链", "P1", PRE_PIT + "；版本链可还原每次修订前后科目", "与首发版本合并评估；不授权采购"),
    ("st", f"{R_ST}；{R_CS}；{R_399}", "MEDIUM_HIGH：多项选股研究需要 ST 过滤", "YES", "无独立历史 ST 表", "UNCONFIRMED：需带公告日和实施日的事件表", "P1", PRE_PIT, "评估历史 ST 事件表；在此之前简称代理须披露限制"),
    ("sus", f"{R_SUS}；{R_CSI}；{R_CS}", "MEDIUM：过滤用途已有日线标记", "CONDITIONAL", "无停复牌公告时钟", "PARTIAL：事件库可补充公告时点，过滤用途已有替代", "P2", "事件库含公告日、停牌日和复牌日；费用和许可明确", "继续使用日线停牌标记并披露限制"),
    ("cap", f"{R_CS}；{R_399}；{R_FIN}", "MEDIUM：市值和换手特征依赖", "CONDITIONAL", "无股本变动事件时钟", "PARTIAL：事件库可补充公告时点", "P2", "事件库含公告日和生效日；费用和许可明确", "继续使用购买日线股本并披露限制"),
    ("del", f"{R_SUS}；{R_399}；{R_MKT}", "MEDIUM：影响幸存者偏差和 399101 剔除", "YES", "退市事件链未核验", "UNCONFIRMED", "P2", PRE_PIT, "可与历史 ST 事件表合并评估"),
    ("nav", f"{R_ETFS}；{R_ETFF}", "LOW：无既有研究包使用", "YES", "无公布时间和版本；本地止于 2026-11-09", "UNCONFIRMED", "DEFER", "先有明确的 ETF 净值研究方案，再确认公布时间和版本能力", "延期"),
    ("shr", f"{R_ETFS}；{R_ETFF}", "LOW：无既有研究包使用", "YES", "份额覆盖不全且无公布时间", "UNCONFIRMED：即使补齐份额也不能直接得到真实资金流", "DEFER", "先有明确研究方案；确认份额公布时间、覆盖和拆分合并处理", "延期"),
    ("adj", f"{R_ETFT}；{R_ETFF}", "MEDIUM_HIGH：ETF 趋势研究依赖复权收益", "CONDITIONAL", "独立表止于 2026-10-23；版本单一", "PARTIAL：续期可补覆盖，不能证明历史版本", "P2", "复权口径和版本可追溯；与既有数据重叠期一致", "继续使用既有因子；续期另行评估"),
    ("auc", R_ETFT, "LOW：无既有研究包使用", "CONDITIONAL", "本地表等同日线开盘价，无竞价量额", "UNCONFIRMED：真实竞价数据来源未知", "DEFER", "确认真实竞价量额字段和来源；有明确的执行容量研究需求", "延期；不得把本地表当作竞价量额"),
    ("inm", f"{R_INDM}；{R_INDR}；{R_CSI}", "MEDIUM_HIGH：EP 行业归因和行业约束依赖", "YES", "仅 CSI300 有推断式申万一级区间；无历史权重", "UNCONFIRMED：需带生效日和分类版本的历史成分与权重", "P1", PRE_PIT + "；说明分类标准切换的处理", "优先评估；与行业指数日线分开决策"),
    ("ind", f"{R_INDR}；{R_MKT}", "MEDIUM：行业趋势观察", "NO", "仓库行业指数不完整且多条停更", "LIKELY_FOR_BARS_UNVERIFIED：行情覆盖可能补齐，但不能解决行业成分 PIT", "P2", "确认分类体系、历史覆盖、停更原因和许可", "与行业历史成分分开决策；现有替代可先用于观察"),
    ("fut", f"{R_FUT}；{R_MKT}", "LOW：无既有研究包", "CONDITIONAL", "本地无数据", "UNKNOWN", "DEFER", "先有明确研究方案；确认来源、覆盖、换月规则、费用和许可", "延期"),
    ("opt", f"{R_FUT}；{R_MKT}", "LOW：无既有研究包", "CONDITIONAL", "本地无数据", "UNKNOWN", "DEFER", "先有明确研究方案；确认来源、覆盖、费用和许可", "延期"),
    ("idx", f"{R_MKT}；{R_CSI}；{R_INDR}", "HIGH：基准和市场观察基础", "NO", "历史已覆盖；续期未实现", "NOT_NEEDED_FOR_HISTORY：已有数据", "ABANDON", "若未来续期需采购，另行评估", "放弃重复采购历史数据；继续使用既有数据"),
    ("etf", f"{R_ETFT}；{R_ETFS}", "HIGH：ETF 研究基础", "NO", "历史已覆盖；续期未实现", "NOT_NEEDED_FOR_HISTORY：已有数据", "ABANDON", "若未来续期需采购，另行评估", "放弃重复采购历史数据；继续使用既有数据"),
    ("stk", f"{R_CSI}；{R_MKT}；{R_CS}", "HIGH：个股研究基础", "NO", "历史已覆盖；购买面板止于 2026-11-12", "NOT_NEEDED_FOR_HISTORY：已有数据", "ABANDON", "若未来续期需采购，另行评估", "放弃重复采购历史数据；继续使用既有数据"),
    ("tec", f"{R_ETFT}；{R_MKT}", "MEDIUM：信号构造", "NO", "无缺口", "NOT_NEEDED：可本地重算", "ABANDON", "不适用", "放弃采购；本地按冻结公式重算"),
    ("brd", R_MKT, "MEDIUM：市场观察", "CONDITIONAL", "无缺口", "NOT_NEEDED：可本地重算", "ABANDON", "不适用", "放弃采购；本地重算并披露股票池分母"),
    ("drv", f"{R_CSI}；{R_CS}", "MEDIUM：因子构造", "NO", "无缺口", "NOT_NEEDED：可本地重算", "ABANDON", "不适用", "放弃采购；本地按冻结公式重算"),
]

# (数据集, 可开展的非PIT研究, 可支持结论, 不可支持结论, 必须披露限制, 建议口径)
NONPIT = [
    ("mem", "快照日成分构成和相邻快照差异描述", "某快照日名单包含哪些股票", "无幸存者偏差的历史选股结论", "月度 asof 快照，无公布时间", "仓库 index_members 快照"),
    ("399", "399101 月度快照构成描述和差异诊断", "快照日名单构成", "小市值策略历史有效性", "MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT；10 个交易日缺口", "仓库 399101 快照"),
    ("wgt", "快照日权重集中度描述", "快照日权重分布", "当时可执行的基准暴露", "source_date 与 asof_date 可能不同", "仓库 index_weights 快照"),
    ("fin", "事后财务结构描述", "最终报表口径下的财务分布", "历史财报因子的预测能力", "最终值可能含修订；披露时钟未独立验证", "购买报表最终值，标注为事后口径"),
    ("st", "当前 ST 分布描述", "当前截面 ST 数量和分布", "历史 ST 过滤完整性", "仅当前截面", "security_master 当前截面"),
    ("sus", "停牌天数分布和当日停牌过滤", "购买面板记录的停牌状态", "停牌公告时点相关结论", "无事件时钟，未与官方公告核对", "购买日线停牌标记"),
    ("cap", "市值和换手计算", "购买面板口径下的市值和换手", "股本变动事件的市场反应", "无股本变动事件时钟", "购买日线股本字段"),
    ("del", "已退市样本清点", "主表记录的退市股票数量", "退市过程中的可交易时点", "事件链未核验", "security_master 退市日"),
    ("nav", "事后净值和折溢价描述", "本地净值口径下的历史分布", "折溢价信号当时可执行", "无公布时间和版本；止于 2026-11-09", "本地独立净值表"),
    ("shr", "当前规模比较和事后份额变化描述", "同一日期的规模比较", "真实资金流；份额信号可交易", "份额空值多；止于 2026-10-15；无公布时间", "本地独立份额表"),
    ("adj", "ETF 复权收益计算", "固定复权版本下的收益", "前复权价格水平当时可见", "单一购买版本", "后复权口径计算收益，原始价用于成交"),
    ("inm", "CSI300 范围内的行业诊断", "推断式申万一级口径下的行业分布", "全市场行业归因；无分类回填偏差", "退出日为推断；旧版分类近似映射；无权重", "CSI300 申万一级区间表"),
    ("ind", "具体行业指数的趋势、收益和波动观察", "已覆盖行业指数的表现", "完整行业分类历史；全行业结论", "仓库覆盖不完整且有停更；归档申万数据为停用的代理数据", "逐只列明所用行业指数及覆盖期"),
    ("idx", "指数方向、趋势、波动和收益观察", "指数历史表现", "成分 PIT；可直接成交", "指数点位不可直接交易", "仓库指数日线或 Qlib 指数行情，记录来源"),
    ("etf", "ETF 价格、成交和流动性观察", "ETF 原始成交情况", "跨除权收益；资金流", "未复权", "ETF 未复权日线"),
    ("stk", "个股价格、成交和流动性观察", "个股原始成交情况", "宇宙或财务 PIT", "未复权；购买面板止于 2026-11-12", "购买 A 股日线面板"),
    ("tec", "趋势、动量和波动指标", "冻结公式下的指标值", "含未来数据的指标结论", "取决于输入行情", "本地重算并记录公式版本"),
    ("brd", "市场广度观察", "给定股票池下的广度水平", "广度的预测能力", "取决于股票池分母", "当日有行情股票为分母"),
    ("drv", "收益、波动、成交额等派生指标", "冻结公式下的派生值", "输入数据的 PIT 资格", "继承输入数据限制", "本地重算并记录输入版本"),
]

# (数据集, 延期或放弃原因, 研究价值不足或数据风险, 替代方案, 重启触发条件)
DEF = [
    ("399", "既有探测无法取得历史日频成分，未发现可采购来源", "数据风险：回填会造成幸存者偏差", "无；小市值腿保持未授权", "出现可验证的 399101 历史日频成分来源"),
    ("nav", "无既有研究包依赖，公布时间和版本能力未确认", "研究需求不足；数据风险为无版本", "本地净值表做事后描述", "立项明确的 ETF 净值或折溢价研究"),
    ("shr", "无既有研究包依赖，且份额变化不等于资金流", "研究需求不足；覆盖不全", "本地份额表做事后描述", "立项明确的 ETF 份额研究并定义代理口径"),
    ("auc", "本地表无真实竞价量额，真实来源未知", "数据风险：字段名与实际内容不符", "无", "出现执行容量研究需求且找到真实竞价数据来源"),
    ("fut", "无既有研究包，来源和成本未知", "研究需求不足", "无", "立项股指期货结构研究"),
    ("opt", "无既有研究包，来源和成本未知", "研究需求不足", "指数已实现波动仅作观察", "立项期权结构研究"),
    ("idx", "历史数据已有，重复采购无增量", "新增采购价值有限", "既有指数日线", "既有数据无法续期且确认需要采购续期"),
    ("etf", "历史数据已有，重复采购无增量", "新增采购价值有限", "既有 ETF 未复权日线", "既有数据无法续期且确认需要采购续期"),
    ("stk", "历史数据已有，重复采购无增量", "新增采购价值有限", "既有 A 股日线", "既有数据无法续期且确认需要采购续期"),
    ("tec", "可由原始行情重算", "新增采购价值有限", "本地重算", "出现无法由本地原始数据计算的指标需求"),
    ("brd", "可由个股日线重算", "新增采购价值有限", "本地重算", "出现本地无法覆盖的广度口径需求"),
    ("drv", "可由原始数据重算", "新增采购价值有限", "本地重算", "出现无法由本地原始数据计算的派生需求"),
]


def write(name, header, rows):
    """写出一张矩阵；任何空单元格都视为交付不完整并中止。"""
    for r in rows:
        assert len(r) == len(header), (name, r)
        assert all(str(c).strip() for c in r), (name, r)
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def main():
    """校验数据集覆盖完整性后生成全部矩阵。"""
    keys = set(D)
    for table in (DEP, PIT, COST, PRI):
        assert {r[0] for r in table} == keys
    assert len(COST) == len(PRI) == len(D)
    pri = {r[0]: r[6] for r in PRI}
    assert {r[0] for r in DEF} == {k for k, v in pri.items() if v in ("DEFER", "ABANDON")}

    write("research_dependency_matrix.csv",
          ["数据集", "依赖该数据的具体研究项目", "研究目的", "数据缺失的影响", "是否存在可接受替代数据", "依赖强度", "ALLOWED_RESEARCH_USE", "PROHIBITED_RESEARCH_USE"],
          [[D[k], *rest, *USE[k]] for k, *rest in DEP])
    write("pit_requirement_matrix.csv",
          ["数据集", "具体研究用途", "是否要求严格 PIT", "必需的时点字段", "可接受的时间精度", "当前 PIT 证据状态", "非 PIT 可开展的研究", "非 PIT 禁止得出的结论"],
          [[D[k], *rest] for k, *rest in PIT])
    write("data_source_cost_matrix.csv",
          ["数据集", "已知来源", "来源类型", "免费/付费/未知", "已知历史覆盖", "已知更新频率", "历史版本能力", "自动获取能力", "合同与使用限制", "费用状态", "证据来源", "未知事项"],
          [[D[k], *rest] for k, *rest in COST])
    write("purchase_priority_matrix.csv",
          ["数据集", "关联研究项目", "研究价值", "PIT 必要性", "当前缺口", "采购能否解决缺口", "预计采购优先级", "采购前必须确认的条件", "决策建议"],
          [[D[k], *rest] for k, *rest in PRI])
    write("non_pit_usable_datasets.csv",
          ["数据集", "可开展的非 PIT 研究", "可支持的结论", "不可支持的结论", "必须披露的限制", "建议使用的数据口径"],
          [[D[k], *rest] for k, *rest in NONPIT])
    write("deferred_or_abandoned_datasets.csv",
          ["数据集", "延期或放弃原因", "研究价值不足或数据风险", "替代方案", "重新启动的触发条件"],
          [[D[k], *rest] for k, *rest in DEF])


if __name__ == "__main__":
    main()
