# Label Extreme Anomaly Audit

## 政策
- 无 Winsorize；不自动删除异常样本；仅在有证据时标记 data_error_suspect

## 旧报告极值（SH000300 Open 口径）
- max≈2.388127326965332 @ 2020-07-10 SH601216
- min≈-0.7261787056922913 @ 2017-12-28 SH600074

## 新 Y_H21 极值（H00300 Close 口径）
- recomputed old max/min：`{"min": {"datetime": "2017-12-28", "instrument": "SH600074", "value": -0.7261787056922913}, "max": {"datetime": "2020-07-10", "instrument": "SH601216", "value": 2.388127326965332}, "abs_top": [{"datetime": "2020-07-10", "instrument": "SH601216", "value": 2.388127326965332}, {"datetime": "2020-07-09", "instrument": "SH601216", "value": 2.3259286880493164}, {"datetime": "2020-07-07", "instrument": "SH601216", "value": 2.120265007019043}, {"datetime": "2020-07-14", "instrument": "SH601216", "value": 2.1089110374450684}, {"datetime": "2020-07-17", "instrument": "SH601216", "value": 2.10322904586792}], "dist": {"n": 706108, "mean": 0.0009364980347247947, "std": 0.10020943006311925, "min": -0.7261787056922913, "max": 2.388127326965332, "p1": -0.20754673182964326, "p50": -0.008673787117004395, "p...`
- new extremes：`{"min": {"datetime": "2017-12-28", "instrument": "SH600074", "value": -0.7166542410850525}, "max": {"datetime": "2020-07-10", "instrument": "SH601216", "value": 2.4168901443481445}, "abs_top": [{"datetime": "2020-07-10", "instrument": "SH601216", "value": 2.4168901443481445}, {"datetime": "2020-07-09", "instrument": "SH601216", "value": 2.303283214569092}, {"datetime": "2020-07-07", "instrument": "SH601216", "value": 2.1346287727355957}, {"datetime": "2020-07-03", "instrument": "SH601216", "value": 2.1288743019104004}, {"datetime": "2020-07-17", "instrument": "SH601216", "value": 2.1204209327697754}], "dist": {"n": 706108, "mean": -0.0010853659072296664, "std": 0.10137625691936956, "min": -0.7166542410850525, "max": 2.4168901443481445, "p1": -0.21223967730998994, "p50": -0.0105928182601928...`

## 总体结论：`valid_extreme`

### Case: old_report_max / SH601216 @ 2020-07-10
- conclusion: **valid_extreme**
- entry/exit: 2020-07-13 → 2020-08-11
- stock_open_return: 2.385596855322108
- H00300_close_return: -0.03129349553133898
- y_h21_manual: 2.4168903508534467
- factor_changed: True
- suspend_clues: `[{"date": "2020-07-13", "open": 1.5811083316802979, "volume": 2089440.5, "suspect_suspend": false}, {"date": "2020-08-11", "open": 5.3529953956604, "volume": 16414915.0, "suspect_suspend": false}]`
- action: retain_sample_no_winsorize_no_drop

### Case: old_report_min / SH600074 @ 2017-12-28
- conclusion: **valid_extreme**
- entry/exit: 2017-12-29 → 2018-01-30
- stock_open_return: -0.6606028596023557
- H00300_close_return: 0.05605140170447531
- y_h21_manual: -0.716654261306831
- factor_changed: True
- suspend_clues: `[{"date": "2017-12-29", "open": 6.414518356323242, "volume": 558.5469970703125, "suspect_suspend": false}, {"date": "2018-01-30", "open": 2.1770691871643066, "volume": 48186.45703125, "suspect_suspend": false}]`
- action: retain_sample_no_winsorize_no_drop

### Case: new_Y_H21_max / SH601216 @ 2020-07-10
- conclusion: **valid_extreme**
- entry/exit: 2020-07-13 → 2020-08-11
- stock_open_return: 2.385596855322108
- H00300_close_return: -0.03129349553133898
- y_h21_manual: 2.4168903508534467
- factor_changed: True
- suspend_clues: `[{"date": "2020-07-13", "open": 1.5811083316802979, "volume": 2089440.5, "suspect_suspend": false}, {"date": "2020-08-11", "open": 5.3529953956604, "volume": 16414915.0, "suspect_suspend": false}]`
- action: retain_sample_no_winsorize_no_drop

### Case: new_Y_H21_min / SH600074 @ 2017-12-28
- conclusion: **valid_extreme**
- entry/exit: 2017-12-29 → 2018-01-30
- stock_open_return: -0.6606028596023557
- H00300_close_return: 0.05605140170447531
- y_h21_manual: -0.716654261306831
- factor_changed: True
- suspend_clues: `[{"date": "2017-12-29", "open": 6.414518356323242, "volume": 558.5469970703125, "suspect_suspend": false}, {"date": "2018-01-30", "open": 2.1770691871643066, "volume": 48186.45703125, "suspect_suspend": false}]`
- action: retain_sample_no_winsorize_no_drop
