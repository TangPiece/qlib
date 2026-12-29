# AB_SWITCH_VALIDATION_HIST_2006_2022_FROZEN_V1

## 包性质
- 历史验证，非 OOS 资格重判
- 多方案事前注册，不是搜参，不选最优改规则
- Paper=NO；Live=NO；Forward 未改
- forward_unchanged: True
- overall_status: PASS

## 冻结规格摘要
- B 固定 VWAP_MOM
- 包 R：A=LOW_CLOSE_VWAP_DEV，主窗 2006-01-04~2022-12-30
- 包 E：A=EP_Qlib_Delta，主窗 2006-03-14~2022-12-30
- 方案 S0–S5 事前注册；S0 为当前冻结规则对照
- 主门只计 T<=2022-09-30 的完整新开 B 事件
- 末段接盘标签：R252>0 且随后 63 日指数最大回撤>=15%；只诊断，不回写信号

## 分方案结果
### 包 R / A=LOW_CLOSE_VWAP_DEV
- S0: PASS checks={'G1': True, 'G2': True, 'G3': True, 'G4': True} late=4/24 ratio=0.16666666666666666 main_excess_100k=-0.11946265084347674 main_excess_200k=-0.12341042477524922 B_periods=77
- S1: PASS checks={'G1': True, 'G2': True, 'G3': True, 'G4': True} late=0/9 ratio=0.0 main_excess_100k=-0.08652248619259639 main_excess_200k=-0.0854039673216429 B_periods=16
- S2: PASS checks={'G1': True, 'G2': True, 'G3': True, 'G4': True} late=0/9 ratio=0.0 main_excess_100k=-0.0872617610897819 main_excess_200k=-0.08596360220517552 B_periods=36
- S3: PASS checks={'G1': True, 'G2': True, 'G3': True, 'G4': True} late=0/12 ratio=0.0 main_excess_100k=-0.08832519339610445 main_excess_200k=-0.0881024516381308 B_periods=44
- S4: PASS checks={'G1': True, 'G2': True, 'G3': True, 'G4': True} late=1/14 ratio=0.07142857142857142 main_excess_100k=-0.09415203499195746 main_excess_200k=-0.09679651811476708 B_periods=25
- S5: PASS checks={'G1': True, 'G2': True, 'G3': True, 'G4': True} late=0/11 ratio=0.0 main_excess_100k=-0.08133067205105449 main_excess_200k=-0.07959074578611447 B_periods=39

### 包 E / A=EP_Qlib_Delta
- S0: PASS checks={'G1': True, 'G2': True, 'G3': True, 'G4': True} late=4/24 ratio=0.16666666666666666 main_excess_100k=-0.07167850021973665 main_excess_200k=-0.06942221839330398 B_periods=76
- S1: PASS checks={'G1': True, 'G2': True, 'G3': True, 'G4': True} late=0/9 ratio=0.0 main_excess_100k=-0.0344903464460371 main_excess_200k=-0.03603554615014759 B_periods=16
- S2: PASS checks={'G1': True, 'G2': True, 'G3': True, 'G4': True} late=0/9 ratio=0.0 main_excess_100k=-0.059753702936165665 main_excess_200k=-0.06240447533187776 B_periods=36
- S3: PASS checks={'G1': True, 'G2': True, 'G3': True, 'G4': True} late=0/12 ratio=0.0 main_excess_100k=-0.06564799297797252 main_excess_200k=-0.06980175044030368 B_periods=44
- S4: PASS checks={'G1': True, 'G2': True, 'G3': True, 'G4': True} late=1/14 ratio=0.07142857142857142 main_excess_100k=-0.05397119374465942 main_excess_200k=-0.053972759965362105 B_periods=25
- S5: PASS checks={'G1': True, 'G2': True, 'G3': True, 'G4': True} late=0/11 ratio=0.0 main_excess_100k=-0.04642321921868309 main_excess_200k=-0.04829209689013014 B_periods=39

## 缺口
- 即时接盘诊断用收盘路径近似，只报告不进门
- 2023-2026 切片不与冻结 OOS 混用
- 本包不授权 Paper/Live，不替换原 REGIME / EPDELTA
