# LAN / USB / Bonjour + Pinned TLS（含 Apple 伴生桥接）

> 版本：`0.1.0` ｜ 证据来源：macOS / iOS / watchOS 真实双端联调与回归测试（样本已脱敏，不含业务标识、IP 或密钥）。新增其他协议时按以下 4 段格式另建 `references/<协议>.md`。

## 1. 拓扑与适用边界

- **推荐拓扑**：桌面服务端（LAN + USB link-local `169.254.x.x` + DNS-SD/Bonjour 广播 + 自签 TLS）↔ 手机中继（持有固定证书指纹、负责重连/缓存/告警）↔ 伴生穿戴端（零密钥、零直连、只收脱敏摘要）。
- **明确边界**：
  - iOS 锁屏/后台约 30s 后系统挂起普通 TCP 长连接；不滥用 VoIP/定位权限保活。
  - 无共同局域网/USB 且无组网（如 Tailscale/WireGuard）时，无法仅靠端代码直连。
  - 第三方手机热点常隔离设备间二层广播，导致伴生配对或 Bonjour 发现失败。

## 2. 核心设计（已验证模式）

- **Happy Eyeballs 错峰并发竞速**：首选粘性 `lastGoodHost`（`0ms`），其余候选（LAN / USB / 组网 / 同指纹 Bonjour `.service`）按 `150ms` 错峰起跑；首路通过 TLS 指纹校验立即胜出并取消其余路。仅当**整波**全部失败才计 1 次掉线并走带 `±20%` 抖动的有限退避（`1s→2s→4s→8s→15s`）。
- **单调续传不靠人换 ID**：服务端按 `\n` 缓冲解析 `resume(session_id, last_seq)`；持久化 `seq`（atomic 写入）并在 `req.lastSeq >= seq` 时 fast-forward，避免服务端重启后客户端永久丢帧。
- **轻保活 + 路径感知**：`NWPathMonitor` 检测网络切换/插拔立即重竞速（未连时）或发探测（已连时）；前台空闲 `15s` 发应用层 `ping`，`6s` 无入站即踢掉僵尸 socket 重竞速；切后台主动停连接保留缓存。
- **伴生双路径（WatchConnectivity）**：前台 `isReachable == true` 时走 `sendMessage` 快路径，同时保留 `updateApplicationContext` 兜底（并在 `sessionReachabilityDidChange` 补推）；穿戴端对重复 `seq` 跳过持久化写盘。
- **安全红线**：Bonjour 动态解析结果**仅**在启用严格 SHA-256 证书固定时加入竞速池，防 DHCP 换 IP 断连且不放松信任面；两端接收缓冲均设 `64KB` 上限。

## 3. 实测高频坑与根因（`evidence: measured`）

| 现象 | 根因 | 解法与回归门禁 |
| --- | --- | --- |
| App 启动必现 `SIGTRAP / _swift_task_checkIsolatedSwift` | Swift 6 下 `@MainActor` 类把闭包直接传给 `NWProtocolTLS` / `NWBrowser` / `NWConnection`，回调在后台队列执行 | 所有网络回调工厂收进 `nonisolated private static func`，加静态扫描门禁 |
| TCP 能连但 TLS 握手全部超时 | `tick()` 扫日志与 `NWListener` 共用同一串行队列，且热循环每行新建两个 `ISO8601DateFormatter` | 复用静态 formatter + 扫描拆到独立 `scanQueue`，只对 `.ready` 连接推送 |
| 每次重编服务端首次 TLS 握手卡死 `8s+`，健康握手也要 `~23ms` | macOS `SecPKCS12Import` 默认写入登录钥匙串，重编后新签名哈希触发 `SecurityAgent` 密码弹窗且每次签名走 `securityd` IPC | macOS 15+ 传入 `kSecImportToMemoryOnly: true`；实测健康 TLSv1.3 首帧 `22.6–24.0ms → 2.5–2.7ms`（`n=5`） |
| 死主地址切到活备地址慢 | 串行瀑布拨号配置了 `6s` 超时 + `0.8s` 等待 | Happy Eyeballs `150ms` 错峰竞速；回环死主切换实测 `158.6ms`（真实 USB 同口径对比倍数仍为 `unknown`） |
| 服务端重启后客户端表面“已连接”但画面永不更新 | 服务端没解析 `resume`，重启后 `seq` 从 1 起被客户端按 `seq <= lastSeq` 静默丢弃 | 服务端解析 `resume` + `seq` 持久化与 fast-forward；连重启 5 次 E2E `0/5` 卡死 |
| 读取 SQLite 元数据时标题偶发变空 | WAL 活跃写入期间普通 `SQLITE_OPEN_READONLY` 返回 `SQLITE_CANTOPEN (14)` 冲掉内存映射 | 活库用只读 + `busy_timeout` + 保留上次非空缓存（或显式复制一致快照后只读）；**`immutable=1` 仅限确认不会并发写入的静态快照** |
| 第三方热点下伴生手表长时间刷不出/装不上 | 热点隔离伴生发现，导致调试器拿不到手表 UDID、描述文件缺设备 | 改用 iPhone 本机热点或普通路由器 Wi-Fi + USB + 蓝牙；配齐 UDID 后直推安装 |

## 4. 怎么验证（最小命令清单）

- **单测 + 并发隔离**：跑 `TLSPinningTests`（匹配指纹通过、错指纹拒绝且不崩、死主切换 `<500ms`）与静态扫描（确认 `NW*` 回调全部位于 `nonisolated` 函数内）。
- **服务端协议 E2E**：用本地脚本注入断流后 `resume`、分片发送 `ping` 等 `pong`、同 `session_id` 连续重启 5 次验证 `seq` 严格递增且不卡死。
- **TLS 基准对比**：同一主机连测 `n≥5` 次 `tcp / tls / first_frame` 中位数，避免只报“连接更快”。
- **真机验收**：`devicectl` / 崩溃 `.ips` 检查无新增崩溃；分别验“健康 Wi-Fi/USB”、“关 Wi-Fi 走 USB 备用通道”、“锁屏回前台续传”并留截图证据。
