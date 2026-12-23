#!/usr/bin/env python3
"""Read-only current-user audit joined to the immutable pre-change classification."""
from pathlib import Path
import os
from datetime import datetime
import json, subprocess
ROOT = Path(__file__).resolve().parents[1]
RECOVERY = Path(os.environ.get("SONYTV_RECOVERY_DIR", ROOT))
from common import adb_prefix

def shell(*args):return subprocess.check_output(adb_prefix()+['shell']+list(args),text=True,timeout=30).strip()

def main():
 os.umask(0o077)
 (ROOT/"reports").mkdir(exist_ok=True)
 (ROOT/"private").mkdir(exist_ok=True)
 journal=json.loads((RECOVERY/'private/change-journals/user0-uninstall-20261126.json').read_text())
 if adb_prefix()[-1] != journal['serial'] or shell('getprop','ro.build.fingerprint') != journal['fingerprint']:
  raise RuntimeError('Selected device does not match the recovery journal')
 installed={x.removeprefix('package:') for x in shell('pm','list','packages','--user','0').splitlines()}
 disabled={x.removeprefix('package:') for x in shell('pm','list','packages','-d','--user','0').splitlines()}
 removed=[x for x in journal['items'] if x.get('verified_uninstalled') and x['package'] not in installed]
 assert len(removed)==sum(x.get('verified_uninstalled',False) for x in journal['items'])
 rows=json.loads((RECOVERY/'reports/app-classification.json').read_text())
 lookup={x['package']:x for x in removed}
 for r in rows:
  r['currently_installed_user0']=r['package'] in installed;r['currently_disabled_user0']=r['package'] in disabled
  if r['package'] in lookup:
   r['class']='REMOVE';r['state']='已卸载 user 0'
   r['recovery']='python3 scripts/uninstall_reviewed.py --restore --package '+r['package']+' --apply'
   r['risk']='固件文件未删除；保留恢复数据。'+('vendor 原包不可读，已实测从只读固件 install-existing 恢复并保留 enabled=2。' if r['package'].endswith('b2b.vendorprotocol') else '有 APK 备份/已注册系统原包。')
  else:r['state']='已禁用' if r['package'] in disabled else '已安装'
 rows.append({'package':'local.sony.globaltv','label':'全球电视','class':'KEEP','state':'已安装','currently_installed_user0':'local.sony.globaltv' in installed,'currently_disabled_user0':'local.sony.globaltv' in disabled,'role':'本次授权开发的全球直播播放器','pss_kib':None,'dependencies':['Android MediaCodec/Media3；使用现有 VPN 路由'],'risk':'仅移除本应用影响直播、收藏和缓存，不涉及系统影音服务','recovery':'本地签名 APK 覆盖安装'})
 (ROOT/'reports/app-classification-current.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2))
 md=['# 当前应用分类与安装状态','',f'核验：{datetime.now().astimezone().isoformat()}。当前安装 {len(installed)} 包（含系统依赖），当前禁用 {len(disabled)} 包，已核验卸载 {len(removed)} 包。','', '资源列为原始基线 PSS，**不是当前占用**；0 表示当时没有采到该进程，不代表 APK 没有磁盘占用。TEST / UNKNOWN 尚不能证明安全删除。','', '| 包名 | 功能/角色 | 分类 | 当前用户状态 | 基线PSS KiB | 依赖 | 风险 | 恢复 |','|---|---|---|---|---:|---|---|---|']
 for r in sorted(rows,key=lambda x:x['package']):
  cells=[r['package'],r.get('role',r.get('label','')),r['class'],r['state'],str(r.get('pss_kib') or '—'),'；'.join(r.get('dependencies',[])),r.get('risk',''),r.get('recovery','')]
  md.append('| '+' | '.join(str(x).replace('|','\\|').replace('\n',' ') for x in cells)+' |')
 (ROOT/'reports/app-classification-current.md').write_text('\n'.join(md)+'\n')
 summary={'checkedAt':datetime.now().astimezone().isoformat(),'installedCount':len(installed),'disabled':sorted(disabled),'verifiedRemoved':[x['package'] for x in removed]}
 (ROOT/'private/current-app-audit.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2));print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
