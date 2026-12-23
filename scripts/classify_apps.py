#!/usr/bin/env python3
"""Produce a reviewable, evidence-linked plan. This script never mutates the TV."""
from __future__ import annotations
from collections import Counter, defaultdict
import json
from pathlib import Path
from common import configured_serial
import re

ROOT = Path(__file__).resolve().parents[1]
BASE = Path((ROOT / "private/latest-baseline.txt").read_text())
REPORT = ROOT / "reports"

CORE = {
    "com.google.android.youtube.tv": "YouTube 电视客户端",
    "com.netflix.ninja": "Netflix 电视客户端",
    "com.alphainventor.filemanager": "用户指定文件管理器",
    "com.overseas.store.appstore": "用户指定 Emotn Store",
    "io.nekohasekai.sfa": "官方 sing-box Android VPN 客户端",
    "local.sony.minimalhome": "本次开发的原生极简桌面",
    "com.sony.dtv.tvx": "原生电视播放/信号源前端",
    "com.android.tv.settings": "索尼系统设置",
}
DISABLE = {
    "com.tiktok.tv": ("A", "TikTok TV；白名单外独立视频应用", "低；应用入口不可用"),
    "com.ziison.tplayer": ("A", "门店投屏；白名单外独立投屏应用", "低；门店投屏不可用"),
    "com.mcat.tvd1": ("A", "网飞猫；白名单外独立视频应用", "低；网飞猫入口不可用，不是 Netflix"),
    "com.nvidia.geforcenow": ("A", "GeForce NOW 云游戏；有开机频道/遥测接收器", "低；云游戏不可用"),
    "com.sony.dtv.mysony": ("B", "会员尊享；有启动广播和常驻服务", "中；索尼会员内容不可用"),
    "com.sony.dtv.livingfit": ("B", "生活空间装饰；开机提示与装饰内容", "中；生活空间装饰与相应提示不可用"),
    "com.jd.smartservicetwo": ("B", "京东 SmartService；智能家居及开机服务", "中；京东智能家居联动不可用"),
    "com.sony.dangbeimarket": ("C", "索尼应用中心/当贝市场；前台下载服务常驻", "中；原商店与其应用更新停止，保留 Android 安装器和索尼 OTA"),
    "com.ktcp.tvvideo": ("C", "NewTV 极光；视频推荐、保活守护与多个启动广播", "中；原桌面/搜索会调用其接口，须先验证新桌面"),
    "com.sony.dtv.searchapp": ("C", "索尼搜索/腾讯远场语音；前台服务和语音交互常驻", "中；语音搜索停止；须测试遥控器物理键与设置入口"),
}
SPECIAL_TEST = {
    "com.dangbei.TVHomeLauncher": "原默认 HOME；绑定账号、儿童和腾讯接口。新桌面设默认、HOME/重启/HDMI 验证后才考虑禁用",
    "com.google.android.leanbacklauncher": "固件备用 Leanback 桌面；当前不在可解析 HOME 列表，须查组件状态",
    "com.github.kr328.clash": "旧 Clash；SFA 独立联网、唤醒、重启及节点切换全部通过后再禁用",
    "com.github.metacubex.clash.meta": "旧 Clash Meta；SFA 独立联网验收后再禁用，保留配置恢复能力",
    "com.sony.dtv.homeaccount": "索尼账号服务；原桌面账号依赖，须在更换桌面后测试",
    "com.sony.dtv.kidsprofileadapter": "儿童模式适配；桌面、语音与电视可能引用",
    "com.sony.dtv.usercontext": "用户上下文；存在启动组件，需确认所有消费者",
    "com.sonyericsson.idd.agent": "设备诊断；共享系统 UID，不能按统计字样直接删除",
    "com.sonymobile.idd.permission.application_certificate": "诊断证书权限定义；先核对签名权限消费者",
    "com.sony.dtv.sonybugreportsys": "系统错误报告；共享系统 UID，需单独验证",
    "com.sony.dtv.sonyloglevelsettingsys": "系统日志级别控制；共享系统 UID，暂不处理",
    "com.sony.dtv.osat.music": "原厂音乐播放器；须确认文件管理器音频打开依赖",
    "com.sony.dtv.smartmediaapp": "原厂媒体播放器；可能是文件管理器默认视频查看器，先保留测试",
    "com.sony.dtv.braviashow": "原厂屏保；须验证待机及无信号行为",
    "com.android.dreams.basic": "系统屏保；当前极简目标不需展示，但先验证屏保回退行为",
    "com.android.printspooler": "打印服务；可进一步禁用，先确认无共享 UID/调用者",
    "com.android.providers.calendar": "日历存储；须核对定时器、提醒和同步依赖",
    "com.android.providers.contacts": "联系人存储；系统共享依赖，收益很小，先测试",
    "com.sony.dtv.reminderservice": "原厂提醒服务；与计时器场景有关，暂不禁用",
    "com.sony.dtv.iot": "智能家居 UI；需核对语音与设备控制绑定",
    "com.sony.dtv.helpguidecontents": "帮助文档；先核对系统帮助菜单回退",
    "com.sony.dtv.smarthelp": "帮助入口；需与自诊断/设置依赖区分",
    "com.sony.dtv.appassistant": "应用助手；需核对快捷键/默认应用分发职责",
    "com.sony.dtv.preinappfiltering": "预装应用过滤；系统 UID，可能影响电视入口解析",
    "com.sony.dtv.demosupport": "演示支持；vendor APK 不可读取，结合门店模式后再处理",
    "com.sony.dtv.multiscreendemo": "演示应用；vendor APK 不可读取，须先确认门店模式未启用",
    "com.sony.dtv.demosystemsupport": "演示系统支持；须核对与原厂画质展示/设置交互",
    "com.qterics.da.product": "Qterics Product Kit；vendor 证据不足，不能直接归类广告",
    "com.sony.dtv.da.service": "远程支持；vendor APK 读取受限，需核对客服/系统绑定",
    "com.sony.dtv.seconddispsetting": "第二屏控制设置；须验证遥控和局域网控制依赖",
    "com.sony.dtv.bivlinfo": "BivlService；原厂在线内容/设备信息接口，需验证消费者",
}
KEEP_SONY = {
    "com.sony.dtv.braviasyncmenu", "com.uei.quicksetsdk.sony", "com.sony.dtv.hddmgr",
    "com.sony.dtv.HomeTheatreControl", "com.sony.dtv.tvinput.provider", "com.sony.dtv.otaurlprovisioning",
    "com.sony.dtv.irblaster", "com.sony.dtv.audiooutput", "com.sony.dtv.recapp",
    "com.sony.dtv.braviasyncservice", "com.sony.dtv.braviasyncsetting", "com.sony.dtv.timers",
    "com.sony.dtv.update", "com.sony.dtv.sonysystemservice", "com.sony.dtv.tvinput.tuner",
    "com.sony.dtv.common.base.AccessibilityText", "com.sony.dtv.usbmsgservice",
    "com.sony.dtv.notificationcenter", "com.sony.dtv.osdplanevisibilitymanager",
    "com.sony.dtv.tvpositionscreen", "com.sony.dtv.localepicker", "com.sony.dtv.browser.webappruntime",
    "com.sony.dtv.QuickSetupCustomizer", "com.sony.dtv.broadcastclock.broadcastrequirementcontrol",
    "com.sony.dtv.networkapp.wifidirect", "com.sony.dtv.servicemode", "com.sony.dtv.panelsettings",
    "com.sony.dtv.webapi.core", "com.sony.dtv.browser.webappservice", "com.sony.dtv.partnerkeycn",
    "com.sony.dtv.interactivetvutil.output", "com.sony.dtv.systemupdate", "com.sony.dtv.tvsettingsbroadcast",
    "com.sony.dtv.customersupport", "com.sony.huey.dlna.renderersettings", "com.sony.dtv.privacypolicy",
    "com.sony.dtv.connecteddevicesettings", "com.sony.dtv.ime.chww", "com.sony.dtv.imeproxy",
    "com.sony.dtv.countrysetting", "com.sony.dtv.softwarelicense", "com.sony.dtv.quicksetup",
    "com.sony.dtv.configsettings", "com.sony.dtv.irbservice", "com.sony.dtv.devicecontrolservice",
    "com.sony.dtv.acousticautocalibration", "com.sony.dtv.homenetwork", "com.sony.dtv.browser.webappruntimeextension",
    "com.sony.dtv.settingsprovider", "com.sony.dtv.interactivetvutil", "com.sony.dtv.broadcastservicesetup",
    "com.sony.dtv.parentalcontrolsettings", "com.sony.dtv.ondservice", "com.sony.dtv.frame", "com.sony.dtv.tvapi",
    "com.sony.dtv.tvinput.external", "com.sony.dtv.remotecontrolsettings", "com.sony.dtv.serviceinformation",
    "com.sony.dtv.b2b.webappruntimedrm", "com.sony.dtv.networksettings", "com.sony.dtv.customersupport.provider.res",
    "com.sony.dtv.controlproxy", "com.sony.dtv.tvinput.hardwaremanager", "com.sony.dtv.sonyvendorservice",
    "com.sony.dtv.eulaviewer", "com.sony.dtv.provider.modelvariation", "com.sony.dtv.broadcastclock.clocksyncservice",
    "com.sony.huey.dlna.module", "com.sonyericsson.dlna", "mtktvapi.agent",
    "com.mediatek.wfd", "com.mediatek.agent", "com.mediatek.backgrounddetection", "com.mediatek.dmagent", "com.mediatek.network",
}


def main() -> None:
    REPORT.mkdir(exist_ok=True)
    capabilities = json.loads((ROOT / "private/capabilities.json").read_text())
    raw = (BASE / "package_dump.txt").read_text()
    blocks = {}
    for match in re.finditer(r"^  Package \[([^\]]+)\].*?(?=^  Package \[|\Z)", raw, re.M | re.S):
        blocks.setdefault(match[1], match[0])
    pss = defaultdict(int)
    section = (BASE / "memory_pss.txt").read_text().split("Total PSS by process:")[1].split("Total PSS by OOM adjustment:")[0]
    for k, process in re.findall(r"^\s*([\d,]+)K: ([^ ]+) \(pid", section, re.M):
        pss[process.split(":")[0]] += int(k.replace(",", ""))
    disk = {}
    for line in (BASE / "diskstats.txt").read_text().splitlines():
        key, _, value = line.partition(": ")
        if key in ["Package Names", "App Sizes", "App Data Sizes", "Cache Sizes"]:
            disk[key] = json.loads(value)
    sizes = {p:dict(zip(["app", "data", "cache"], vals)) for p,*vals in zip(
        disk["Package Names"], disk["App Sizes"], disk["App Data Sizes"], disk["Cache Sizes"])}
    services = defaultdict(list)
    clients = defaultdict(set)
    for match in re.finditer(r"^  \* ServiceRecord\{[^\n]+ u0 ([^/]+)/([^}]+)\}(.*?)(?=^  \* ServiceRecord|\Z)", (BASE / "activity_services.txt").read_text(), re.M | re.S):
        pkg, component, block = match.groups()
        services[pkg].append(component)
        clients[pkg].update(x.split(":")[0] for x in re.findall(r"Client AppBindRecord\{[^\n]+ ProcessRecord\{[^ ]+ \d+:([^/]+)", block))
    permission_owners = {}
    for pkg, block in blocks.items():
        declarations = re.search(r"    declared permissions:\n(.*?)(?=^    \S|\Z)", block, re.M | re.S)
        if declarations:
            for name in re.findall(r"^      ([^ :]+):", declarations[1], re.M):permission_owners[name] = pkg
    native = {x["package"]:x for x in capabilities["packages"]}
    consumers = defaultdict(set)
    for pkg,item in native.items():
        for perm in item["permissions"]:
            owner = permission_owners.get(perm)
            if owner and owner != pkg:consumers[owner].add(pkg)
    boot = defaultdict(list)
    for action in ["BOOT_COMPLETED", "LOCKED_BOOT_COMPLETED"]:
        part = re.search(r"^      android.intent.action."+action+r":\n(.*?)(?=^      [^ ]|^[A-Z]|\Z)", raw, re.M | re.S)
        if part:
            for pkg,component in re.findall(r"^        [^ ]+ ([^/]+)/([^\n]+)",part[1],re.M):boot[pkg].append(action+":"+component)
    rows = []
    for pkg,item in sorted(native.items()):
        block = blocks.get(pkg, "")
        meta_path = BASE / "apk-metadata" / (pkg+".json")
        meta = json.loads(meta_path.read_text()) if meta_path.exists() else None
        category, batch, risk = "UNKNOWN", "—", "高；资料不足，保持现状"
        role = item["label"] + "；职责仍需核实"
        if pkg in CORE:
            category,role,risk = "KEEP",CORE[pkg],"必须保留；用户核心应用"
        elif pkg in DISABLE:
            batch,role,risk = DISABLE[pkg];category="DISABLE"
        elif pkg in SPECIAL_TEST:
            category,role,risk="TEST",SPECIAL_TEST[pkg],"中/高；验证前不改"
        elif pkg.startswith("com.sony.dtv.b2b."):
            category,role,risk="TEST",item["label"]+"；专业/酒店模式组件，需核对系统 UID 与绑定消费者","高；不批量处理 B2B 栈"
        elif pkg in KEEP_SONY:
            category,role,risk="KEEP",item["label"]+"；保留原厂电视/影音/设备控制依赖","高；本轮不改原厂系统链路"
        elif pkg == "android" or pkg.startswith(("com.android.","android.","com.google.android.")):
            category,role,risk="KEEP",item["label"]+"；Android/Google 系统框架、输入、认证或资源依赖","高；本轮不改系统基础组件"
        if not item["enabled"]:
            category,batch,role,risk="KEEP","—",item["label"]+"；任务前已禁用，保持原状态","不自动启用；不是本次精简成果"
        libs=re.findall(r"^      (/[^\n]+\.jar)",block,re.M)
        shared=re.search(r"sharedUser=SharedUserSetting\{[^ ]+ ([^}]+)\}",block)
        dependencies=[]
        if shared:dependencies.append("共享 UID "+shared[1])
        if libs:dependencies.append("库 "+", ".join(Path(x).name for x in libs))
        external=sorted(clients[pkg]-{pkg})
        if external:dependencies.append("采样绑定客户端 "+", ".join(external))
        if consumers[pkg]:dependencies.append("其自定义权限消费者 "+", ".join(sorted(consumers[pkg])))
        if not dependencies:dependencies.append("未见共享 UID/外部服务绑定/自定义权限消费者；不能证明完全无依赖")
        baseline_item = bool(block)
        row={
            "package":pkg,"label":item["label"],"class":category,"batch":batch,"role":role,"risk":risk,
            "uid":item["uid"],"enabled_before":item["enabled"],"version":item.get("version"),
            "baseline":baseline_item,"pss_kib":pss[pkg] if baseline_item else None,
            "disk_cached_bytes":sizes.get(pkg),"runtime_services":services[pkg],"boot_receivers":boot[pkg],
            "dependencies":dependencies,"permissions":item["permissions"],
            "source":item["sourceDir"],"system_app":bool(item["flags"] & 1),
            "apk_inspected":bool(meta),"apk_backup":meta["backup_path"] if meta else None,
            "recovery":f"adb -s {configured_serial()} shell pm enable --user 0 {pkg}" if item["enabled"] else "保持原 enabled 状态，不运行恢复启用命令",
        }
        if category=="DISABLE" and (shared or external or consumers[pkg]) and batch in ["A","B"]:
            row["class"]="TEST";row["batch"]="—";row["risk"]="存在跨应用依赖，需人工复核后再纳入批次"
        rows.append(row)
    (REPORT/"app-classification.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2))
    counts=Counter(r["class"] for r in rows)
    text=["# 应用分类与可逆精简审核清单", "", "状态：待用户确认，未执行任何禁用或卸载。原有 183 包；本次新增官方 SFA 与本地原生桌面后共 185 包。", "",
        "分类统计："+"；".join(f"{k} {counts[k]}" for k in ["KEEP","DISABLE","TEST","UNKNOWN","REMOVE"]), "",
        "KEEP 包含保持原有禁用状态的 3 包；不等于全部运行。REMOVE 为 0：第三方应用私有数据尚不能证明可完整恢复，本轮只建议禁用并保留数据。", "",
        "证据：修改前 PackageManager 全量转储、PSS、运行服务绑定、启动广播、APK Manifest/权限/库、安装后只读 PackageManager 标签。非凭包名直接删除。自定义权限消费者表示静态潜在依赖，不等于必需的实时调用。未知动态反射/原生 Binder 调用不能完全穷举。", "",
        "PSS 是基线采样各进程之和；“未驻留”仅指采样未见，不能当作永远零占用。磁盘来自系统缓存统计，可能滞后；禁用不回收 APK/应用数据空间。", "",
        "## 分批顺序", "",
        "- A：白名单外独立应用；核对 APK 备份，禁用后检查 ADB、设置、遥控、电视/HDMI。",
        "- B：会员、生活装饰与京东智能家居；A 通过后执行，并验证待机唤醒。",
        "- C：原市场、腾讯视频与语音；极简桌面设为默认并验证 HOME、HDMI、YouTube/Netflix 后执行。",
        "- TEST/UNKNOWN：本次批量清理不包含；需逐项验证后更新清单。旧 Clash 必须等 SFA 完整验收后处理。", "",
        "每个批次仅执行 disable-user --user 0，记录执行前 enabled 值；回滚应恢复原 enabled 值（默认态用 default-state），而不是一律 enable。新桌面设默认和原桌面禁用另行列入 TEST，不与 A 批混做。", "",
        "## 完整清单", "", "|分类/批次|应用与功能|包名|基线 PSS MiB / 磁盘缓存统计 MiB|服务/开机接收器|风险与依赖|", "|---|---|---|---|---|---|"]
    for r in rows:
        disk=r["disk_cached_bytes"]
        size=f"APK {disk['app']/1048576:.1f} / 数据 {disk['data']/1048576:.1f} / 缓存 {disk['cache']/1048576:.1f}" if disk else "磁盘无缓存统计"
        mem="新增，另测" if r["pss_kib"] is None else (f"{r['pss_kib']/1024:.1f}" if r['pss_kib'] else "未驻留")
        detail=r["risk"]+"；"+"；".join(r["dependencies"])
        cells=[r['class']+"/"+r['batch'],r['role'],f"`{r['package']}`",mem+"；"+size,f"{len(r['runtime_services'])}/{len(r['boot_receivers'])}",detail]
        text.append("|"+"|".join(str(x).replace("|","/").replace("\n"," ") for x in cells)+"|")
    text.extend(["", "## 恢复与证据", "",
        "逐包恢复命令、APK 备份路径、权限、实际运行服务及开机组件见同目录 app-classification.json。禁用本身保留私有数据；APK 备份只保证安装二进制可恢复，不保证登录/私有数据可恢复。",
        "系统预装包如果未来执行 uninstall -k --user 0，理论恢复命令为 cmd package install-existing --user 0 PACKAGE；当前尚未做卸载/恢复实测，不能冒充已验证。严禁删除系统分区文件。", ""])
    (REPORT/"app-classification.md").write_text("\n".join(text))
    print(dict(counts));print("Candidate batches:")
    for r in rows:
        if r["class"]=="DISABLE":print(r["batch"],r["package"],r["label"],f"PSS={r['pss_kib']/1024:.1f} MiB")


if __name__=="__main__":main()
