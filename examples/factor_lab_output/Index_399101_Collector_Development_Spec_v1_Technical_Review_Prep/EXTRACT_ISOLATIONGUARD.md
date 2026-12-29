# IsolationGuard 规格原文提取

## 1. 所有文件写入入口及路径检查覆盖范围

来源：`DEVELOPMENT_SPEC.md` 第 2 节模块表

```text
| Guard | 阻止写 Registry/Qlib/Forward/购买仓 | 任何旁路写入 |
```

来源：`DEVELOPMENT_SPEC.md` 第 6 节

```text
未来若授权开发，输出根目录必须独立于：

- 购买仓 / 已迁移 `index_members`
- Registry
- Qlib bin
- Forward
```

来源：`DEVELOPMENT_SPEC.md` 第 12 节

```text
## 12. 隔离保护

开发实现不得：

- 写 Registry
- 改 `index_members.parquet`
- 改 Qlib bin 或日历
- 改 Forward
- 改已冻结研究包
- 把采集目录注册成 PRIMARY / PIT 数据集
```

来源：`MODULE_INTERFACES.md` IsolationGuard

```text
## IsolationGuard

- 任何写路径若落在 Registry、Qlib、index_members、Forward、已冻结研究包，必须拒绝
```

来源：`DATA_SAFETY.md`

```text
## 保护区

以下位置对采集器为只读或不可访问：

- DataWarehouse Registry
- 已迁移 `index_members` 及购买仓原件
- Qlib bin 与交易日历
- Forward journal / meta
- 已冻结研究包

## 采集证据区

仅允许写入独立 capture 根目录。
写前检查：

1. 路径必须位于 capture 根下
2. 目标文件不得已存在
3. 写入后立即计算并保存 SHA256
4. 复核失败则该次不得记成功
```

来源：`ARCHITECTURE.md`

```text
GUARD[Isolation Guard] -.-> REG[Registry]
GUARD -.-> QLIB[Qlib bin/calendar]
GUARD -.-> MEM[index_members]
GUARD -.-> FWD[Forward]

架构原则：采集器只写自己的 append-only 证据目录。Guard 对 Registry、Qlib、购买仓成分和 Forward 只读或不访问。
```

开发规格未给出：

- 全部写入口清单（raw / parsed / manifest / logs / state / review / audit export）是否都必须经过 Guard
- capture 根目录的最终落点
- Guard 是独立函数还是每个 Writer 内检查

## 2. 路径穿越、符号链接、覆盖旧文件

开发规格已写：

- 路径必须位于 capture 根下
- 目标文件不得已存在
- 禁止覆盖已有文件
- 路径越界：当日失败并告警

开发规格未写明：

- `..` 路径穿越的规范化方法
- 符号链接指向保护区时是否解析真实路径
- 相对路径与绝对路径混用
- 大小写不敏感文件系统上的路径比较

因此：路径必须位于 capture 根下，这一原则已写；穿越和符号链接的具体防护未写。

## 3. Registry、index_members、Qlib bin、Forward、冻结研究包保护

已写保护对象：

| 对象 | Development Spec | DATA_SAFETY | MODULE_INTERFACES |
|---|---|---|---|
| Registry | 第 2/6/12 节 | 有 | 有 |
| index_members / 购买仓 | 第 2/6/12 节 | 有，含购买仓原件 | 有 |
| Qlib bin | 第 6/12 节；第 2 节写 Qlib | 有，含日历 | 写 Qlib，未单列日历 |
| Forward | 第 2/6/12 节 | 有 | 有 |
| 已冻结研究包 | 第 12 节 | 有 | 有 |
| Qlib 日历 | 第 12 节 | 有 | IsolationGuard 条未单列日历 |

`TEST_PLAN.md` T13 只覆盖写 Registry 路径：

```text
| T13 | 单元 | IsolationGuard 写 Registry 路径 | 拒绝 |
```

未单列 Qlib、index_members、Forward、冻结研究包、日历的拒绝测试。

## 4. 越权写入时的阻断和日志

开发规格已写：

- Guard 必须拒绝保护区写入
- 路径越界：当日失败并告警
- 告警不授权补数
- 日志分文件：scheduler / capture / alert

开发规格未写明：

- 越权写入记入哪一份日志
- 拒绝事件的字段
- 越权后是当日失败还是立即 STOPPED / PAUSED

来源：`RISK_MATRIX.md`

```text
| 误写仓库 | 路径越界 | Guard 拒绝 | 写入 Registry 或 index_members |
```

## 5. 对应测试

| 审查点 | 开发规格测试 | 执行状态 |
|---|---|---|
| 写 Registry 路径拒绝 | T13 | 未执行 |
| 写 Qlib 路径拒绝 | 无 | 未覆盖 |
| 写 index_members 路径拒绝 | 无 | 未覆盖 |
| 写 Forward 路径拒绝 | 无 | 未覆盖 |
| 写冻结研究包拒绝 | 无 | 未覆盖 |
| 路径穿越 | 无 | 未覆盖 |
| 符号链接逃逸 | 无 | 未覆盖 |
| 覆盖旧文件 | T08（raw 已存在） | 未执行 |
| 越权日志字段 | 无 | 未覆盖 |
