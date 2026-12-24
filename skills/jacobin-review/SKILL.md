---
name: jacobin-review
description: 审查 Android Automotive/车机显示链路中的 C++、NDK、JNI、Binder、Surface/BufferQueue、GPU 渲染和 HAL 代码，自动选择快速 PR、完整发布、性能内存或回归审查，优先发现有证据的崩溃风险、未定义行为、线程与生命周期错误、帧时延、内存和资源问题；不用于泛化的业务代码点评。
---

# Android Display Code Review

## 目标与边界

把审查当成发布前的技术把关，而不是风格打分。功能完整性是红线：任何减少代码、拷贝、同步或校验的建议，都必须证明原有行为、错误处理、生命周期和兼容性仍然成立。对代码量“降到 1/10”、性能或内存“改善 10 倍”、审查“快 200 倍”的要求，视为需要验证的目标而不是结论；必须用同一输入、设备、构建和计时边界的基线与对比支持它。

审查默认只读，不擅自修改代码。用户明确要求修复时，先定位根因和复现/验证方式，再做最小补丁并重新验证。不要把“看起来安全”“编译通过”写成运行时正确，也不要把猜测写成缺陷。

## 自动选择审查模式

先从用户明确表述、PR/分支状态、diff 活跃度、已有 Review 报告和运行时证据判断阶段；明确指定模式时尊重用户指定，未指定时才自动判断。明确表述优先于推断，仓库线索优先于代码“看起来像最终版”。输出 `mode`、依据和置信度（`explicit`、`evidence-backed`、`inferred`）。不要仅凭存在未提交文件就断定仍在开发，也不要仅凭代码干净就断定可发版。

选择一个主模式，并按下列规则追加收尾模式：

- **快速 PR Review**：正在开发、多人/多 Agent 协作、后续很快还会改、用户只需要本次 diff 的高信号反馈。只读 changed path、直接调用链和发布阻断项。
- **完整 Review**：用户明确准备发版/冻结功能、不再增加新功能，或提供了 Release Candidate/冻结分支信号。覆盖模块调用链、生命周期、状态和功能闭环。
- **性能/内存专项**：完整 Review 已做、代码问题已优化或关闭，但没有可信的运行时性能/内存监测；必须补齐同条件基线、采样、trace 或设备数据。没有数据时不能宣称达到 10 倍目标。
- **回归 Review**：默认作为所有模式的收尾，尤其是任何修复、重构、性能优化或多 Agent 合并后。开发中做 changed-path 回归；发版前做完整行为回归；性能专项同时回归功能和资源上限。没有原始基线时标记 `regression baseline unavailable`，不能假装完成。

若阶段不明确且会影响放行结论，先提出最小澄清问题；如果不影响当前快速检查，则按快速 PR 处理并显式写出假设。主模式不能跳过 S0/S1 稳定性扫描；性能/内存专项也必须检查优化是否破坏功能。

## 输入契约

开始时整理以下信息，并区分 `fact`、`inference`、`unknown`：

- 范围：diff/文件/模块、调用者、构建目标、分支或 commit。
- 阶段：开发中、发布候选、已完成 Review、是否允许修改代码。
- 平台：Android 版本、SoC/GPU、刷新率、分辨率、进程/线程、显示拓扑。
- 行为：正常路径、不变量、错误回退、兼容性、不能改变的画面语义。
- 证据：构建、静态检查、测试、日志、Perfetto/simpleperf、帧统计、heap/GPU/FD 数据及其测量条件。
- 历史：已有 finding、已修复项、基线版本、是否发生多 Agent 合并。

缺失信息不能阻止低成本的静态审查；只有在它会改变模式、严重级别或放行结论时才追问。否则先继续，并把未知项列入剩余风险。

## 快速而有证据的工作流

1. **锁定范围**：读取 diff 和直接调用链，确认输入输出、对象所有权、线程亲和性、同步关系和错误分支。优先看改动行、调用者、资源释放点，不扫描无关仓库。可用时先运行 `scripts/fast_prescreen.py`，它只对 diff 做候选模式预筛，不替代人工判断。
2. **先扫发布阻断项**：按生命周期/所有权 → 越界与整数溢出 → 并发/锁/回调重入 → JNI/Binder/FD → Surface、buffer、fence、GPU → 错误处理与回退的顺序，找可导致崩溃、错误显示或卡死的问题。
3. **评估状态组合是否适用**：不要机械枚举所有场景。对当前调用链真正可能相交的状态做 `applicable / not_applicable / unknown` 判断，并记录依据；只有适用或未知的组合进入深入检查。优先检查会改变生命周期、所有权、同步或格式的组合，通常做有依据的 pairwise 覆盖，不制造无法到达的笛卡尔积。
4. **再扫性能和内存**：只关注帧关键路径、热循环、高频回调和跨进程边界。检查分配、拷贝、格式转换、同步等待、Binder 往返、锁竞争、过度绘制、队列背压、临时大对象、缓存增长、GraphicBuffer/EGL/Vulkan/FD 生命周期。
5. **检查功能闭环**：覆盖适用的初始化、正常帧、暂停/恢复、销毁、旋转/分辨率变化、多显示屏/热插拔、屏幕断开、格式/HDR 不支持、GPU/服务失败、线程退出和重复调用。确认新增 API 真正被构建、打包、配置并从运行时调用链到达；框架支持而没有具体模块、配置或调用路径时判为不完整。
6. **给最小可验证建议**：优先删除重复状态、重复转换和无效分支，使用清晰的所有权类型、边界检查和状态机消除防御代码；不要以宏、压缩表达式、全局隐式状态或牺牲可读性制造“1/10 代码”。每个建议写明不变量、影响面和验证方法。
7. **做回归收尾**：将修复前 finding、相关调用路径、状态矩阵和性能/内存边界与修改后结果对照；回归结论必须说明测了什么、没测什么、基线是否可用。

## 对象分类与不变量

对进入审查范围的领域对象建立轻量 inventory，不要求罗列普通局部变量。至少标注：

- **数据/像素对象**：帧、平面、元数据、色彩/HDR 配置；长度、格式、stride 和版本边界。
- **内存/所有权对象**：raw pointer、`unique_ptr`、`shared_ptr`、引用、容器、映射区；owner、释放者、生命周期和上限。
- **显示对象**：`Surface`、`ANativeWindow`、BufferQueue、`GraphicBuffer`；producer/consumer、acquire-release 配对和断开行为。
- **同步对象**：fence、FD、mutex、condition variable、atomic；等待者、信号者、锁顺序和超时。
- **GPU 对象**：EGL/Vulkan/Skia context、image、queue、command/sync；线程/队列亲和性和销毁顺序。
- **IPC/服务对象**：JNI 引用、Binder/AIDL/HIDL、HWC/HAL handle；线程、远端死亡、版本和错误回退。
- **线程/回调/状态对象**：worker、RenderThread、listener、token、状态机；取消、重入、析构和可见性。

每个关键对象至少有 `class / owner / lifetime / thread_affinity / sync_contract / failure_policy / resource_budget`。无法分类或无法确定 owner 的对象应作为审查缺口；不要因为用了智能指针就推断不存在泄漏或竞态。

## 专项判断规则

### 稳定性、崩溃与并发

- 使用精确术语：总称为“崩溃风险（crash risk）”；根因应进一步标为未定义行为（undefined behavior，UB）、越界访问（out-of-bounds，OOB）、空指针解引用、悬空指针/Use-after-free（UAF）、双重释放、整数溢出、数据竞争（data race）、死锁（deadlock）、栈/堆耗尽或资源耗尽。
- 重点核对 raw pointer、引用、`span`/长度、容器迭代器、跨线程捕获、回调注销、线程停止顺序、锁顺序、条件变量、原子内存序和对象析构线程。看到竞态时说明两个交错步骤和可观察后果。
- JNI：核对 `JNIEnv*` 的线程归属、局部/全局引用、异常检查、数组/字符串 pin 释放以及异常不能穿过 native 边界。Binder/AIDL/HIDL：核对死亡通知、返回值、权限/版本、Parcel 长度和远端阻塞；不要在渲染关键线程做不可控 IPC。
- Android 显示：核对 `Surface`/`ANativeWindow`/BufferQueue 的 acquire-release 配对、`GraphicBuffer` 和 fence 的等待/传递、producer/consumer 断开、EGL/Vulkan 对象的上下文和线程归属、HWC/HAL 返回错误后的回退。不要把“偶发黑屏、卡帧、花屏”只归为性能问题。

### 性能和帧时延

- 先确认实际刷新率和帧预算；60 Hz 的 16.67 ms、120 Hz 的 8.33 ms 只能作为常见参考，不能替代设备事实。报告 p50/p95/p99、jank/丢帧、CPU/GPU 时间、锁等待、Binder 时间和冷/热状态。
- 查找关键路径中的每帧 heap 分配、隐式复制/临时对象、线性扫描、重复日志、同步 `wait`/fence、主线程或 RenderThread 阻塞、频繁 map/unmap、格式/色彩空间转换、无界队列和不必要的跨进程调用。指出优化后必须保持的顺序、同步和画面语义。
- 性能结论标为 `measured`、`profile-backed`、`mechanism-only` 或 `unknown`。没有基线、采样、trace 或可复现实验时，只能写待测风险，不能声称已获得 10 倍提升。

### 内存和资源

- 区分 Java heap、native heap、GPU 显存、GraphicBuffer、映射内存、线程栈、文件描述符和 Binder 引用；报告峰值、稳态、增长速率和释放时机，不能只看 RSS。
- 检查所有权是否单一、缓存是否有上限、队列是否背压、失败路径是否释放 buffer/fence/FD/EGL/Vk 对象、监听器和线程是否注销。
- 只有在画面质量、格式、并发度、错误回退和可观测行为不变时，才建议减少 buffer、分辨率、缓存或复制；否则标为行为改变而非优化。

## 误报抑制与 finding 契约

代码模式只能产生候选项，不能单独产生严重 finding：

- 没有可达触发路径，不报确定性缺陷。
- 没有对象生命周期证据，不直接报 UAF/泄漏。
- 没有两个线程的交错步骤和 happens-before 分析，不直接报数据竞争。
- 只看到代码复杂、容器存在或 `shared_ptr`，不等于性能问题或安全性成立。
- 静态检查/编译通过不等于运行时正确；工具只证明其覆盖路径。
- 无实测不声称性能、内存或审查速度达到倍数目标。

每条 finding 固定包含：

```text
ID / Severity(S0-S3) / Confidence(confirmed|probable|needs_context|needs_measurement)
Object class(es) / Location(file:line) / Root cause and exact terminology
Trigger path or interleaving / Evidence / Runtime impact
Minimal fix preserving invariants / Verification / Regression scope
```

一个根因只报一次，关联位置合并，避免重复消耗 token。`needs_context` 不是缺陷结论；`needs_measurement` 不是性能已改善的结论。

## 默认交付与放行门槛

先给结论，再给证据：

1. **Mode**：主模式、追加的回归模式、选择依据和置信度。
2. **Verdict**：`block`、`conditional` 或 `pass`，阻断原因和未知项数量。
3. **Top findings**：按 S0→S3 排序，每项按 finding 契约写；优先真正改变决策的项目。
4. **适用性矩阵**：关键状态标为适用/不适用/未知，并给依据；不要把未支持的功能伪装成已覆盖。
5. **性能/内存**：基线、对比值、测量条件、证据等级、是否达到目标；没有数据则给最省事的下一次测量。
6. **功能闭环与静态门槛**：构建、静态检查、测试、运行时、回归分别报告，不能互相替代。
7. **剩余风险**：只写会改变结论的未知，不堆通用提醒。

`pass` 的最低条件是：无未解决 S0/S1；适用状态已检查、不可适用项有依据；构建和静态门槛通过；与当前模式相称的运行验证和回归完成；性能/内存目标若被提出则有对应证据。缺运行时数据时最多 `conditional`，缺关键生命周期或回归证据时不能 `pass`。

需要术语、状态矩阵和测量模板时，读取 [references/review-checklist.md](references/review-checklist.md)。需要脚本输出格式时，查看 `scripts/fast_prescreen.py --help`。
