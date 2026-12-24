# 实验交接单

该单只描述如何验证方法改进，不授权本技能实施业务动作。执行者可以是用户或另一个有明确权限的 Agent。

```yaml
id: E-0001
method_id: M-0001
proposal_id: I-0001
objective: "要判断的唯一主要问题"
hypothesis: "候选版会让哪个指标如何变化"
baseline:
  version: "原方法版本"
  tasks: "同类任务定义、输入规模和难度"
  environment: "环境/生命周期/时间窗口"
candidate: "只改变的主要因素"
controls:
  quality_red_lines: ["不能退化的验收项"]
  confounders: ["需要固定或记录的混杂因素"]
measurement:
  metrics:
    - name: token_ratio
      formula: "T_baseline / T_candidate"
      unit: ratio
      boundary: "输入/输出/工具上下文是否计入"
      target: ">= 10 or unknown"
    - name: conclusion_speedup
      formula: "W_baseline / W_candidate"
      unit: ratio
      boundary: "首个可用结论和最终交付分别计时"
      target: ">= 10 or unknown"
  sample: "n、配对/随机方式、冷/热/异常场景"
  resource: "CPU/内存/API/人工分钟等，注明唯一归属"
acceptance:
  accept: "质量红线全过且预设指标达标"
  reject: "任一红线失败或候选不优于基线"
  continue: "数据不足、混杂未解或只测到局部路径"
rollback: "关闭候选并恢复 baseline version"
evidence_to_return: ["原始计数、汇总统计、失败样本、环境和日志引用"]
status: proposed # proposed | running | returned | accepted | rejected
```

若没有可执行的环境、授权或基线，交接单保持 `proposed`，不能伪造 `running` 或 `accepted`。
