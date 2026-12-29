# REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D__MA50_200_CLOSE

## 冻结规格
- 唯一变更：切换条件改为 sh000300 收盘 SMA50/SMA200 且收盘相对 SMA200
- SMA50(T)>SMA200(T) 且 Close(T)>SMA200(T) → 下一期 B；否则 A；相等 → A
- 窗口不足或收盘缺失/非有限 → A，记 fallback
- A=EP_Qlib_Delta；B=VWAP_MOM；CSI300 PIT；T Close / T+1 Open；Top10 EW；21 日；COST_V1
- Paper=NO；Live=NO
- Forward 未改: True

## 结果
### W_2023_2026
- 100k: annual_net_excess=0.1393676406252713, sharpe=0.660663358331661, mdd=-0.33764332903241534, switch_count=8, fallback=0
- 200k: annual_net_excess=0.15149763414112472, sharpe=0.6576936164627334, mdd=-0.3731295948310619, switch_count=8, fallback=0

### W_2007_2016
- 100k: annual_net_excess=-0.07949750035236702, sharpe=0.07388208796403098, mdd=-0.8468040398378527, switch_count=12, fallback=0
- 200k: annual_net_excess=-0.08613208430179953, sharpe=0.06299335954057733, mdd=-0.8563589431566184, switch_count=12, fallback=0

### W_2006_2026
- 100k: annual_net_excess=-0.08270389601689854, sharpe=0.09380973260358463, mdd=-0.872630613047402, switch_count=21, fallback=0
- 200k: annual_net_excess=-0.06283114706465942, sharpe=0.1705532248105075, mdd=-0.889535225761436, switch_count=21, fallback=0

