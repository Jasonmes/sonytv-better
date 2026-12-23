# sonytv-better

Sony Android TV 的极简桌面、直播播放器和 ADB 维护工具。面向 Android 10 及以上的电视，机型专用的维护脚本以 BRAVIA UR3 国行固件为基准。

| 模块 | 用途 |
| --- | --- |
| [极简影音 1.3](launcher/) | 遥控器操作的原生桌面，按已安装应用显示视频、音乐、U 盘播放和设置入口。 |
| [全球电视 1.4.0](global-tv/) | 优先展示当前网络下试播成功的频道，支持收藏、搜索、换源和下一台预缓冲。 |
| [设备管理](scripts/tvctl.py) | 选择电视、采集基线、备份、比较性能、预演精简与回滚。 |
| [诊断](diagnostics/) | 一次性网络探针。播放和频道检测工具在 [scripts](scripts/) 中。 |

## 本地测试

在 macOS 或 Linux 上使用 Python 3.10+。以下命令只运行本地测试，无需连接电视。仅运行测试时可只安装 PyYAML，完整依赖还包括 APK 分析工具。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

## 构建 Android 应用

准备 JDK 17、Android SDK Platform 34 和 Build Tools 34.0.0，设置 `JAVA_HOME` 和 `ANDROID_HOME`。播放器使用项目内的 Gradle 8.7 Wrapper。

```sh
# 测试播放器并构建调试包
(cd global-tv && ./gradlew :app:testDebugUnitTest :app:assembleDebug)

# 使用 OpenSSL 和 SDK 工具分别生成本地签名包
python3 scripts/build_launcher.py
python3 scripts/build_global_tv.py
```

签名包输出到 `artifacts/launcher/` 和 `artifacts/global-tv/`。首次构建默认在 `private/signing/` 创建各应用的密钥。**覆盖升级前先指定原签名目录**，将环境变量 `SONYTV_SIGNING_DIR` 指向含有对应 `launcher` 或 `global-tv` 的 `.pk8` 和 `.crt` 文件的目录。使用 Python 脚本签名时请保持 Gradle 的 `keystore.properties` 未配置。

## 连接电视并预演

在电视上启用调试并确认授权，将示例地址换成电视的局域网地址。需要在 PATH 中提供 Android Platform Tools 的 `adb`。

```sh
scripts/connect.sh 192.168.1.20:5555
scripts/audit.sh
scripts/backup.sh
scripts/benchmark.sh --label before --conditions "开机十分钟，停留在桌面，有线网络"
scripts/optimize.sh --dry-run
```

- 连接命令将已选设备写入本机的 `config/private/device.json`。按需参照 [设备模板](config/device.example.json) 填写要保护的应用包名。
- 默认备份保存系统和软件包信息。用 `scripts/backup.sh --apk-package 包名` 额外备份可读取的安装包。APK 不能恢复应用的登录状态或私有数据。
- `tvctl.py` 的优化、禁用、安装和回滚默认预演。核对设备、备份、基线与具体变更后，才使用 `--apply`。精简方案从[空白模板](config/debloat.example.json)另存到 `config/private/`，再用 `scripts/debloat.sh --plan 路径 --dry-run` 检查。
- `debloat_batch.py`、`uninstall_reviewed.py` 和 `rollback_home.py` 是针对原机型和历史记录的专用工具。执行前检查源码及本地记录，尤其是会直接恢复状态的 `debloat_batch.py --rollback`。播放测试和界面操作脚本会干预当前观看。

如果恢复资料已迁出仓库，可将 `SONYTV_RECOVERY_DIR` 设为含有 `private/` 和 `reports/` 的恢复目录。卸载恢复、桌面回滚和状态报告脚本会从这里读取原记录，恢复前仍核验设备和备份。请勿复用其他电视的记录。

## 本地资料与来源

设备快照、操作日志、备份、签名密钥、代理配置和 APK 均已排除在版本控制之外。代理转换脚本只在本机处理配置，使用前核对来源路径、网关和局域网网段。

播放器基于 [OpenTVPlayer](https://github.com/a270443177/OpenTVPlayer) 改造，保留 [Apache-2.0 许可证](global-tv/LICENSE) 和 [来源声明](global-tv/NOTICE)。内置 IPTV-org 目录已过滤带鉴权参数的地址。要更新随包目录，将公开的 `index.m3u`、`channels.json`、`feeds.json` 放入 `artifacts/iptv-seed/` 后运行 `python3 scripts/build_iptv_seed.py`。频道可用性取决于来源和网络，请仅使用有权观看的内容。

## 恢复原应用签名

[加密签名备份](signing/sonytv-signing.tar.gpg) 由 GnuPG 加密，包含两个应用的签名证书和私钥。解密口令单独保管。仅密钥持有人需要执行下面的操作，在仓库外新建目录并按提示输入口令。

```sh
(
  set -eu
  umask 077
  dir="$(mktemp -d ../sonytv-signing.XXXXXXXX)"
  git show HEAD:signing/sonytv-signing.tar.gpg | gpg --output "$dir/keys.tar" --decrypt
  tar -xf "$dir/keys.tar" -C "$dir"
  rm "$dir/keys.tar"
  printf '签名目录为 %s\n' "$(cd "$dir" && pwd)"
)
```

将上述目录的绝对路径设为 `SONYTV_SIGNING_DIR` 即可使用原签名构建。不要提交解密后的文件或口令。
