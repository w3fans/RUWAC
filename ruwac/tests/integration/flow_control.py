#!/usr/bin/env python3
"""Ctrl+S reaches the program in a RUWAC pane instead of freezing its output."""
import argparse,json,subprocess,tempfile,time
from pathlib import Path
from spike import Client,eventually
p=argparse.ArgumentParser();p.add_argument('--binary',required=True);p.add_argument('--evidence',type=Path,required=True);a=p.parse_args()
d=Path(tempfile.mkdtemp(prefix='fc-'));d.chmod(0o700);sock=d/'c.sock'
q=subprocess.Popen([a.binary,'--socket',str(sock),'serve'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
checks=[]
try:
    eventually(sock.exists)
    with Client(sock) as c:
        pane=c.call('session.create',{'name':'fc','argv':['/bin/bash','--norc','-i']})['pane']
        def text():return c.call('pane.capture',{'pane':pane,'lines':40})['text']
        time.sleep(.8)
        c.call('pane.sendText',{'pane':pane,'text':"stty -a | tr ' ' '\\n' | grep -x -- '-\\?ix\\(on\\|off\\)' | tr '\\n' ' '; echo\r"})
        eventually(lambda:'-ixon -ixoff' in text(),5);checks.append('new pane starts with -ixon -ixoff')
        c.call('pane.sendText',{'pane':pane,'text':'\x13'});time.sleep(.3)
        c.call('pane.sendText',{'pane':pane,'text':'\x07echo AFTER_CTRL_\x53\r'})
        eventually(lambda:'AFTER_CTRL_S\n' in text()+'\n' and text().count('AFTER_CTRL_S')>=2,5)
        checks.append('output continues after Ctrl+S without Ctrl+Q')
    (a.evidence/'flow-control.json').write_text(json.dumps({'status':'PASS','checks':checks},indent=2))
    print(f'Flow control PASS {len(checks)} checks')
finally:
    q.terminate();q.wait()
    import shutil;shutil.rmtree(d,ignore_errors=True)
