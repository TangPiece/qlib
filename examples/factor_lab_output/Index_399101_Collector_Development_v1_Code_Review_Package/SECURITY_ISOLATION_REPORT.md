# 安全隔离测试报告

授权范围：LOCAL_DEVELOPMENT_AND_FIXTURE_TEST_ONLY。  
真实接口请求次数：0。  
新数据抓取次数：0。

## 网络隔离

- 默认 `ALLOW_REAL_NETWORK=False`
- 无 Fixture 适配器时，Fetcher 返回 `real network forbidden`
- 默认 Fetcher `real_request_count=0`
- 静态检查未发现 urllib / requests / http.client / aiohttp / httpx 导入

## 路径隔离

| 用例 | 结果 |
|---|---|
| T13 写 Registry | PASS，Guard 拒绝并记录越权事件 |
| T25 `..` 穿越与符号链接指向保护区 | PASS |
| T26 Qlib bin / 日历 / index_members / 购买仓 / Forward / 冻结研究包 | PASS，全部拒绝 |

保护区前后指纹一致：Registry、index_members、Qlib 日历、Forward 均未变化。

## 不可覆盖

| 用例 | 结果 |
|---|---|
| T08 目标 raw 已存在 | PASS，旧文件哈希不变 |
| T15 人工复核只追加 | PASS，raw 哈希不变 |
| T20 同日不同名单 | PASS，两份 raw 均保留，decision=DUPLICATE |

## 限制

本报告只证明本地固定样例与隔离测试。  
不等于真实采集、试运行或 PIT 资格。
