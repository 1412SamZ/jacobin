# 方法库生命周期与目录约定

## 推荐目录

只有用户授权持久化时才创建或使用此目录；已有目录的命名优先于本约定。

```text
.methodology/
├── index.yaml                 # ID、标题、触发、适用范围、状态、最新版本
├── methods/M-*.yaml           # 方法卡；历史版本不覆盖
├── changes/I-*.yaml           # 改进提案、证据和决定
├── experiments/E-*.yaml       # 实验交接和回收结果
└── retired/                   # 失效卡片与退休原因
```

## 记录事件

跨任务发现重复模式时，先追加一个轻量观察事件，再修改方法卡：

```yaml
event_id: O-0001
task_ref: "任务或会话引用"
source_ref: "日志/产物/用户描述的可回查位置"
observed_at: YYYY-MM-DD
unit: "明确的问题单位"
facts: ["原始可核对事实"]
candidate_method_ids: ["M-0001"]
evidence_level: source_fact # measured | source_fact | inference | unknown
privacy: "不复制秘密；必要时只存摘录或哈希"
```

`index.yaml` 只保留检索所需字段；正文中的指标、反例和实验链接回到对应文件。复用旧方法时记录 `used_version` 和当前任务，方便发现迁移失败。

## 状态和版本门槛

- `observed`：只有事实，还没有稳定规则。
- `candidate`：有触发、步骤和输出，但证据不足以证明迁移性或收益。
- `needs_measurement`：已知道缺什么实验或基线，等待交接结果。
- `validated`：满足用户验收，证据可回查，有适用边界和回退方式。
- `retired`：失效、越界、被替代或维护成本超过收益；保留原因和最后版本。

一次成功不能直接进入 `validated`。方法卡升级时追加新版本和改进日志；拒绝的提案也保留，避免下次重复走同一条死路。
