# 保护区指纹说明

本只读包现场复核了 Registry 五文件、index_members、DATA_CATALOG、Qlib calendar、Forward 90 文件树、原 T01–T28 报告，以及冻结研究包文件哈希。结果与 Targeted Fix v3 完成后指纹一致。

DataWarehouse 全树与 Qlib cn_data 全树本只读包未重算，沿用 Targeted Fix v3 完成后指纹：

- DataWarehouse：95226 文件，e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
- Qlib cn_data：1037939 文件，3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b

本包未改源码、未改测试、未重跑测试、未请求真实 API、未采集新数据。
