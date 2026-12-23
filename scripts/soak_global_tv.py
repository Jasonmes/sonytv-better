#!/usr/bin/env python3
"""Observe an already playing TV channel; no UI, network, routing or media mutations."""
import argparse,datetime,json,subprocess,time,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
from common import adb_prefix
PKG='local.sony.globaltv'

def main():
 p=argparse.ArgumentParser();p.add_argument('--minutes',type=int,default=30);args=p.parse_args()
 out=ROOT/'private/global-tv-tests'/('soak-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S'));out.mkdir(parents=True)
 started=time.monotonic();samples=[]
 while True:
  elapsed=time.monotonic()-started
  try:
   raw=subprocess.check_output(adb_prefix()+['shell','cat',f'/sdcard/Android/data/{PKG}/files/playback-evidence.json'],timeout=15)
   evidence=json.loads(raw)
   sample={'observedSeconds':round(elapsed,1),'evidence':evidence}
   if len(samples)%3==0:
    mem=subprocess.check_output(adb_prefix()+['shell','dumpsys','meminfo',PKG],timeout=15).decode()
    (out/f'mem-{len(samples):03}.txt').write_text(mem)
    match=re.search(r'TOTAL:\s+(\d+)',mem);sample['pssKiB']=int(match.group(1)) if match else None
   samples.append(sample)
   (out/'samples.json').write_text(json.dumps(samples,ensure_ascii=False,indent=2))
   if len(samples)%3==1:print(json.dumps({'seconds':round(elapsed),'channel':evidence.get('channelId'),'playing':evidence.get('isPlaying'),'frames':evidence.get('renderedFrames'),'dropped':evidence.get('droppedFrames'),'pssKiB':sample.get('pssKiB')}),flush=True)
  except (subprocess.SubprocessError,json.JSONDecodeError) as e:
   print('Sample unavailable:',type(e).__name__,flush=True)
  if elapsed>=args.minutes*60:break
  time.sleep(min(20,max(1,args.minutes*60-(time.monotonic()-started))))
 ev=[s['evidence'] for s in samples]; first,last=ev[0],ev[-1]
 pss=[s['pssKiB'] for s in samples if s.get('pssKiB')]
 advancing=sum(b.get('renderedFrames',0)>a.get('renderedFrames',0)+10 for a,b in zip(ev,ev[1:]))
 same_tune=len({s.get('startedElapsedMs') for s in ev})==1
 new_events=[e for e in last.get('events',[]) if e['elapsedMs']>first.get('sampleElapsedMs',0)]
 summary={'minutes':round((time.monotonic()-started)/60,2),'channel':last.get('channelId'),'samples':len(samples),'sameTune':same_tune,'allSamplesPlaying':all(s.get('isPlaying') for s in ev),'advancingIntervals':advancing,'totalIntervals':max(0,len(ev)-1),'renderedFramesIncrease':last.get('renderedFrames',0)-first.get('renderedFrames',0),'droppedFramesIncrease':last.get('droppedFrames',0)-first.get('droppedFrames',0),'pssMinKiB':min(pss) if pss else None,'pssMaxKiB':max(pss) if pss else None,'newSourceFailures':sum(e['event']=='source_failed' for e in new_events),'newLiveEdgeRecoveries':sum(e['event']=='live_edge_recovery' for e in new_events),'passed':bool(same_tune and all(s.get('isPlaying') for s in ev) and advancing==len(ev)-1)}
 (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
 (out/'final-screen.png').write_bytes(subprocess.check_output(adb_prefix()+['exec-out','screencap','-p'],timeout=15))
 print(json.dumps(summary,ensure_ascii=False),flush=True);print('Evidence:',out,flush=True)
if __name__=='__main__':main()
