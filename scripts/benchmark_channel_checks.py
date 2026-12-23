#!/usr/bin/env python3
"""Compare on-TV scanner implementations with the same catalog IDs. DUMP-protected entry only."""
import argparse,json,subprocess,time,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
from common import adb_prefix
IDS='DW.de@English,NHKWorldJapan.jp@HD,AlJazeera.qa@English,France24.fr@Spanish,CGTNDocumentary.cn@SD,TraceAfrica.fr@SD,123tv.de@SD'
def adb(*a):return subprocess.check_output(adb_prefix()+list(a),text=True,timeout=15)
def snapshot():
 adb('shell','am','broadcast','-n','local.sony.globaltv/com.opentv.player.data.HealthDiagnosticsReceiver')
 return json.loads(adb('shell','cat','/sdcard/Android/data/local.sony.globaltv/files/channel-health.json'))
def usage():
 pid=adb('shell','pidof','local.sony.globaltv').strip().split()[0]
 stat=adb('shell','cat',f'/proc/{pid}/stat').rsplit(')',1)[1].split()
 return {'pid':pid,'ticks':int(stat[11])+int(stat[12]),'at':time.monotonic()}
def main():
 parser=argparse.ArgumentParser();parser.add_argument('label');parser.add_argument('--allow-viewing',action='store_true');args=parser.parse_args()
 assert adb('shell','getprop','ro.product.model').strip()=='BRAVIA 4K UR3'
 if not re.fullmatch(r'[A-Za-z0-9_-]+', args.label):parser.error('Invalid label')
 out=ROOT/'private/channel-pipeline'/args.label;out.mkdir(parents=True,exist_ok=True)
 adb('shell','am','broadcast','-n','local.sony.globaltv/com.opentv.player.data.HealthDiagnosticsReceiver','--es','benchmark_ids',IDS)
 start=usage();samples=[];memory=[]
 for i in range(100):
  d=snapshot()
  if args.allow_viewing:
   try:d['foregroundEvidence']=json.loads(adb('shell','cat','/sdcard/Android/data/local.sony.globaltv/files/playback-evidence.json'))
   except Exception:pass
  samples.append(d)
  if i%5==0:
   text=adb('shell','dumpsys','meminfo','local.sony.globaltv');m=re.search(r'TOTAL:\s+(\d+)',text)
   if m:memory.append(int(m[1]))
  if d.get('foregroundPlayers',0) and not args.allow_viewing: raise RuntimeError('Physical remote interrupted benchmark; do not compare this run')
  if d.get('benchmarkFinished',0):break
  time.sleep(2)
 end=usage();d=samples[-1]
 summary={'label':args.label,'complete':bool(d.get('benchmarkFinished')),'elapsedMs':d.get('benchmarkFinished',0)-d.get('benchmarkStarted',0),'events':d['events'],'pssKiB':memory,'cpuOneCorePercent':round((end['ticks']-start['ticks'])/(end['at']-start['at']),2) if start['pid']==end['pid'] else None,'peakNetwork':max(x.get('peakNetwork',0) for x in samples),'peakDecode':max(x.get('peakDecode',int(x['active'])) for x in samples),'passed':sum(x['event']=='passed' for x in d['events'])}
 (out/'samples.json').write_text(json.dumps(samples,ensure_ascii=False,indent=2));(out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
 print(json.dumps(summary,ensure_ascii=False),flush=True)
 adb('shell','am','broadcast','-n','local.sony.globaltv/com.opentv.player.data.HealthDiagnosticsReceiver','--ez','benchmark_stop','true')
if __name__=='__main__':main()
