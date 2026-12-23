#!/usr/bin/env python3
"""On-TV first-frame/advancing-video evidence. No proxy credentials or stream URLs are read."""
from pathlib import Path
import argparse, datetime, json, subprocess, time
ROOT=Path(__file__).resolve().parents[1]
from common import adb_prefix
PKG='local.sony.globaltv'
REMOTE=f'/sdcard/Android/data/{PKG}/files/playback-evidence.json'

def adb(*args,timeout=20):return subprocess.run(adb_prefix()+list(args),capture_output=True,timeout=timeout,check=True).stdout

def main():
    parser=argparse.ArgumentParser();parser.add_argument('channel');parser.add_argument('--seconds',type=int,default=45);parser.add_argument('--failover',action='store_true');parser.add_argument('--keep-playing',action='store_true');args=parser.parse_args()
    assert adb('shell','getprop','ro.product.model').decode().strip()=='BRAVIA 4K UR3'
    out=ROOT/'private/global-tv-tests'/datetime.datetime.now().strftime('%Y%m%d-%H%M%S');out.mkdir(parents=True)
    adb('shell','am','force-stop',PKG)
    cmd=['shell','am','start','-W','-n',PKG+'/com.opentv.player.DiagnosticsActivity','--es','channel_id',args.channel]
    if args.failover:cmd += ['--ez','test_failover','true']
    start=time.monotonic();launch=adb(*cmd,timeout=35).decode();(out/'launch.txt').write_text(launch)
    samples=[]
    while time.monotonic()-start<args.seconds:
        time.sleep(5)
        try:
            data=json.loads(adb('shell','cat',REMOTE).decode())
            if data.get('channelId')==args.channel:samples.append(data)
        except (subprocess.SubprocessError,json.JSONDecodeError):pass
    if samples:
        (out/'samples.json').write_text(json.dumps(samples,ensure_ascii=False,indent=2))
        final=samples[-1];events=final.get('events',[])
        first=next((e for e in events if e['event']=='first_frame'),None)
        advances=any(b.get('positionMs',0)>a.get('positionMs',0)+1000 and b.get('renderedFrames',0)>a.get('renderedFrames',0)+10 for a,b in zip(samples,samples[1:]))
        summary={'channel':args.channel,'observedSeconds':round(time.monotonic()-start,1),'firstFrameMs':first.get('firstFrameMs') if first else None,'tuneToFirstFrameMs':first['elapsedMs']-final['startedElapsedMs'] if first else None,'decoder':final.get('decoder'),'width':final.get('width'),'height':final.get('height'),'isPlaying':final.get('isPlaying'),'renderedFrames':final.get('renderedFrames'),'droppedFrames':final.get('droppedFrames'),'positionAdvanced':advances,'sourceFailures':sum(e['event']=='source_failed' for e in events),'passed':bool(first and advances and final.get('isPlaying'))}
        (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)); print(json.dumps(summary,ensure_ascii=False),flush=True)
    else: print(json.dumps({'channel':args.channel,'passed':False,'reason':'no evidence'}),flush=True)
    (out/'screen.png').write_bytes(adb('exec-out','screencap','-p'))
    (out/'meminfo.txt').write_bytes(adb('shell','dumpsys','meminfo',PKG))
    if not args.keep_playing:adb('shell','input','keyevent','HOME')
    print('Evidence:',out,flush=True)
if __name__=='__main__':main()
