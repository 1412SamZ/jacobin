# 三车道评审协议

## 输入快照

综合者先给三条车道同一份只读证据包：观察单位、用户目标和红线、任务同质性、原始事实、当前方法版本、已知基线、权限边界。禁止某条车道补写原始事实或引用其他车道的结论。

## 车道输出

每条车道只返回以下字段，便于低 token 合并：

```yaml
lane: quality | efficiency | transfer
finding: "最重要的发现"
metric_delta: "数值、公式或 unknown"
counterexample_or_risk: "一个会让用户退回的情况"
proposal: "最小改进"
evidence: measured | source_fact | inference | unknown
confidence: low | medium | high
missing_evidence: ["会改变结论的缺口"]
```

## 综合规则

综合者按用户质量红线优先处理冲突，再按证据等级排序；多数票不能压过可复核反例。输出保留“共识 / 分歧 / 未决”，并把每个结论映射到来源或 `unknown`。

有多 Agent 时才称“并行”，并记录实际并发度、启动到回收的墙钟、排队/同步、失败重试和额外 token。没有多 Agent 时顺序执行三车道，输出中写明“模拟并行”，不得计算并行加速。
