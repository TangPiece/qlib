【Cursor 执行完成回传】Index_399101_Collector_Isolation_Architecture_Review_v1

状态：ISOLATION_ARCHITECTURE_REVIEW_SUBMITTED_PENDING_INDEPENDENT_REVIEW
授权级别：READ_ONLY_ARCHITECTURE_REVIEW_ONLY
Collector 代码修改：否
V5 修改：否
V6 创建：否
权限/所有权修改：否
新 UID 创建：否
sandbox 安装：否
新增测试运行：否
Collector_Runtime：NOT_AUTHORIZED
真实 API 请求：0
新数据采集：0
Scheduler_Installed：FALSE
Paper=NO
Live=NO
Phase 4：NOT_AUTHORIZED
Forward：UNTOUCHED
399101 日频 PIT：FAIL
历史口径：MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT
V5 审查结论保持：FIX-01 REVISE；FIX-02 PASS_WITH_LIMITATIONS；FIX-03 PASS_WITH_LIMITATIONS；本地开发验收 REVISE；隔离 NOT_PROVEN

本机只读事实：
- macOS 26.5.2，SIP enabled
- 当前身份 uid 501，用户属于 admin 组
- DataWarehouse、registry、index_members、Qlib cn_data、Forward 均为 owner uid 501、mode 0755，当前用户可写
- 上述目录的父目录同样由 uid 501 拥有且可写
- Qlib calendar 文件当前用户可写
- sandbox-exec 存在
- Collector 源码哈希与 V5 完成后一致：isolation_guard.py abf321f7e5200cd8d7f95c90b64c961191789da2bdfedb05aa669bfaea4b68bb；collector.py ca3233e26baf883a356eebc6c9bf391d33196300f637d3f6c1fcafa51be555cf
- V5-01-05 既有事实：写入窗口内检测前已写入 32 字节

方案结论：
- 方案 A：独立 UID 且保护区及其父目录对 Collector 不可写时，直接写、建删目录项、移动保护区目录可被 DAC 拒绝。当前机器不是该状态。只改文件 mode、不改父目录权限，不能阻止 rename。Collector 若仍以 admin 用户运行，边界不成立。本轮未实测权限失败。
- 方案 B：sandbox-exec 可配置限制可写路径，但是已弃用接口；未强制每次启动进入策略、或同 UID 另有未 sandbox 进程时，不能证明隔离。本轮未安装 profile。
- 方案 C：Collector 只写 staging、独立提交组件校验后写入正式存储，可把 Collector 缺陷与正式数据改写分开。若仍同 UID，Collector 仍可绕过 staging 直写正式目录。C 必须与不同权限边界结合。
- 推荐：C + A。B 只能作为可选加固，不能单独构成充分证明。
- 当前环境不能证明 Collector 不能向保护区写入任何内容。
- 继续同 UID 路径复核补丁不能关闭 FIX-01。是否继续开发 Collector，取决于是否另案授权并先落地可验证权限边界。

可在 A+C 落地后证明：Collector UID 对保护区 write/create/unlink/rename 失败，且前后指纹不变。
仍无法仅靠应用层检查证明：检查后移动、打开后移动、写入过程中移动时的零写入。

改后指纹对照（与改前及既有基线一致）：
- DataWarehouse 95226 files，e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
- Qlib cn_data 1037939 files，3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
- Forward 90 files，e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
- index_members.parquet d0aadb278977b0139c60da8bb746b8fd692b7c576dd05d6b25413295d5f569b6
- Qlib calendar e3e92e2aed82a82379450f97cb0c3aa607b4c7d54feee0e6c6313e74e3a78572，末日 2026-12-25
- registry 五文件、DATA_CATALOG.md / DATA_CATALOG.json 与改前一致
- Collector 代码哈希与改前一致；V5 及其余冻结包哈希与改前一致
本包完成后停止。
