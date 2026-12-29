# qlib/data 全量字段清单

生成日期：2026-12-26  
范围：`/Users/900game/Desktop/ai/qlib/data` 下全部可用数据与字段。  
机器可读副本：[`DATA_CATALOG.json`](DATA_CATALOG.json)，宽表完整列名以 JSON 为准。

## 本地分钟线已删除（需要时提醒下载）

- 删除日期：`2026-12-26`
- 已删数据集：`astock_minute_bars`、`astock_intraday_daily`、`index_minute`、`etf_qfq_minute`、`etf_hfq_minute`、`etf_raw_minute`
- 原路径、覆盖期和字段仍保留在本清单，便于以后按原规格重新下载
- **后续任务若需要分钟线、开盘容量或分钟回测，必须先提醒用户下载；禁止用日线静默替代**
- 日线、ETF 集合竞价、L2 日频因子未删

## 怎么用

1. 先按下面“按用途找表”定位数据集 `id`。
2. 再到对应章节查看路径、覆盖期和字段。
3. 利润表 / 资产负债表 / 现金流量表 / 国泰安季度合并宽表，正文只列前列字段，完整列名在 JSON。
4. 标了 `local_status=deleted` 的数据集本地已不在，使用前先提醒下载。
5. 本清单记录字段与本地状态，不改仍保留的源文件。

## 代码口径

- A股面板：`qlib_code`，如 `SZ000001`
- ETF / 指数包：`ts_code` 或 `code`，如 `000001.SZ`、`513100.SH`、`000300.SH`
- 基本面 staging：`instrument_key`，如 `CNStock:000001`

## 按用途找表

- A股日频 OHLCV / 停牌 / 涨跌停 / 市值：`astock_daily`
- A股衍生收益、波动、市值：`astock_derived_daily`
- 上市退市、板块、ST、行业：`security_master`
- 历史简称：`name_changes`
- 分票利润表 / 资产负债表 / 现金流量表：`astock_fundamentals_*`
- PIT 基本面：`fund_pit_by_year`
- 日频基本面因子：`fund_factors_daily`
- ETF 日线：`etf_qfq_daily`（前复权） / `etf_raw_daily`（未复权）
- 指数点位：`index_daily`
- 指数成分 / 权重快照：`index_members` / `index_weights`
- L2 日频因子：`l2_daily_factors`

## 覆盖期速查

- A股日频面板：`2000-01-04` ~ `2026-11-12`
- 基本面日频因子：`2000-01-04` ~ `2026-11-13`
- ETF 前复权日线：`2010-01-04` ~ `2026-12-11`
- 指数日线：`2005-01-04` ~ `2026-12-25`
- 指数成分快照：以各指数 `coverage.csv` 为准，成分表常见末日 `2026-12-11`
- L2 日频因子：`2017-01-03` ~ `2026-12-23`

## A股数据/_parquet

### `astock_daily`

- 路径：`/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/daily`
- 文件模式：`year=YYYY/*.parquet`
- 角色：A股未复权日频主面板
- 起始：`2000-01-04`
- 末日：`2026-11-12`
- 字段数：24
- 字段：`qlib_code`, `code6`, `name_from_file`, `日期`, `开盘价`, `最高价`, `最低价`, `收盘价`, `前收盘价`, `成交量(股)`, `成交额(元)`, `换手率(%)`, `停牌标记`, `复权因子(后)`, `总股本(股)`, `流通股本(股)`, `自由流通股本(股)`, `总市值(元)`, `流通市值(元)`, `涨停价`, `跌停价`, `涨跌停状态`, `首发上市日`, `year`
- 注意：按 year=YYYY 分区读取
- 注意：不要用会合并 year 类型的 Dataset 默认合并
- 注意：价格未复权，复权用 复权因子(后)

### `astock_derived_daily`

- 路径：`/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/derived/daily`
- 文件模式：`year=YYYY/part-00000.parquet`
- 角色：日频衍生收益/波动/市值
- 起始：`2000-01-04`
- 末日：`2026-11-12`
- 字段数：23
- 字段：`qlib_code`, `code6`, `date`, `RET_1D_RAW`, `GAP_OPEN_RAW`, `INTRADAY_RETURN`, `HIGH_LOW_RANGE`, `CLOSE_LOCATION`, `RET_5D`, `RET_21D`, `RET_63D`, `RET_126D`, `RET_252D`, `VOLATILITY_21D`, `VOLATILITY_63D`, `LOG_AMOUNT`, `LOG_VOLUME`, `TURNOVER_RATE`, `TOTAL_MCAP`, `FLOAT_MCAP`, `FREE_FLOAT_MCAP`, `FREE_FLOAT_RATIO`, `FLOAT_TURNOVER`

### `astock_adj_close_backward`

- 路径：`/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/derived/daily_extra/ADJ_CLOSE_BACKWARD`
- 文件模式：`year=YYYY/part-00000.parquet`
- 角色：后复权收盘价
- 字段数：4
- 字段：`qlib_code`, `code6`, `date`, `ADJ_CLOSE_BACKWARD`

### `astock_standardized_report_period`

- 路径：`/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/derived/fundamentals/standardized_report_period.parquet`
- 角色：标准化报告期与核心财务科目
- 字段数：23
- 字段：`qlib_code`, `code6`, `report_period`, `report_period_name`, `report_type`, `original_disclosure_date`, `latest_update_date`, `update_status`, `pit_usable`, `pit_note`, `value_basis`, `announce_date_income`, `update_date_income`, `REVENUE`, `OPERATING_PROFIT`, `NET_PROFIT`, `NET_PROFIT_PARENT`, `NET_PROFIT_PARENT_ADJ`, `TOTAL_ASSETS`, `TOTAL_LIABILITIES`, `EQUITY_PARENT`, `CFO_NET`, `AUDIT_OPINION`
- 注意：含 pit_usable / original_disclosure_date，使用前仍建议对照 staging PIT

### `security_master`

- 路径：`/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/security/security_master.parquet`
- 角色：证券主数据
- 行数：`5582`
- 字段数：15
- 字段：`证券代码`, `交易代码`, `证券简称`, `交易所`, `上市状态`, `上市日`, `退市日`, `板块`, `特别处理`, `所属行业`, `发行价`, `每手股数`, `省份`, `code6`, `qlib_code`

### `name_changes`

- 路径：`/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/security_events/name_changes.parquet`
- 角色：历史简称变更
- 行数：`13749`
- 字段数：6
- 字段：`证券代码`, `变更日期`, `公告日期`, `证券简称`, `code6`, `qlib_code`

### `code_mapping`

- 路径：`/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/metadata/code_mapping.parquet`
- 角色：代码与日线覆盖对照
- 行数：`5564`
- 字段数：6
- 字段：`code6`, `qlib_code`, `csv_path`, `n_rows`, `date_min`, `date_max`

### `field_mapping`

- 路径：`/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/metadata/field_mapping.csv`
- 角色：面板字段映射字典
- 字段数：8
- 字段：`table`, `source_col`, `standard_col`, `dtype`, `unit`, `mapping_status`, `null_meaning`, `source_file_glob`

### `derived_field_dictionary`

- 路径：`/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/derived/metadata/field_dictionary.csv`
- 角色：衍生字段公式字典
- 字段数：6
- 字段：`section`, `field`, `formula_or_source`, `frequency`, `adj_or_pit_note`, `is_alpha_candidate`

### `astock_minute_bars`

- 路径：`/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/minute/bars`
- 文件模式：`SHxxxxxx.parquet / SZxxxxxx.parquet`
- 角色：部分股票分钟线
- 本地状态：`deleted`（`2026-12-26` 已删；需要时提醒下载，禁止用日线替代）
- 证券数：`986`
- 字段数：28
- 字段：`MIN_SECURITY_CODE`, `code6`, `security_code_raw`, `MIN_TIMESTAMP`, `trade_date`, `MIN_OPEN_RAW`, `MIN_HIGH_RAW`, `MIN_LOW_RAW`, `MIN_CLOSE_RAW`, `MIN_VOLUME`, `MIN_AMOUNT`, `MIN_TRADE_COUNT`, `MIN_BAR_RETURN`, `MIN_OPEN_GAP`, `MIN_INTRABAR_RETURN`, `MIN_HIGH_LOW_RANGE`, `MIN_CLOSE_LOCATION`, `MIN_BODY_RETURN`, `MIN_UPPER_WICK_RATIO`, `MIN_LOWER_WICK_RATIO`, `MIN_LOG_VOLUME`, `MIN_LOG_AMOUNT`, `MIN_LOG_TRADE_COUNT`, `MIN_VWAP_PROXY`, `MIN_BAR_DURATION`, `MIN_SESSION_ID`, `MIN_BAR_INDEX`, `source_archive`

### `astock_intraday_daily`

- 路径：`/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/derived/minute/intraday_daily`
- 文件模式：`SHxxxxxx.parquet`
- 角色：分钟线汇总到日
- 本地状态：`deleted`（`2026-12-26` 已删；依赖分钟线，需要时提醒下载）
- 证券数：`986`
- 字段数：21
- 字段：`trade_date`, `INTRADAY_OPEN`, `INTRADAY_HIGH`, `INTRADAY_LOW`, `INTRADAY_CLOSE`, `INTRADAY_VOLUME`, `INTRADAY_AMOUNT`, `INTRADAY_TRADE_COUNT`, `INTRADAY_BAR_COUNT`, `qlib_code`, `code6`, `INTRADAY_VWAP_PROXY`, `INTRADAY_REALIZED_VARIANCE`, `INTRADAY_REALIZED_VOL`, `INTRADAY_COVERAGE_RATIO`, `OPENING_VOLUME_RATIO`, `CLOSING_VOLUME_RATIO`, `OPENING_AMOUNT_RATIO`, `CLOSING_AMOUNT_RATIO`, `AM_PM_VOLUME_RATIO`, `AM_PM_AMOUNT_RATIO`

### `astock_fundamentals_income`

- 路径：`/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/fundamentals/income`
- 文件模式：`*.parquet`
- 角色：分票利润表
- 文件数：`5891`
- 字段数：356
- 身份/前列字段：`qlib_code`, `code6`, `name_from_dir`, `证券代码`, `股票代码`, `股票简称`, `是否退市后`, `报告期`, `报告期名称`, `报告类型`, `公告日期`, `更新日期`
- 完整字段：见同目录 `DATA_CATALOG.json` 中该 `id` 的 `fields` / `union_fields`
- schema 变体：6 种；多数文件 207 列，并集 356 列
- 注意：银行/券商/保险及少数代码字段文件 schema 不同，完整可用列见 union_fields

### `astock_fundamentals_balance`

- 路径：`/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/fundamentals/balance`
- 文件模式：`*.parquet`
- 角色：分票资产负债表
- 文件数：`5891`
- 字段数：513
- 身份/前列字段：`qlib_code`, `code6`, `name_from_dir`, `证券代码`, `股票代码`, `股票简称`, `是否退市后`, `报告期`, `报告期名称`, `报告类型`, `公告日期`, `更新日期`
- 完整字段：见同目录 `DATA_CATALOG.json` 中该 `id` 的 `fields` / `union_fields`
- schema 变体：6 种；多数文件 323 列，并集 513 列
- 注意：银行/券商/保险及少数代码字段文件 schema 不同，完整可用列见 union_fields

### `astock_fundamentals_cashflow`

- 路径：`/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/fundamentals/cashflow`
- 文件模式：`*.parquet`
- 角色：分票现金流量表
- 文件数：`5890`
- 字段数：584
- 身份/前列字段：`qlib_code`, `code6`, `name_from_dir`, `证券代码`, `股票代码`, `股票简称`, `是否退市后`, `报告期`, `报告期名称`, `报告类型`, `公告日期`, `更新日期`
- 完整字段：见同目录 `DATA_CATALOG.json` 中该 `id` 的 `fields` / `union_fields`
- schema 变体：6 种；多数文件 258 列，并集 584 列
- 注意：银行/券商/保险及少数代码字段文件 schema 不同，完整可用列见 union_fields

### `astock_fundamentals_disclosure_ledger`

- 路径：`/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/fundamentals/disclosure_ledger`
- 文件模式：`*.parquet`
- 角色：分票披露账本
- 文件数：`5891`
- 字段数：15
- 字段：`qlib_code`, `code6`, `name_from_dir`, `报告期`, `是否退市后`, `报告期名称`, `报告类型`, `原始披露日`, `最近更新日`, `更新状态`, `滞后天数`, `利润表有`, `资产负债表有`, `现金流量表有`, `审计意见`

### `astock_financial_empty`

- 路径：`/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/financial`
- 角色：预留财务目录，当前 0 个 parquet
- 字段数：0
- 字段：无

### `astock_base_panel_empty`

- 路径：`/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet/base_panel/by_symbol`
- 角色：空目录
- 字段数：0
- 字段：无

## 全市场ETF复权日线分时数据

### `etf_qfq_daily`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线`
- 文件：`ETF日线_2010-2025_快上车整理.parquet`；`ETF日线_2026_快上车整理.parquet`
- 角色：ETF前复权日线
- 起始：`2010-01-04`
- 末日：`2026-12-11`
- 字段数：18
- 字段：`ts_code`, `trade_date`, `pre_close`, `open`, `high`, `low`, `close`, `change`, `pct_chg`, `vol`, `amount`, `unit_nav`, `accum_nav`, `share`, `scale`, `iopv`, `nav_premium`, `adj_factor`

### `etf_hfq_daily`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF后复权/日线`
- 文件：`ETF日线_2010-2025_快上车整理.parquet`；`ETF日线_2026_快上车整理.parquet`
- 角色：ETF后复权日线
- 字段数：18
- 字段：`ts_code`, `trade_date`, `pre_close`, `open`, `high`, `low`, `close`, `change`, `pct_chg`, `vol`, `amount`, `unit_nav`, `accum_nav`, `share`, `scale`, `iopv`, `nav_premium`, `adj_factor`

### `etf_raw_daily`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/日线数据`
- 文件：`ETF日线_2010-2025_快上车整理.parquet`；`ETF日线_2026_快上车整理.parquet`
- 角色：ETF未复权日线
- 字段数：17
- 字段：`ts_code`, `trade_date`, `pre_close`, `open`, `high`, `low`, `close`, `change`, `pct_chg`, `vol`, `amount`, `unit_nav`, `accum_nav`, `share`, `scale`, `iopv`, `nav_premium`
- 注意：无 adj_factor
- 注意：同目录 bak_before_tq 已于 2026-12-26 删除，主路径仍是正式 parquet

### `etf_qfq_minute`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/分钟线`
- 文件模式：`YYYY/{1,5,15,30,60}min_YYYY_快上车整理.parquet`
- 角色：ETF前复权分钟线
- 本地状态：`deleted`（`2026-12-26` 已删；需要时提醒下载，禁止用日线替代）
- 年份：`2010-2026`
- 字段数：10
- 字段：`ts_code`, `freq`, `trade_time`, `open`, `close`, `high`, `low`, `vol`, `amount`, `adj_factor`

### `etf_hfq_minute`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF后复权/分钟线`
- 角色：ETF后复权分钟线
- 本地状态：`deleted`（`2026-12-26` 已删；需要时提醒下载，禁止用日线替代）
- 年份：`2010-2026`
- 字段数：10
- 字段：`ts_code`, `freq`, `trade_time`, `open`, `close`, `high`, `low`, `vol`, `amount`, `adj_factor`

### `etf_raw_minute`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/分钟线数据`
- 文件模式：`YYYY/ETF{周期}历史行情_YYYY_快上车整理.parquet`
- 角色：ETF未复权分钟线
- 本地状态：`deleted`（`2026-12-26` 已删；需要时提醒下载，禁止用日线替代）
- 年份：`2010-2026`
- 字段数：9
- 字段：`ts_code`, `freq`, `trade_time`, `open`, `close`, `high`, `low`, `vol`, `amount`
- 注意：原 bak/tmp 残留已随本目录删除

### `etf_nav_share_scale`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/IOPV`
- 文件模式：`ETF净值份额规模_YYYY_快上车整理.parquet`
- 角色：ETF净值/份额/规模
- 文件数：`26`
- 字段数：6
- 字段：`ts_code`, `trade_date`, `unit_nav`, `accum_nav`, `share`, `scale`
- 注意：目录名是 IOPV，但该表字段是净值份额规模，不含 iopv 列

### `etf_adj_factor`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/复权因子数据/ETF复权因子_快上车整理.parquet`
- 角色：ETF复权因子
- 字段数：3
- 字段：`adj_factor`, `trade_date`, `ts_code`

### `etf_auction`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/集合竞价`
- 文件模式：`etf_auction_YYYY_快上车整理.parquet`
- 角色：ETF集合竞价
- 文件数：`17`
- 字段数：12
- 字段：`ts_code`, `trade_date`, `price`, `pre_close`, `pct_chg`, `vol`, `amount`, `turnover_rate`, `volume_ratio`, `float_share`, `name`, `source`

### `etf_basic_parquet`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/基础信息/ETF清单_快上车整理.parquet`
- 角色：ETF基础信息
- 行数：`1785`
- 字段数：14
- 字段：`cname`, `csname`, `custod_name`, `etf_type`, `exchange`, `extname`, `index_code`, `index_name`, `list_date`, `list_status`, `mgr_name`, `mgt_fee`, `setup_date`, `ts_code`

### `etf_basic_listed_last_trade_csv`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/基础信息/ETF清单_仅上市_含日线最新日_快上车整理.csv`
- 角色：ETF上市清单含日线最新日
- 字段数：15
- 字段：`cname`, `csname`, `custod_name`, `etf_type`, `exchange`, `extname`, `index_code`, `index_name`, `list_date`, `list_status`, `mgr_name`, `mgt_fee`, `setup_date`, `ts_code`, `last_trade_date`
- 注意：last_trade_date 可能落后于日线 parquet 末日，不能当行情末日

### `etf_auction_delist_heuristic_csv`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/集合竞价/退市或清盘_本地启发式清单_快上车整理.csv`
- 角色：ETF退市或清盘启发式清单
- 字段数：4
- 字段：`ts_code`, `dmin`, `dmax`, `n`

## 全市场指数-全量数据

### `index_daily`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场指数-全量数据/index_parquet/daily`
- 文件模式：`YYYY.parquet`
- 角色：指数未复权日线
- 起始：`2005-01-04`
- 末日：`2026-12-25`
- 指数数：`732`
- 字段数：13
- 字段：`code`, `time`, `open`, `high`, `low`, `close`, `volume`, `money`, `pre_close`, `change`, `pct_chg`, `amplitude`, `name`

### `index_minute`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场指数-全量数据/index_parquet`
- 文件模式：`{1min,5min,15min,30min,60min}/...`
- 角色：指数分钟线
- 本地状态：`deleted`（`2026-12-26` 已删 `1min/5min/15min/30min/60min`；需要时提醒下载，禁止用日线替代）
- 起始：`2005-01-04`
- 末日：`2026-12-25`
- 字段数：10
- 字段：`code`, `time`, `open`, `high`, `low`, `close`, `volume`, `money`, `pct_chg`, `amplitude`
- 注意：分钟表无 pre_close/change/name，与日线字段不同
- 注意：`daily/`、`coverage.csv`、`minute_gaps.parquet` 仍保留

### `index_coverage`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场指数-全量数据/index_parquet/coverage.csv`
- 角色：指数行情覆盖清单
- 字段数：7
- 字段：`code`, `period`, `first_bar`, `last_bar`, `rows`, `missing_factor`, `partial_bars`

### `index_minute_gaps`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场指数-全量数据/index_parquet/minute_gaps.parquet`
- 角色：有日线但缺有效1分钟的缺口
- 字段数：2
- 字段：`code`, `trade_date`
- 注意：对应的指数分钟线本地已于 2026-12-26 删除；本缺口清单仅作以后重新下载时对照

### `index_members`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场指数-全量数据/index_parquet/index_components_parquet/index_members.parquet`
- 角色：指数成分月度快照
- 行数：`21306912`
- 字段数：3
- 字段：`asof_date`, `index_code`, `code`
- 注意：asof_date 是查询基准日，多数为月末附近快照，不是每个交易日
- 注意：原重复副本 `全市场指数-全量数据/A股指数-仅指数成分和权重/index_components_parquet` 已于 2026-12-26 删除，主路径仍是本目录

### `index_weights`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场指数-全量数据/index_parquet/index_components_parquet/index_weights.parquet`
- 角色：指数权重快照
- 行数：`21354569`
- 字段数：5
- 字段：`asof_date`, `index_code`, `code`, `source_date`, `weight`
- 注意：weight 为百分数
- 注意：asof_date 与 source_date 可能不同
- 注意：覆盖可能短于 members

### `index_weight_checks`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场指数-全量数据/index_parquet/index_components_parquet/weight_checks.parquet`
- 角色：权重和校验
- 字段数：7
- 字段：`index_code`, `asof_date`, `first_source_date`, `last_source_date`, `constituents`, `weight_pct`, `check_sum`

### `index_components_coverage`

- 路径：`/Users/900game/Desktop/ai/qlib/data/全市场指数-全量数据/index_parquet/index_components_parquet/coverage.csv`
- 角色：成分/权重覆盖清单，不是成分名单
- 字段数：5
- 字段：`code`, `period`, `first_bar`, `last_bar`, `rows`

## fundamental_staging

### `fund_pit_by_year`

- 路径：`/Users/900game/Desktop/ai/qlib/data/fundamental_staging/fund_cn/pit/by_year`
- 文件模式：`YYYY.parquet`
- 角色：PIT基本面长表
- 字段数：16
- 字段：`instrument_key`, `report_period_start`, `report_period_end`, `fiscal_year`, `fiscal_quarter`, `publish_time`, `available_time`, `currency`, `revision`, `is_restatement`, `source`, `quality_tag`, `metric_code`, `value`, `unit`, `source_record_id`
- 注意：使用 available_time 判断当时可得

### `fund_pit_metrics`

- 路径：`/Users/900game/Desktop/ai/qlib/data/fundamental_staging/fund_cn/pit/metrics.parquet`
- 角色：PIT基本面全量长表
- 字段数：16
- 字段：`instrument_key`, `report_period_start`, `report_period_end`, `fiscal_year`, `fiscal_quarter`, `publish_time`, `available_time`, `currency`, `revision`, `is_restatement`, `source`, `quality_tag`, `metric_code`, `value`, `unit`, `source_record_id`

### `fund_announce`

- 路径：`/Users/900game/Desktop/ai/qlib/data/fundamental_staging/fund_cn/announce/announce.parquet`
- 角色：财报公告时间
- 字段数：8
- 字段：`instrument_key`, `report_period_end`, `publish_time`, `available_time`, `revision`, `is_restatement`, `source`, `source_record_id`

### `fund_industry_map`

- 路径：`/Users/900game/Desktop/ai/qlib/data/fundamental_staging/fund_cn/industry/industry_map.parquet`
- 角色：行业映射
- 字段数：4
- 字段：`instrument_key`, `industry_code`, `industry_name`, `as_of`
- 注意：含 as_of，但是否历史PIT需按该字段使用，不能默认当前行业回填

### `fund_statements`

- 路径：`/Users/900game/Desktop/ai/qlib/data/fundamental_staging/fund_cn/statements/statements.parquet`
- 角色：报表科目长表
- 字段数：12
- 字段：`instrument_key`, `report_period_end`, `report_period_start`, `fiscal_year`, `fiscal_quarter`, `statement_type`, `field_code`, `value`, `currency`, `source`, `source_record_id`, `revision`

### `fund_factors_daily`

- 路径：`/Users/900game/Desktop/ai/qlib/data/fundamental_staging/factors/fund_cn/v1`
- 文件模式：`YYYY/YYYYMM/YYYYMMDD.parquet`
- 角色：日频基本面因子
- 起始：`2000-01-04`
- 末日：`2026-11-13`
- 文件数：`4799`
- 字段数：16
- 字段：`trading_date`, `instrument_key`, `roe`, `roa`, `gross_margin`, `net_margin`, `debt_to_asset`, `revenue_yoy`, `net_profit_yoy`, `total_assets_yoy`, `ocf_to_net_profit`, `ocf_to_revenue`, `pe_ttm`, `pb`, `ps_ttm`, `shares_source`

### `fund_share_capital_empty`

- 路径：`/Users/900game/Desktop/ai/qlib/data/fundamental_staging/fund_cn/share_capital`
- 角色：空目录
- 字段数：0
- 字段：无

## A股上市公司财务数据

### `csmar_quarterly_merged`

- 路径：`/Users/900game/Desktop/ai/qlib/data/A股上市公司财务数据/季度合并.csv`
- 角色：国泰安季度合并宽表
- 字段数：835
- 身份/前列字段：`证券代码`, `季度日期`, `股票简称`, `报表类型编码`, `公告来源`, `行业代码`, `行业名称`, `行业代码1`, `行业名称1`, `流动比率`, `速动比率`, `保守速动比率`
- 完整字段：见同目录 `DATA_CATALOG.json` 中该 `id` 的 `fields` / `union_fields`
- 字段说明：`/Users/900game/Desktop/ai/qlib/data/A股上市公司财务数据/字段说明.txt`

### `csmar_raw_libs`

- 路径：`/Users/900game/Desktop/ai/qlib/data/A股上市公司财务数据/原始数据`
- 角色：国泰安原始分子库
- 字段数：0
- 字段：无
- 注意：各子库含 xlsx 与 DES 说明；完整科目见 字段说明.txt 与 季度合并.csv
- 子库：
  - `偿债能力092030927(仅供vip使用)`：FI_T1.xlsx, FI_T1[DES][xlsx].txt, 版权声明.pdf
  - `利润表092529793(仅供vip使用)`：FS_Comins.xlsx, FS_Comins[DES][xlsx].txt, 版权声明.pdf
  - `发展能力092333901(仅供vip使用)`：FI_T8.xlsx, FI_T8[DES][xlsx].txt, 版权声明.pdf
  - `年度`：empirical-cmq90mxwn000fqnaunddukpcd.zip, empirical-cmq90q48z000xqnauh52865ud.zip, empirical-cmq90xsw60025qnauxvu0cw6q.zip, empirical-cmq910jdj0031qnau4q824dmc.zip, empirical-cmq92bnip000fqn4djt5h8tuh.zip, empirical-cmq92f3pu0013qn4d2whnwile (1).zip, empirical-cmq92f3pu0013qn4d2whnwile.zip, empirical-cmq92lp0c001zqn4d7d768tum.zip, empirical-cmq94d2dq0007qn0rd32jnt3a.zip, empirical-cmq94fi2z000vqn0rburtq080.zip, empirical-cmq95cld80003qnyw0ebbtwco.zip, empirical-cmq96iutt000rqni62qhurazo.zip, 上市公司财务指标数据表(年)093301666(仅供vip使用), 上市公司财务指标数据表(年)093301666(仅供vip使用).zip, 财务指标093506164(仅供vip使用), 财务指标093506164(仅供vip使用).zip, 财务指标文件093406861(仅供vip使用), 财务指标文件093406861(仅供vip使用).zip
  - `披露财务指标092026719(仅供vip使用)`：FI_T2.xlsx, FI_T2[DES][xlsx].txt, 版权声明.pdf
  - `每股指标092434240(仅供vip使用)`：FI_T9.xlsx, FI_T9[DES][xlsx].txt, 版权声明.pdf
  - `比率结构092126554(仅供vip使用)`：FI_T3.xlsx, FI_T3[DES][xlsx].txt, 版权声明.pdf
  - `现金流分析092232939(仅供vip使用)`：FI_T6.xlsx, FI_T6[DES][xlsx].txt, 版权声明.pdf
  - `现金流量表(直接法)092540100(仅供vip使用)`：FS_Comscfd.xlsx, FS_Comscfd[DES][xlsx].txt, 版权声明.pdf
  - `现金流量表(间接法)092449450(仅供vip使用)`：FS_Comscfi.xlsx, FS_Comscfi[DES][xlsx].txt, 版权声明.pdf
  - `盈利能力092301197(仅供vip使用)`：FI_T5.xlsx, FI_T5[DES][xlsx].txt, 版权声明.pdf
  - `相对价值指标092319772(仅供vip使用)`：FI_T10.xlsx, FI_T10[DES][xlsx].txt, 版权声明.pdf
  - `经营能力092234766(仅供vip使用)`：FI_T4.xlsx, FI_T4[DES][xlsx].txt, 版权声明.pdf
  - `股利分配092310505(仅供vip使用)`：FI_T11.xlsx, FI_T11[DES][xlsx].txt, 版权声明.pdf
  - `资产负债表092648951(仅供vip使用)`：FS_Combas.xlsx, FS_Combas[DES][xlsx].txt, 版权声明.pdf
  - `风险水平092210377(仅供vip使用)`：FI_T7.xlsx, FI_T7[DES][xlsx].txt, 版权声明.pdf

## level2_staging

### `l2_daily_factors`

- 路径：`/Users/900game/Desktop/ai/qlib/data/level2_staging/factors/l2_daily/v1`
- 文件模式：`YYYY/YYYYMM/YYYYMMDD.parquet`
- 角色：L2日频因子
- 起始：`2017-01-03`
- 末日：`2026-12-23`
- 字段数：102
- 字段：`trade_date`, `symbol`, `l2_trade_count`, `l2_trade_volume`, `l2_trade_amount`, `l2_trade_volume_mean`, `l2_trade_volume_std`, `l2_trade_volume_max`, `l2_trade_amount_mean`, `l2_trade_amount_std`, `l2_trade_amount_max`, `l2_trade_amount_median`, `l2_trade_amount_skew`, `l2_trade_amount_kurt`, `l2_trade_price_mean`, `l2_trade_price_std`, `l2_vwap`, `l2_vwap_deviation`, `l2_active_buy_volume`, `l2_active_sell_volume`, `l2_active_buy_amount`, `l2_active_sell_amount`, `l2_active_buy_count`, `l2_active_sell_count`, `l2_active_buy_amount_ratio`, `l2_active_sell_amount_ratio`, `l2_trade_amount_imbalance`, `l2_trade_volume_imbalance`, `l2_trade_amount_imbalance_ratio`, `l2_trade_volume_imbalance_ratio`, `l2_trade_count_imbalance`, `l2_trade_count_imbalance_ratio`, `l2_large_trade_count`, `l2_large_trade_volume`, `l2_large_trade_amount`, `l2_large_trade_amount_ratio`, `l2_large_trade_volume_ratio`, `l2_large_active_buy_amount`, `l2_large_active_sell_amount`, `l2_large_net_buy_amount`, `l2_large_net_buy_amount_ratio`, `l2_max_trade_amount_ratio`, `l2_top5_trade_amount_ratio`, `l2_trade_amount_hhi`, `l2_mid_price_mean`, `l2_mid_price_std`, `l2_spread_mean`, `l2_spread_std`, `l2_relative_spread_mean`, `l2_relative_spread_std`, `l2_bid1_volume`, `l2_ask1_volume`, `l2_bid_depth5_mean`, `l2_ask_depth5_mean`, `l2_bid_depth5_std`, `l2_ask_depth5_std`, `l2_depth5_diff`, `l2_depth5_ratio`, `l2_obi5_mean`, `l2_obi5_std`, `l2_obi5_max`, `l2_obi5_min`, `l2_obi5_close`, `l2_obi10_mean`, `l2_microprice_deviation_mean`, `l2_microprice_deviation_std`, `l2_bid_order_volume`, `l2_ask_order_volume`, `l2_bid_order_amount`, `l2_ask_order_amount`, `l2_order_volume_imbalance_ratio`, `l2_order_amount_imbalance_ratio`, `l2_bid_cancel_volume`, `l2_ask_cancel_volume`, `l2_bid_cancel_amount`, `l2_ask_cancel_amount`, `l2_bid_cancel_rate`, `l2_ask_cancel_rate`, `l2_cancel_volume_imbalance_ratio`, `l2_cancel_amount_imbalance_ratio`, `l2_amihud_illiquidity`, `l2_book_depth_mean`, `l2_book_depth_volatility`, `l2_depth_amount_ratio`, `l2_trade_interval_mean`, `l2_trade_interval_std`, `l2_trade_arrival_rate`, `l2_intraday_return_std`, `l2_intraday_max_drawdown`, `l2_intraday_amount_cv`, `l2_open_amount_ratio`, `l2_close_amount_ratio`, `l2_close_imbalance`, `l2_close_obi`, `l2_ofi1`, `l2_ofi5`, `l2_ofi_std`, `l2_ofi_price_corr`, `l2_trade_book_imbalance_diff`, `l2_trade_price_direction_agreement`, `l2_effective_spread`, `l2_kyle_lambda`

### `l2_daily_status`

- 路径：`/Users/900game/Desktop/ai/qlib/data/level2_staging/factors/l2_daily/v1`
- 文件模式：`YYYY/YYYYMM/YYYYMMDD.status.parquet`
- 角色：L2因子生成状态
- 字段数：4
- 字段：`symbol`, `factor_group`, `status`, `source_version`

## level2_raw

### `l2_raw_empty`

- 路径：`/Users/900game/Desktop/ai/qlib/data/level2_raw`
- 角色：空目录
- 字段数：0
- 字段：无

## 20261217.7z

### `tick_archive_quote`

- 路径：`/Users/900game/Desktop/ai/qlib/data/20261217.7z`
- 压缩包内路径：`20261217/<code>/行情.csv`
- 角色：未解压快照/盘口行情
- 字段数：66
- 字段：`万得代码`, `交易所代码`, `自然日`, `时间`, `成交价`, `成交量`, `成交额`, `成交笔数`, `IOPV`, `成交标志`, `BS标志`, `当日累计成交量`, `当日成交额`, `最高价`, `最低价`, `开盘价`, `前收盘`, `申卖价1`, `申卖价2`, `申卖价3`, `申卖价4`, `申卖价5`, `申卖价6`, `申卖价7`, `申卖价8`, `申卖价9`, `申卖价10`, `申卖量1`, `申卖量2`, `申卖量3`, `申卖量4`, `申卖量5`, `申卖量6`, `申卖量7`, `申卖量8`, `申卖量9`, `申卖量10`, `申买价1`, `申买价2`, `申买价3`, `申买价4`, `申买价5`, `申买价6`, `申买价7`, `申买价8`, `申买价9`, `申买价10`, `申买量1`, `申买量2`, `申买量3`, `申买量4`, `申买量5`, `申买量6`, `申买量7`, `申买量8`, `申买量9`, `申买量10`, `加权平均叫卖价`, `加权平均叫买价`, `叫卖总量`, `叫买总量`, `不加权指数`, `品种总数`, `上涨品种数`, `下跌品种数`, `持平品种数`

### `tick_archive_order`

- 路径：`/Users/900game/Desktop/ai/qlib/data/20261217.7z`
- 压缩包内路径：`20261217/<code>/逐笔委托.csv`
- 角色：未解压逐笔委托
- 字段数：10
- 字段：`万得代码`, `交易所代码`, `自然日`, `时间`, `委托编号`, `交易所委托号`, `委托类型`, `委托代码`, `委托价格`, `委托数量`

### `tick_archive_trade`

- 路径：`/Users/900game/Desktop/ai/qlib/data/20261217.7z`
- 压缩包内路径：`20261217/<code>/逐笔成交.csv`
- 角色：未解压逐笔成交
- 字段数：12
- 字段：`万得代码`, `交易所代码`, `自然日`, `时间`, `成交编号`, `成交代码`, `委托代码`, `BS标志`, `成交价格`, `成交数量`, `叫卖序号`, `叫买序号`

## 中国电力年鉴

### `power_yearbook`

- 路径：`/Users/900game/Desktop/ai/qlib/data/中国电力年鉴/中国电力统计年鉴2025.pdf`
- 角色：旁路资料，无表字段
- 字段数：0
- 字段：无

## 附录：不在 qlib/data 的相关路径

- Qlib 行情、交易日历、instruments：`/Users/900game/.qlib/qlib_data/cn_data`
- 本清单不展开该目录字段；需要时另查 Qlib 数据本身。
