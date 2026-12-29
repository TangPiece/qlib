# Phase 1 Dependency Map v1

```text
Protocol Freeze (this package)
  ├─ Phase 1A  Market Direction     可独立申请
  ├─ Phase 1D  Stock Direction      可独立申请，可与 1A 并行
  ├─ Phase 1B  Breadth Incremental  依赖固定市场基线 + 合格广度数据
  └─ Phase 1C  Turning Point        依赖 v2 标签 + 独立泄漏审查
```

1A 失败不阻断 1D。  
四条线先独立证明，再研究组合增量。
