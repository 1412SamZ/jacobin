---
name: jacobin-connectivity-review
description: 审查多设备互联代码（LAN/USB/mDNS/TLS/伴生桥接/BLE/WebSocket/MQTT 等）的连接速度、断链恢复、状态收敛、平台硬边界与信任面，按架构按需加载 references/ 沉淀；非互联代码返回 not_applicable。
---

# Connectivity & Multi-Device Review

定位：Jacobin 可选领域包（`packs/connectivity/`）。只管跨设备通信链路的代码质量、架构选型与实测坑沉淀；不替代核心 `jacobin-scope` / `jacobin-acceptance` / `jacobin-defect`。

- **默认只读**：不擅自改代码；非多设备/网络通信任务直接输出 `not_applicable` 并停止。
- **不虚标倍数**：禁止无同口径基线宣称“提速 10×”“断链降 100×”。涉及物理或 OS 边界（如 iOS 后台挂起、无公网穿透）必须直说。
- **证据分层**：严格区分 `artifact_verified` / `runtime_verified` / `user_verified`，缺失运行证据标 `unknown`。

## 1. 选型速查（何时读哪篇 reference）

| 拓扑 | 适用场景 | 按需加载 |
| --- | --- | --- |
| 同网直连（LAN / USB / mDNS + TLS 固定） | 电脑 ↔ 手机/平板局域网或有线低延迟同步 | [lan-usb-tls.md](references/lan-usb-tls.md) |
| 手机 ↔ 伴生穿戴（WatchConnectivity 等） | 穿戴端零密钥、依赖手机中继、强省电 | [lan-usb-tls.md](references/lan-usb-tls.md)（伴生桥接小节） |
| 异地组网 / 自建中继 / BLE / WS / MQTT | 暂未沉淀实测参考；实战验证后按同 4 段格式新增 `references/<协议>.md` | 暂无（避免未验证内容充数） |

## 2. 六维审查清单（缺实测即标 `unknown`）

1. **协议与状态收敛**：按 `\n`/帧边界缓冲；乱序、重复、重启复用 `session_id` 时是否单调收敛、不静默丢帧冻结。
2. **分路径建连时延**：拆开测 **健康单路** vs **死主故障切换** vs **冷启动恢复**（禁混成一个均值），每项记 `n` 与中位数/P95。
3. **生命周期与资源清理**：多路径竞速败者是否立即取消；半开僵尸连接有无应用层心跳/超时探活；网络切换有无路径监听；收包缓冲有无上限；发送失败是否回报。
4. **平台硬边界合规**：跨线程回调隔离（如 Swift 6 `@MainActor`）；无头服务不触发系统权限/钥匙串弹窗；前后台切换策略匹配平台与产品约束（如移动端无后台保活授权时暂停长连接并保留缓存）；不滥用无关权限保活。
5. **信任面最小化**：动态发现（mDNS/Bonjour）仍走强身份校验（如证书 SHA-256 固定）；按最小权限管理凭证（纯中继端默认不持有上游服务凭证，本地认证密钥按协议最小化）；日志与抓包零敏感字段。
6. **故障可测与可观测**：能否自动重放断网/重启/分片/错指纹；端侧是否区分“物理重连”与“逻辑会话重置”。

## 3. 最小故障注入矩阵

按适用项勾选并记录实测结果（可用 `toxiproxy`、`fault` 或本地测试脚本模拟）：

- [ ] 死主地址 + 活备地址并发切换耗时（基线 vs 改后）
- [ ] 服务端同 `session_id` 连续重启 ≥5 次（是否卡在 `seq <= lastSeq`）
- [ ] TCP 分片/粘包发送 `ping` 或 `resume`（换行/帧边界解析）
- [ ] 错误证书指纹 / 伪造服务端拒连
- [ ] 物理断开后重连：仅在协议承诺会话连续且会话仍有效时验证不重置逻辑会话、不丢缓存；会话过期或 Clean Start 等场景按协议验证重建与缓存策略
- [ ] 超大无换行垃圾帧触发缓冲上限断开（防 OOM）

## 4. 输出硬规则

每条问题必须包含 5 个字段，缺一项不得当阻断缺陷：

`severity (P0/P1/P2) | file:line | issue | counterexample | minimal fix & verify`

- 没跑测试/真机证据的猜想标 `mechanism-only` 或 `unknown`，不得报 `passed`。
- 每次新互联项目收尾后，只把**实测验证过**的架构与坑补进对应 `references/<协议>.md`，不写空模板或未验证猜想。
