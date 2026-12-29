# 真实网络请求次数为 0 的可复核证据

- 默认 `ALLOW_REAL_NETWORK=False`
- Fetcher 无 Fixture 时调用 `assert_network_allowed`，返回 `real network forbidden`
- 测试报告 `real_api_request_count=0`
- 测试报告 `new_data_fetch_count=0`
- 默认 Fetcher `real_request_count=0`
- 静态检查未发现 urllib / requests / http.client / aiohttp / httpx
- live Fetcher 未实现
- 本审查材料整理过程未请求官方接口
