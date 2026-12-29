# Index_399101_Collector_Isolation_Architecture_Review_v1

## 结论

只读隔离架构评审已提交，等待独立审查。  
状态：ISOLATION_ARCHITECTURE_REVIEW_SUBMITTED_PENDING_INDEPENDENT_REVIEW  
授权级别：READ_ONLY_ARCHITECTURE_REVIEW_ONLY  
V5 代码：未改  
Collector 代码：未改  
权限 / 所有权：未改  
新 UID：未创建  
sandbox：未安装  
新增测试：未运行  
V6：未创建  
Collector_Runtime：NOT_AUTHORIZED  
真实接口请求：0  
新数据抓取：0  
Paper=NO，Live=NO  
Phase 4：NOT_AUTHORIZED  
Forward：UNTOUCHED  
399101 日频 PIT：FAIL  
历史口径：MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT  

V5 独立审查结论保持：FIX-01 REVISE；FIX-02 PASS_WITH_LIMITATIONS；FIX-03 PASS_WITH_LIMITATIONS；本地开发验收 REVISE；隔离结论 NOT_PROVEN。

推荐架构：方案 C + 方案 A。方案 B 只能作为可选加固，不能单独构成可证明边界。  
当前机器尚未具备该边界：Collector 与全部保护区同属 uid 501，且该用户可写保护区及其父目录。  
因此当前环境不能证明“Collector 不能向保护区写入任何内容”。  
是否继续开发 Collector：仅在另案授权并先落地可验证权限边界后才值得继续；继续同 UID 路径复核补丁不构成严格隔离。

## 当前事实

- 运行身份：900game，uid 501，gid 20，属于 admin 组。
- macOS 26.5.2，SIP enabled。SIP 不保护用户数据目录。
- DataWarehouse、registry、index_members、Qlib cn_data、Forward 均为 owner 900game、mode 0755，当前用户可写。
- Qlib calendar 文件 mode 0644，当前用户可写。
- 保护区父目录同样由 uid 501 拥有且可写。同 UID 进程可以 rename 这些目录。
- DataWarehouse、Qlib、Forward、临时目录位于同一 APFS Data 卷。
- `/usr/bin/sandbox-exec` 存在。
- V5-01-05 已证明：capture 根在写入过程中被移入保护区后，检测前已有 32 字节落入移动后的目录。应用层检查不能作为严格隔离证明。
- Collector 业务写入目前走 IsolationGuard 的 capture 根；日历读取仍直接读 Qlib calendar。Guard 是同进程路径策略，不是操作系统强制访问控制。

## 方案 A：独立 UID + 权限隔离

macOS 支持为 Collector 建立独立运行身份。正式保护区可以由另一个身份拥有。  
若同时满足：

1. Collector UID 对保护区目录无写权限；
2. Collector UID 对保护区父目录无写权限，因而不能 rename / unlink 保护区目录项；
3. 保护区及其父目录不被 Collector 可写路径中的符号链接导入；
4. Collector 进程不能获得 admin/root，也不能改回权限；

则 Collector 对保护区的直接写文件、创建/删除目录项、移动保护区父目录，都可以被 DAC 拒绝。这是可证明属性，验收方式是以 Collector UID 对保护区执行 write/create/unlink/rename，必须得到 EACCES/EPERM，且事后指纹不变。

限制：

- 当前机器未处于该状态。
- 只改文件 mode、不改父目录权限，不能阻止同身份 rename。
- 若 Collector 仍以 admin 用户 900game 运行，它可以改权限，边界不成立。
- 不同 UID 攻击者若拥有父目录写权限，仍可移动 capture 或保护区。
- 方案 A 不自动解决 staging 半成品、恶意符号链接或提交原子性。
- 本评审未创建 UID，也未改权限，因此 A 的有效性尚未在本机实测。

必须区分的能力：

| 能力 | 仅改保护区文件 mode | 保护区 + 父目录均不对 Collector 可写 |
|---|---|---|
| 直接写文件 | 可拒绝 | 可拒绝 |
| 创建或删除目录项 | 可拒绝 | 可拒绝 |
| 移动保护区目录 | 不能证明拒绝 | 可拒绝 |
| 通过其他可写路径写入 | 不能证明拒绝 | 需同时消除可写别名和符号链接入口 |

## 方案 B：操作系统级进程隔离

可研究机制：

- `sandbox-exec` / Seatbelt：可按配置限制可写路径。
- App Sandbox：需要应用打包与 entitlement，当前 Collector 不是该形态。
- 独立进程身份：与方案 A 重叠。
- TCC / SIP：不覆盖当前用户数据仓库写入。

`sandbox-exec` 存在，不等于已经形成边界。它是已弃用接口；配置错误、未通过该入口启动、或子进程未继承策略时，限制失效。同 UID 下另一个未 sandbox 的进程仍可写保护区。系统重启后，只有每次启动都强制进入同一策略，隔离才继续有效。

因此方案 B 可以降低风险，但不能单独证明“Collector 无权写保护区”。可验证条件必须包括：实际启动命令、生效 profile、对保护区 write/rename 失败、绕过启动入口失败、重启后仍失败。本评审未安装 profile，故 B 未实测。

## 方案 C：Staging + 独立提交组件

Collector 只写独立 staging，对正式保护区无写权限。独立提交组件读取 staging，校验 schema、日期、SHA256、manifest、交易日一致性后，再写入正式存储。提交失败不覆盖已有数据。

该方案把“Collector 内部路径缺陷”与“正式数据被改写”分开。即使 Collector 被诱导写出坏文件，正式存储仍可由提交组件拒绝。  
但方案 C 单独不够：若 Collector 与提交组件、正式目录仍是同一 UID，Collector 仍可绕过 staging 直接写正式目录。staging 与正式目录必须位于不同权限边界。

提交组件需要：

- 只从固定 staging 根读取，不跟随符号链接；
- 拒绝 `..`、绝对路径和 staging 外真实路径；
- 校验内容哈希与 manifest；
- 在目标文件系统写临时文件后原子 rename；
- 目标已存在则拒绝覆盖；
- 磁盘满时失败并保持原正式数据不变；
- 自身只拥有正式目标的最小写权限，不拥有无关保护区写权限。

购买的历史 parquet 仍是 SSOT。提交组件即使未来获授权，也不得覆盖购买历史或改 Forward。本评审不授权实现提交组件。

## 三种方案比较

| 维度 | 方案 A | 方案 B | 方案 C |
|---|---|---|---|
| 保护区直接写入权限 | 权限正确时可证明拒绝 | 仅当强制 sandbox 且配置正确时降低风险 | 单独不能阻止同 UID 直写 |
| 同 UID 风险 | 当前同 UID 下不成立 | 同 UID 未 sandbox 进程仍可写 | 同 UID 下不成立 |
| 目录移动风险 | 父目录不可写时可证明拒绝 | 取决于 profile 是否禁止 rename | 不直接解决正式目录被移动 |
| 符号链接风险 | 需配合无跟随与真实路径边界 | 部分 profile 可限制 | 提交组件必须不跟随链接 |
| 进程崩溃安全性 | DAC 在崩溃后仍在 | 已退出进程不再受限；保护区权限不变才安全 | staging 可留半成品；正式库应不变 |
| 系统重启安全性 | 权限保持则可证明 | 必须每次强制重新进入 sandbox | 提交未完成则正式库应保持原样 |
| 原子提交 | 不提供 | 不提供 | 可由提交组件提供 |
| 实现复杂度 | 中，需独立身份与权限维护 | 中高，启动链必须强制 | 中高，需独立组件与校验 |
| 可测试性 | 高，可用权限失败与指纹证明 | 中，需验证强制启动与绕过 | 高，可测拒绝覆盖与半成品 |
| 安全边界可证明性 | 高，但是当前未落地 | 低到中，弃用接口且依赖启动强制 | 与 A 组合后高；单独不足 |

## 风险场景矩阵

| 场景 | A | B | C | 当前机器 |
|---|---|---|---|---|
| 同 UID 进程移动 capture_root | 不能阻止同 UID 移动自己的 staging；可阻止其移动保护区 | 可降低，不充分 | staging 被移动不等于正式库被写 | 可发生；V5 已观察到写入窗口 |
| 不同 UID 进程移动 capture_root | 若对方无父目录写权限则可拒绝 | 不自动阻止其他 UID | 同左 | 当前父目录对 owner 可写 |
| 根目录被替换 | 应用层仍需 fail-closed | 不替代权限边界 | Collector 只能损坏 staging | Guard 可检测，不能证明零写入 |
| 根目录变为符号链接 | 权限边界仍在则可阻止写保护区 | 部分可拦 | 提交组件必须拒绝链接 | Guard 可拒绝，OS 仍允许同 UID 替换 |
| 检查后移动 | 不能靠应用检查证明 | 不能靠应用检查证明 | 正式库无写权限才可证明未写入正式库 | NOT_PROVEN |
| 打开后移动 | 同上 | 同上 | 同上 | NOT_PROVEN |
| 写入过程中移动 | 同上；V5 已见 32 字节窗口写入 | 同上 | 窗口写入只应落在 staging | V5-01-05 已证实窗口写入 |
| 进程突然终止 | DAC 仍在 | 进程消失 | staging 可残留；正式库取决于是否已提交 | 未做进程级验证 |
| 系统重启 | 权限保持则边界仍在 | 需强制再进入 sandbox | 未提交则正式库不变 | 未验证 |
| staging 半成品 | 不处理 | 不处理 | 提交组件拒绝 | 当前无独立 staging 边界 |
| staging 路径穿越 | 不处理 | 部分 | 提交组件拒绝 | 未实现提交组件 |
| staging 恶意符号链接 | 不处理 | 部分 | 提交组件不跟随并拒绝 | 未实现提交组件 |
| 提交中磁盘满 | 不处理 | 不处理 | 失败且不覆盖正式数据 | 未实现提交组件 |

## 可证明、仅降低风险、仍无法证明

可在 A+C 落地后证明：

- Collector UID 对正式保护区 write/create/unlink/rename 失败；
- 保护区及父目录指纹在 Collector 运行后不变；
- 提交失败不覆盖已有正式文件。

只能降低风险：

- 同 UID 破坏 staging；
- sandbox 配置错误；
- 应用层 TOCTOU 检测。

仍然无法证明：

- admin/root 被用来改权限；
- 内核或文件系统缺陷；
- 提交组件自身缺陷；
- 当前尚未实施的权限边界。

## 最小可行隔离边界

1. Collector 使用独立非 admin UID。
2. 正式保护区及其父目录不授予该 UID 写权限。
3. Collector 只可写独立 staging。
4. 提交组件使用另一身份，只在校验通过后写入指定正式目标。
5. Collector 启动链不能切回 admin，也不能改保护区权限。
6. 验收必须包含以 Collector UID 对保护区的实际失败写操作，以及前后指纹不变。

应用层 Guard 可继续作为 staging 内卫生检查，但不得再作为正式保护区隔离的充分证明。

## 后续若实现，可能涉及的模块

本评审不修改这些模块。若后续另案授权实现，范围至少包括：运行身份与启动方式、保护区权限、staging 写入根、独立提交组件、提交校验与原子落盘、权限验收测试。不应再把工作收缩为继续给 IsolationGuard 增加路径检查。

## 是否值得继续开发

值得继续的前提是先建立可验证的操作系统权限边界，并把 Collector 排除在正式保护区写权限之外。  
在当前同 UID、保护区可写的环境中，继续 V6 式路径复核开发不能关闭 FIX-01。  
## 改后指纹对照

只读评审完成后复算保护区指纹。Collector 代码哈希与改前一致；V5 及其余冻结包哈希与改前一致。

- DataWarehouse：95226 files，e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
- Qlib cn_data：1037939 files，3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
- Forward：90 files，e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
- index_members.parquet：d0aadb278977b0139c60da8bb746b8fd692b7c576dd05d6b25413295d5f569b6
- Qlib calendar：e3e92e2aed82a82379450f97cb0c3aa607b4c7d54feee0e6c6313e74e3a78572，末日 2026-12-25
- DATA_CATALOG.md：ea7a85733d574e446f5b58aa7276db1d18fe7030a7c5f5d638c46d252ffcc323
- DATA_CATALOG.json：977b305b7a5ef7afc9337c170b4b17c64851c7a73ef8c174d106a9ac822cdfdd
- registry：datasets.json / unavailable.json / coverage_registry.json / source_registry.json / path_aliases.json 均与改前一致
- Collector 关键代码仍为 V5 完成后哈希：isolation_guard.py abf321f7e5200cd8d7f95c90b64c961191789da2bdfedb05aa669bfaea4b68bb；collector.py ca3233e26baf883a356eebc6c9bf391d33196300f637d3f6c1fcafa51be555cf

本包完成后停止。不自行升级为 V6 或 Runtime 授权。
