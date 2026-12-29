# REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D__CLOSE_FILL

## 冻结规格
- 唯一变更：成交从 T+1 Open 改为 T+1 Close
- 信号仍是 T Close；名单、切换、21 日网格与原 EPDELTA 包一致
- 费用继续 COST_V1，不改 LightGBM 卖出 15bp
- Paper=NO；Live=NO
- Forward 未改: True
- 原 T+1 Open 包未改: True

## 结果
### W_2023_2026
- 原 T+1 Open 100k 年化超额: 0.20418624634806481
- 收盘成交 100k: annual_return=0.17018194156057054, annual_net_excess=0.16323708185215602, delta_vs_open=-0.040949164495908796, mdd=-0.20437971157142276
- 收盘成交 200k: annual_return=0.18804875987792502, annual_net_excess=0.1811039001695105, delta_vs_open=-0.00675567096866958, mdd=-0.23482022017796866

### W_2007_2016
- 原 T+1 Open 100k 年化超额: -0.05584620334205004
- 收盘成交 100k: annual_return=-0.014273049958143491, annual_net_excess=-0.06429049956834787, delta_vs_open=-0.008444296226297832, mdd=-0.842173688820286
- 收盘成交 200k: annual_return=-0.01745246662917299, annual_net_excess=-0.06746991623937737, delta_vs_open=-0.0014637968136805846, mdd=-0.8470707118329639

### W_2006_2026
- 原 T+1 Open 100k 年化超额: -0.04261619437669628
- 收盘成交 100k: annual_return=0.04182286434421556, annual_net_excess=-0.02877768521905777, delta_vs_open=0.013838509157638512, mdd=-0.8079465841546456
- 收盘成交 200k: annual_return=0.04508659609898702, annual_net_excess=-0.02551395346428631, delta_vs_open=0.007073904999281844, mdd=-0.8033234142325767

