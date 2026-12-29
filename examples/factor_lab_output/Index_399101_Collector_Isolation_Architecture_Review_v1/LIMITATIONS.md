# 限制

- 本包只读，未改权限，未创建 UID，未安装 sandbox，因此方案 A/B 未在本机实测生效。
- 当前观察只证明：现有身份对保护区可写，且同 UID 路径复核不能作为严格隔离证明。
- sandbox-exec 存在，但未验证任何 profile。
- PROCESS_LEVEL_RECOVERY 仍 NOT_VERIFIED。
- Clock reliability 仍 NOT_VERIFIED。
- 未授权 V6、Runtime、真实 API、Phase 4、Paper、Live。
- 改后指纹对照已完成：保护区、Collector 代码与冻结包均与改前一致。指纹不变只证明本轮只读评审未改保护区，不构成隔离证明。
