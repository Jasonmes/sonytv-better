# 全球电视 / Sony 本地改造

基于 OpenTVPlayer 1.5.3，固定提交 `c5bc84298b328dac9f29367f13a796ed7d22cbfb`，保留 Apache-2.0 LICENSE。未复制 OwnTV 的 GPL 源码。

本地改动：

- `MainActivity` 和 `SearchActivity`：预配置目录、国家/语言/类型、收藏、最近观看、异步搜索；复用原 RecyclerView、频道行、遥控焦点样式。
- `PlayerActivity`：保留 Media3、原遥控换台/信息栏/音轨/字幕/比例等实现；增加按来源 HTTP 头、顺序换源、退避重连、首帧及停滞看门狗、硬件解码优先和后台释放。
- `GlobalCatalog` / `CatalogLogic` / `M3uParser`：IPTV-org 离线种子、运行时 Free-TV、国家和 feed 级语言元数据、跨来源去重、原子缓存、单工作线程更新。
- `WatchStore`：使用频道与 feed 的稳定 ID 保存收藏/最近 50 条，避免 URL 更新丢失；后台检测仅写最佳来源，不写观看历史。
- `ChannelVerifier` / `ProbeSurface`：最多6路小请求预检，12项有界候选队列；浏览/无其他媒体时最多2路静音离屏试播，正常观看时保留1路。复用Media3播放器，至少12帧且持续750ms才通过；每来源12秒、每频道最多4来源。
- `ChannelHealth` / `HealthPolicy`：SQLite逐频道持久化，完整来源/请求头摘要变化后重新验证；只展示通过频道，按成功次数与首帧延迟排序。1.4 起成功结果在当前检测轮次内有效 15 分钟，失败30分钟至24小时退避；确定失效来源不再触发整批一分钟暂停，连续8次传输故障才短暂退避15秒。
- `ChannelCheckJob`：持久化系统网络任务，15分钟周期、每批最多8分钟，不要求设备空闲；其他应用有媒体音频时保留一路探测。受系统配额与调度控制，不保证精确每15分钟启动或退出应用后始终连续运行；没有前台常驻服务或应用持有的唤醒锁。
- `StreamPreflight` / `ProbeGate` / `ProbeBudget`：固定6线程，单来源最多读1KiB、最多4来源；8.5秒超时、代次取消丢弃迟到回调。内存/热状态/进程CPU压力将网络并发降为2、试播降为1；严重低内存或热状态才暂停。网络预检通过仍不等于实际可播放。
- `LogoLoader`：4 MiB LRU、2 个线程、24 项有界队列、单图 1 MiB 下载上限、失败冷却。
- `PlaybackEvidence`：本地有界播放证据，不记录流 URL、请求头或代理资料。
- `DiagnosticsActivity` 与 `NetworkTestReceiver`：受 Android DUMP 权限保护，仅供 ADB 测试，不会启动网络服务。网络故障注入最长 45 秒，只影响本应用的媒体数据请求。
- Manifest 保留网络权限与持久化 JobScheduler 必需的 RECEIVE_BOOT_COMPLETED 权限，不注册开机广播接收器；没有悬浮窗、精确闹钟、通知或前台服务权限。不修改电视 VPN、DNS、全局代理或硬件参数。

适配：Android API 29+，Java/Kotlin，无捆绑原生解码库，Sony ARMv7 实机使用系统 MediaCodec。Media3 1.4.1 的 PreloadMediaSource 在播放线程预读下一台的媒体样本，换台时交给原播放器使用。每次只准备一个来源，前台开始缓冲、离开播放或停留满一分钟时释放。播放器优先选择不超过 1080p / 8 Mbps 的轨道；这是 Media3 可回退的选轨偏好，并非硬性上限，不更改系统 4K/HDR 能力。

## 构建与数据

构建方式和本地签名设置见[项目首页](../README.md)。Free-TV 列表仅在运行时读取，未打包分发。随包 IPTV-org 目录由 `scripts/build_iptv_seed.py` 从公开数据生成并过滤含鉴权参数的条目。播放器 1.4 每次重新进入前台或默认网络变化时开始新一轮试播，历史成功项进入「待复查」。
