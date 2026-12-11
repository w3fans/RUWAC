#!/usr/bin/env python3
"""Native Ctrl+V PNG reception by a direct or nested generated local agent.
Run inside an owned Mutter/DBus fixture with independent clipboard ownership.
"""
import argparse,hashlib,json,os,shutil,subprocess,sys,tempfile,time
from pathlib import Path
from spike import Client,eventually
from PIL import Image
from gi.repository import Gio,GLib
p=argparse.ArgumentParser();p.add_argument('--binary',required=True);p.add_argument('--gui',required=True);p.add_argument('--engine',required=True);p.add_argument('--evidence',type=Path,required=True);p.add_argument('--mode',choices=['direct','nested'],default='nested');p.add_argument('--agent',choices=['codex','claude'],default='codex');a=p.parse_args()
assert os.environ.get('WAYLAND_DISPLAY')=='ruwac-test' and os.environ.get('RUWAC_TEST_MUTTER_INPUT')=='1'
root=Path(tempfile.mkdtemp(prefix='lni-',dir=Path(os.environ["XDG_RUNTIME_DIR"])));root.chmod(0o700)
for name in ['config','cache','data','stage']:(root/name).mkdir(mode=0o700)
env={**os.environ,'XDG_CONFIG_HOME':str(root/'config'),'XDG_CACHE_HOME':str(root/'cache'),'XDG_DATA_HOME':str(root/'data'),'GSETTINGS_BACKEND':'memory','GTK_USE_PORTAL':'0','GTK_A11Y':'none'}
headless={k:v for k,v in env.items()if k not in ['DISPLAY','WAYLAND_DISPLAY','XAUTHORITY']}
agent=root/a.agent;READY='GPT-' if a.agent=='codex' else 'shift+tab to cycle';shutil.copy2(sys.executable,agent);agent.chmod(0o700)
footer={'codex':"b'\\x1b[?2004hGPT-6.1-Sol\\r\\n> Ask Codex\\r\\n'",'claude':"'\\x1b[?2004h\\u276f \\r\\n  \\u23f5\\u23f5 auto mode on (shift+tab to cycle)\\r\\n'.encode()"}[a.agent]
receiver=root/'receiver.py';receiver.write_text("""FOOTER="""+footer+"""\nimport os,sys,tty\nfrom pathlib import Path\nassert not any(os.environ.get(k)for k in ['DISPLAY','WAYLAND_DISPLAY','XAUTHORITY'])\ntty.setraw(0);out=Path(sys.argv[1]);out.touch(mode=0o600)\nos.write(1,FOOTER)\nwith out.open('ab',buffering=0)as f:\n while True:\n  b=os.read(0,8192)\n  if not b:break\n  f.write(b)\n""")
processes=[];logs=[];sequence={};engines=[]
bus=Gio.bus_get_sync(Gio.BusType.SESSION,None);service='org.gnome.Mutter.RemoteDesktop';seat=None
def control(method,args=None):return bus.call_sync(service,seat,service+'.Session',method,args,None,Gio.DBusCallFlags.NONE,5000,None)
def key(code,down):control('NotifyKeyboardKeycode',GLib.Variant('(ub)',(code,down)))
def start(args,name,environment):
 log=(root/(name+'.log')).open('wb');logs.append(log);q=subprocess.Popen(args,env=environment,stdout=log,stderr=log);processes.append(q);return q
def rpc(sock,method,params=None):
 with Client(sock)as c:return c.call(method,params)
def command(who,action,timeout=8,**kw):
 n=sequence.get(who,0)+1;sequence[who]=n;temp=root/(who+'-request.tmp');temp.write_text(json.dumps({'seq':n,'action':action,**kw}));temp.replace(root/(who+'-request.json'))
 def response():
  try:x=json.loads((root/(who+'-response.json')).read_text());return x['result']if x['seq']==n else None
  except(OSError,ValueError):return None
 return eventually(response,timeout)
def focus(who):
 for _ in range(8):
  active=command('gui','inspect')['active']if who=='gui'else command('peer','input-probe')['active']
  if active:
   if who=='peer':
    before=command('peer','input-probe')['events'];key(194,True);key(194,False);eventually(lambda:command('peer','input-probe')['events']>before)
   else:key(42,True);key(42,False)
   time.sleep(.1)
   if who=='gui':command('gui','focus-view',view=command('gui','inspect')['selected_tab'])
   return
  key(56,True);key(15,True);key(15,False);key(56,False);time.sleep(.2)
 raise AssertionError('Isolated compositor focus unavailable')
try:
 seat=bus.call_sync(service,'/org/gnome/Mutter/RemoteDesktop',service,'CreateSession',None,None,Gio.DBusCallFlags.NONE,5000,None).unpack()[0];control('Start');control('NotifyPointerMotionRelative',GLib.Variant('(dd)',(1.,1.)));key(194,True);key(194,False)
 inner=root/'inner.sock';outer=root/'outer.sock'
 for name,sock in [('inner',inner),('outer',outer)]:
  server=start([a.engine,'--socket',str(sock),'serve'],name,headless);engines.append((sock,server));eventually(sock.exists)
 receipt=root/'agent.bin';session=rpc(inner,'session.create',{'name':'Generated displayless '+a.agent,'argv':[str(agent),str(receiver),str(receipt)]});rpc(inner,'pane.wait',{'pane':session['pane'],'contains':READY,'timeout_ms':5000});agent_pid=rpc(inner,'job.query',{'pane':session['pane']})['foreground']['pid'];agent_start=Path(f'/proc/{agent_pid}/stat').read_text().rsplit(') ',1)[1].split()[19]
 gui_socket=outer if a.mode=='nested' else inner
 selected=session
 if a.mode=='nested':
  selected=rpc(outer,'session.create',{'name':'Local nested TUI','argv':[a.binary,'--socket',str(inner),'attach','--session',session['session']]})
  rpc(outer,'pane.wait',{'pane':selected['pane'],'contains':READY,'timeout_ms':5000})
 other_file=root/'ordinary.bin'
 ordinary=rpc(gui_socket,'session.create',{'name':'Ordinary terminal','argv':[sys.executable,str(receiver),str(other_file)]})
 rpc(gui_socket,'pane.wait',{'pane':ordinary['pane'],'contains':READY,'timeout_ms':5000})
 window=start([a.gui,'--socket',str(gui_socket),'--session',selected['session'],'--session',ordinary['session'],'--fixture-dir',str(root),'--staging-dir',str(root/'stage')],'gui',env)
 peer_script=Path(__file__).resolve().parents[1]/'fixtures/desktop_clipboard.py';peer=start(['python3',str(peer_script),str(root)],'peer',env);eventually(lambda:(root/'peer-ready.json').exists());eventually(lambda:command('gui','inspect')['tabs']==2,20)
 command('gui','tab-select',tab=0)
 eventually(lambda:command('gui','inspect')['drawn'][0]>0,20)
 image=root/'generated.png';Image.new('RGB',(16,12),'#5a1636').save(image);image.chmod(0o600);digest=hashlib.sha256(image.read_bytes()).hexdigest()
 def diagnostic(label):
  (root/(label+'.json')).write_text(json.dumps({'agent_hex':receipt.read_bytes().hex(),'gui':command('gui','inspect'),'peer':command('peer','inspect'),'outer_job':rpc(gui_socket,'job.query',{'pane':selected['pane']}),'outer_frame':rpc(gui_socket,'pane.capture',{'pane':selected['pane'],'lines':40})},indent=2)+'\n')
 diagnostic('before-focus')
 focus('peer');command('peer','set-png',file='generated.png');focus('gui');diagnostic('before-paste')
 for code,state in ((29,True),(47,True),(47,False),(29,False)):
  key(code,state)
 time.sleep(.3);diagnostic('after-paste')
 def attached():
  data=receipt.read_bytes()
  assert b'\x16' not in data, 'Native Ctrl+V reached the local agent without attaching the clipboard PNG'
  if not data.startswith(b'\x1b[200~')or not data.endswith(b'\x1b[201~'):return False
  assert data.count(b'\x1b[200~')==data.count(b'\x1b[201~')==1
  path=Path(data[6:-6].decode());assert path.is_file()and hashlib.sha256(path.read_bytes()).hexdigest()==digest;assert path.stat().st_mode&0o777==0o600
  return str(path)
 staged=eventually(attached,10)
 assert b'\r'not in receipt.read_bytes()and b'\n'not in receipt.read_bytes()
 assert rpc(inner,'job.query',{'pane':session['pane']})['foreground']['pid']==agent_pid and Path(f'/proc/{agent_pid}/stat').read_text().rsplit(') ',1)[1].split()[19]==agent_start
 assert not any(row.startswith((b'DISPLAY=',b'WAYLAND_DISPLAY=',b'XAUTHORITY='))for row in Path(f'/proc/{agent_pid}/environ').read_bytes().split(b'\0'))
 assert other_file.read_bytes()==b''
 agent_bytes=receipt.read_bytes()
 command('gui','tab-select',tab=1);command('gui','focus-view',view=1)
 for code,state in ((29,True),(47,True),(47,False),(29,False),(45,True),(45,False)):
  key(code,state)
 eventually(lambda:other_file.read_bytes()==b'\x16x',5)
 assert receipt.read_bytes()==agent_bytes
 image_case = f'LOCAL-PNG-{a.agent.upper()}-{a.mode.upper()}'
 text = b'generated explicit paste'
 (root/'generated.txt').write_bytes(text)
 focus('peer');command('peer','set-text',file='generated.txt')
 focus('gui');command('gui','focus-view',view=1)
 for code,state in ((29,True),(42,True),(47,True),(47,False),(42,False),(29,False)):
  key(code,state)
 expected = b'\x16x\x1b[200~'+text+b'\x1b[201~'
 eventually(lambda:other_file.read_bytes()==expected,5)
 assert receipt.read_bytes()==agent_bytes
 cases = [
  {'id':image_case,'status':'PASS','observations':{
   'keyboard_route':'mutter','path_count':1,'submitted':False,'decoy_bytes_during_image':0,
   'source_png_sha256':digest,'staged_png_sha256':hashlib.sha256(Path(staged).read_bytes()).hexdigest(),
   'foreground_preserved':True}},
  {'id':'NATIVE-ORDINARY-CTRL-V-PNG','status':'PASS','observations':{
   'keyboard_route':'mutter','received_hex':expected[:2].hex(),'draft_preserved':True}},
  {'id':'NATIVE-EXPLICIT-TEXT-PASTE','status':'PASS','observations':{
   'keyboard_route':'mutter','received_hex':other_file.read_bytes()[2:].hex(),
   'expected_hex':expected[2:].hex(),'draft_preserved':True}},
 ]
 result={'status':'PASS','cases':cases,'scope':'Mutter input, GDK clipboard, real PTYs, generated consumers',
         'cli_sha256':hashlib.sha256(Path(a.binary).read_bytes()).hexdigest(),
         'gui_sha256':hashlib.sha256(Path(a.gui).read_bytes()).hexdigest(),
         'engine_sha256':hashlib.sha256(Path(a.engine).read_bytes()).hexdigest()}
 (root/'acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
 print('Native local Ctrl+V PASS',image_case,flush=True)
finally:
 if seat:
  try:control('Stop')
  except Exception:pass
 for q in reversed(processes):
  if q.poll() is None:
   if any(q is x for _,x in engines):
    sock=next(sock for sock,x in engines if x is q)
    try:rpc(sock,'daemon.stop')
    except Exception:q.terminate()
   else:q.terminate()
   try:q.wait(timeout=8)
   except subprocess.TimeoutExpired:q.kill();q.wait(timeout=3)
 for log in logs:log.close()
 destination=a.evidence/root.name;destination.mkdir(mode=0o700)
 for item in root.rglob('*'):
  target=destination/item.relative_to(root)
  if item.is_dir():target.mkdir(mode=0o700,exist_ok=True)
  elif item.is_file()and not item.is_symlink():target.parent.mkdir(mode=0o700,parents=True,exist_ok=True);shutil.copy2(item,target)
 assert root.parent==Path(os.environ["XDG_RUNTIME_DIR"])and root.name.startswith('lni-')and not root.is_symlink();shutil.rmtree(root)
