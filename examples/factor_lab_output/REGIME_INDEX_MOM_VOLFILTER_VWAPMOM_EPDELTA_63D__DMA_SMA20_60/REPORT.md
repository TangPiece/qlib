# REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D__DMA_SMA20_60

## 冻结规格
- 唯一变更：切换条件改为 sh000300 收盘 SMA20/SMA60
- SMA20(T)>SMA60(T) → 下一期 B；否则 A；相等 → A
- 窗口不足或收盘缺失/非有限 → A，记 fallback
- A=EP_Qlib_Delta；B=VWAP_MOM；CSI300 PIT；T Close / T+1 Open；Top10 EW；21 日；COST_V1
- Paper=NO；Live=NO
- Forward 未改: True

## 结果
### W_2023_2026
- 100k: annual_net_excess=0.030184242068410194, sharpe=0.2742452079764627, mdd=-0.3467514777067161, switch_count=15, fallback=0
- 200k: annual_net_excess=0.03318404882138615, sharpe=0.2800249191090094, mdd=-0.4004574641454174, switch_count=15, fallback=0

### W_2007_2016
- 100k: annual_net_excess=-0.08900854208360953, sharpe=0.06066702611283708, mdd=-0.8322365074517037, switch_count=32, fallback=0
- 200k: annual_net_excess=-0.09451300018825626, sharpe=0.05504769030105747, mdd=-0.8441486551479195, switch_count=32, fallback=0

### W_2006_2026
- 100k: annual_net_excess=-0.09774875447403897, sharpe=0.03407964222404637, mdd=-0.8901798385912623, switch_count=77, fallback=0
- 200k: annual_net_excess=-0.10688823833658523, sharpe=0.006274699304228186, mdd=-0.9092344357583795, switch_count=77, fallback=0

