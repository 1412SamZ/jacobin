# Android Display Review Checklist

这份表用于需要深入审查时，不要求每次逐项机械输出。只选择与当前代码路径相关的项，并把结论绑定到证据。

## 模式判定记录

```text
mode: quick_pr | complete | performance_memory
follow_up: regression (changed_path | full | functional+resource)
phase_evidence: explicit | evidence-backed | inferred
assumptions: ...
```

判定顺序是：用户明确模式/阶段 > PR/分支/历史 Review 和测量证据 > 代码仓库线索 > 推断。用户明确指定模式时不被自动路由覆盖，但仍追加必要的回归 Review；开发中的多 Agent/高频变更优先快速 PR；冻结功能准备发版优先完整 Review；完整 Review 和代码优化已完成但缺运行时数据时追加性能/内存专项。任何修复、重构、性能优化或合并之后都追加回归 Review。没有基线时只能报告 `regression baseline unavailable`。

## 状态组合适用性

先评估状态是否能由当前产品、配置和调用链到达，再决定是否深入。每个轴记录 `applicable`、`not_applicable` 或 `unknown` 及依据；不要把不支持的特性当成缺陷，也不要把证据不足写成“不适用”。优先做会改变生命周期、所有权、同步或格式的可达交叉组合，通常用有依据的 pairwise 覆盖，避免无意义的全笛卡尔积。

| 状态轴 | 典型取值 | 适用性证据 |
| --- | --- | --- |
| Surface 生命周期 | create / destroy / recreate / disconnected | API 调用、listener、配置和实际调用链 |
| 电源/会话 | active / suspend / resume / user switch / service restart | power/session 回调、服务依赖和状态机 |
| 几何/拓扑 | fixed / rotation / resolution change / multi-display / hotplug | display 配置、feature flag、设备能力和分屏调用 |
| 格式/色彩 | supported format / unsupported / HDR / colorspace change | capability 查询、协商代码、回退分支 |
| 资源/同步 | acquire success/fail / fence signaled/error/timeout / buffer queue full | 返回值、超时策略、队列上限和错误路径 |
| 服务/设备 | GPU/HWC alive / death / reset / allocation failure | death recipient、重连、错误码和恢复路径 |
| 并发 | normal order / re-entry / concurrent destroy / duplicate init | 线程入口、锁、回调、取消和幂等保证 |

状态不适用时保留依据；状态未知时列入剩余风险，并降低结论置信度。只有代码路径同时能到达两个状态时，才检查它们的交互；例如项目明确只有单显示屏时，不虚构多显示屏互斥 bug，但若配置能力尚未证明则不能直接排除。

## 对象 inventory 模板

只记录领域对象和系统资源，不罗列普通局部变量：

```text
object: <name>
class: data/pixel | memory/ownership | display | sync | GPU | IPC/service | thread/callback/state
owner: <who releases or invalidates it>
lifetime: <create -> use -> stop/destroy>
thread_affinity: <thread/queue/context>
sync_contract: <lock/fence/atomic/happens-before>
failure_policy: <return/retry/fallback/abort>
resource_budget: <bound or unknown>
```

owner、生命周期或线程亲和性未知是审查缺口；不要把 RAII、引用计数或智能指针本身当成证据。

## 术语速查

| 现象/根因 | 专业术语 | 典型证据 |
| --- | --- | --- |
| 访问已释放对象 | Use-after-free（UAF）/悬空指针 | 释放与异步回调、线程访问之间无同步或所有权保证 |
| 访问数组/缓冲区边界外 | Out-of-bounds（OOB）/越界访问 | 长度来自不可信输入、整数截断或 `index >= size` |
| 语言规则不保证的执行 | Undefined Behavior（UB）/未定义行为 | 无效转换、signed overflow、失效迭代器、竞态读写 |
| 多线程无同步冲突 | Data race/数据竞争 | 至少一个写操作，且两个线程无 happens-before |
| 互相等待锁或条件 | Deadlock/死锁 | 锁顺序环、回调持锁重入、停止线程时等待自身 |
| 进程异常退出可能性 | Crash risk/崩溃风险 | 能连接到 UB、信号、abort、OOM 或服务端死亡的触发路径 |
| 未释放系统/图形资源 | Resource leak/资源泄漏 | FD、buffer、fence、EGL/Vk 对象、引用或线程在失败/退出路径遗留 |

“崩溃风险”是审查结论的上层分类，不要用它替代具体根因。一个空指针解引用通常是崩溃风险；一个竞态只有在能说明其如何造成 UAF、非法状态或服务退出时才升级为阻断项。

## 代码路径检查

### 生命周期和状态

- 创建、配置、使用、暂停、重连、销毁是否形成闭环？重复调用和失败重试是否幂等？
- 屏幕断开、Surface 重建、分辨率/方向变化、休眠唤醒、用户切换和服务重启期间，旧 buffer、fence、listener、线程和上下文是否仍可能回调？
- 所有异步任务是否有取消/失效 token，析构是否先阻止新任务再等待旧任务退出？

### Buffer、Fence、GPU 和 HAL

- `acquire`/`release` 是否严格配对，异常和 early return 是否同样释放？
- fence 等待是否可能无限阻塞或发生错误 fd；等待发生在哪个线程；是否把 producer/consumer 的同步语义错误地改成 busy wait？
- EGL/Vulkan/Skia 对象是否只在所属 context/queue/thread 使用；swap/present、格式、色彩空间、HDR 元数据和 usage flags 是否一致？
- HWC/Composer/GPU 失败是否有明确回退、重试上限和用户可见结果，而不是继续使用无效句柄？

### JNI、Binder、线程

- `JNIEnv*` 是否从当前线程取得；local reference 是否在循环中清理；native 异常返回前是否检查并清除/传播？
- Binder 调用是否可能阻塞、远端死亡或跨版本缺字段；渲染关键路径是否被 IPC 拖住？
- 锁是否跨越回调、Binder、fence wait 或图形 API；原子变量是否有与状态机匹配的内存序？

## 性能/内存证据模板

```text
工作负载：分辨率/刷新率/图层数/格式/动画场景
环境：设备、Android build、CPU/GPU 状态、冷/热状态
基线：p50 / p95 / p99 frame time，jank，CPU/GPU，alloc，native heap，GPU buffer，FD
改动后：同一口径的上述指标
结论：改善或退化的绝对值、倍数、置信边界；未测项目写 unknown
```

可按可用性选择：Perfetto（调度、Binder、SurfaceFlinger、GPU/fence trace）、`simpleperf`（CPU 热点）、`dumpsys gfxinfo`（帧统计）、SurfaceFlinger latency/trace、`heapprofd`/native heap profiler、ASan/HWASan/UBSan/TSan/LSan。工具结果只能证明其覆盖到的路径，不能外推到未测场景。

## 功能红线反例

- 用单例或全局缓存消除分配，却让多显示屏互相覆盖状态：代码更短但功能不完整。
- 删除 fence wait 以降低帧时延，却把未完成的 buffer 提交给 consumer：性能指标可能变好，画面和稳定性已失效。
- 把失败返回改成默认黑帧以减少分支，却隐藏服务死亡或格式不支持：应报行为改变/阻断，而不是优化。
- 把多个状态压成布尔值或宏以追求“1/10 代码”，导致恢复、重入和销毁路径无法区分：不接受。
