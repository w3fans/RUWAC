#!/usr/bin/env python3
"""Native Ctrl+V PNG reception by a direct or nested generated local agent.
Run inside an owned Mutter/DBus fixture with independent clipboard ownership.
"""
import argparse,hashlib,json,os,shlex,shutil,signal,subprocess,sys,tempfile,time
from pathlib import Path
from spike import Client,eventually
from native_controls_actions import click_widget, controls_click
from PIL import Image
from gi.repository import Gio,GLib
p=argparse.ArgumentParser();p.add_argument('--binary',required=True);p.add_argument('--gui',required=True);p.add_argument('--engine',required=True);p.add_argument('--evidence',type=Path,required=True);p.add_argument('--mode',choices=['direct','nested'],default='nested');p.add_argument('--configured-paste',action='store_true');p.add_argument('--agent',choices=['codex','claude','kimi'],default='codex');p.add_argument('--replace-foreground',action='store_true');p.add_argument('--controls-attach',action='store_true');a=p.parse_args()
assert a.agent != 'kimi' or a.controls_attach and not a.configured_paste
assert not a.replace_foreground or (a.mode=='direct' and a.agent=='codex' and not a.configured_paste)
assert os.environ.get('WAYLAND_DISPLAY')=='ruwac-test' and os.environ.get('RUWAC_TEST_MUTTER_INPUT')=='1'
root=Path(tempfile.mkdtemp(prefix='lni-',dir=Path(os.environ["XDG_RUNTIME_DIR"])));root.chmod(0o700)
for name in ['config','cache','data','stage']:(root/name).mkdir(mode=0o700)
env={**os.environ,'XDG_CONFIG_HOME':str(root/'config'),'XDG_CACHE_HOME':str(root/'cache'),'XDG_DATA_HOME':str(root/'data'),'GSETTINGS_BACKEND':'memory','GTK_USE_PORTAL':'0','GTK_A11Y':'none'}
env.pop('RUWAC_SHORTCUTS',None)
if a.configured_paste:
 env['RUWAC_SHORTCUTS']=json.dumps({'paste':'<Control><Shift>Insert'})
headless={k:v for k,v in env.items()if k not in ['DISPLAY','WAYLAND_DISPLAY','XAUTHORITY']}
agent=root/a.agent;shutil.copy2(sys.executable,agent);agent.chmod(0o700)
READY={'codex':'GPT-','claude':'shift+tab to cycle','kimi':'context: 0%'}[a.agent]
footer={'codex':"b'\\x1b[?2004hGPT-6.1-Sol\\r\\n> Ask Codex\\r\\n'",'claude':"'\\x1b[?2004h\\u276f \\r\\n  \\u23f5\\u23f5 auto mode on (shift+tab to cycle)\\r\\n'.encode()",'kimi':"b'\\x1b[?2004hcontext: 0%\\r\\n'"}[a.agent]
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
def offer_text(payload):
 (root/'generated.txt').write_bytes(payload)
 focus('peer')
 offer=command('peer','set-text',file='generated.txt')
 expected=hashlib.sha256(payload).hexdigest()
 assert offer['sha256']==expected and offer['mime']=='text/plain;charset=utf-8'
 formats=command('peer','inspect')['formats']
 assert any(item.startswith('text/plain') for item in formats) and not any(item.startswith('image/') for item in formats)
 focus('gui')
 assert command('gui','read-text')['sha256']==expected
 return expected
try:
 seat=bus.call_sync(service,'/org/gnome/Mutter/RemoteDesktop',service,'CreateSession',None,None,Gio.DBusCallFlags.NONE,5000,None).unpack()[0];control('Start');control('NotifyPointerMotionRelative',GLib.Variant('(dd)',(1.,1.)));key(194,True);key(194,False)
 inner=root/'inner.sock';outer=root/'outer.sock'
 for name,sock in [('inner',inner),('outer',outer)]:
  environment=env if a.agent=='kimi' and name=='inner' else headless
  server=start([a.engine,'--socket',str(sock),'serve'],name,environment);engines.append((sock,server));eventually(sock.exists)
 receipt=root/'agent.bin'
 replacement=root/'replacement.bin'
 fixture=Path(__file__).resolve().parents[1]/'fixtures/kimi_clipboard_receiver.py' if a.agent=='kimi' else receiver
 agent_argv=[str(agent),str(fixture),str(receipt)]
 if a.replace_foreground:
  second_argv=[str(agent),str(receiver),str(replacement)]
  agent_argv=['/usr/bin/bash','--noprofile','--norc','-mic',
              shlex.join(agent_argv)+'; '+shlex.join(second_argv)]
 session=rpc(inner,'session.create',{'name':'Generated displayless '+a.agent,'argv':agent_argv})
 rpc(inner,'pane.wait',{'pane':session['pane'],'contains':READY,'timeout_ms':5000})
 agent_pid=rpc(inner,'job.query',{'pane':session['pane']})['foreground']['pid']
 agent_start=Path(f'/proc/{agent_pid}/stat').read_text().rsplit(') ',1)[1].split()[19]
 gui_socket=outer if a.mode=='nested' else inner
 selected=session
 if a.mode=='nested':
  selected=rpc(outer,'session.create',{'name':'Local nested TUI','argv':[a.binary,'--socket',str(inner),'attach','--session',session['session']]})
  rpc(outer,'pane.wait',{'pane':selected['pane'],'contains':READY,'timeout_ms':5000})
 other_file=root/'ordinary.bin'
 ordinary_fixture=Path(__file__).resolve().parents[1]/'fixtures/receiver.py' if a.agent=='kimi' else receiver
 ordinary=rpc(gui_socket,'session.create',{'name':'Ordinary terminal','argv':[sys.executable,str(ordinary_fixture),str(other_file)]})
 ordinary_ready='RUWAC_RECEIVER_READY' if a.agent=='kimi' else READY
 rpc(gui_socket,'pane.wait',{'pane':ordinary['pane'],'contains':ordinary_ready,'timeout_ms':5000})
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
 if a.agent=='kimi':
  cases=[]
  for count,case,input_route in (
      (1,f'LOCAL-PNG-KIMI-{a.mode.upper()}','mutter-ctrl-v'),
      (2,f'CONTROLS-PNG-KIMI-{a.mode.upper()}','mutter-controls-click')):
   if count==2:
    controls_click(command,control,'attach-terminal-png')
   copied=root/f'agent-clipboard-{count}.png'
   eventually(copied.exists,10)
   consumed=hashlib.sha256(copied.read_bytes()).hexdigest()
   assert consumed==digest
   assert receipt.read_bytes()==b'\x16'*count and other_file.read_bytes()==b''
   foreground=rpc(inner,'job.query',{'pane':session['pane']})['foreground']['pid']
   assert foreground==agent_pid
   assert Path(f'/proc/{foreground}/stat').read_text().rsplit(') ',1)[1].split()[19]==agent_start
   cases.append({'id':case,'status':'PASS','observations':{
      'input_route':input_route,'provider_clipboard':'wayland-image/png',
      'source_png_sha256':digest,'consumed_png_sha256':consumed,
      'key_hex':'16','decoy_bytes':0,'submitted':False,'original_foreground':True}})
  before=receipt.read_bytes()
  staged_before=set((root/'stage').rglob('*.png'))
  consumed_before=set(root.glob('agent-clipboard-*.png'))
  text_sha=offer_text(b'generated text-only clipboard')
  (root/'expect-text-only').touch()
  for code,state in ((29,True),(47,True),(47,False),(29,False)):
   key(code,state)
  # wl-paste briefly takes keyboard focus on this compositor to read the
  # clipboard. A key typed meanwhile would reach its window, not the agent.
  eventually((root/'text-clipboard-verified').exists,8)
  focus('gui')
  for state in (True,False):
   key(45,state)
  eventually(lambda:receipt.read_bytes()==before+b'\x16x',8)
  staged_after=set((root/'stage').rglob('*.png'))
  assert staged_after==staged_before and set(root.glob('agent-clipboard-*.png'))==consumed_before
  assert other_file.read_bytes()==b''
  foreground=rpc(inner,'job.query',{'pane':session['pane']})['foreground']['pid']
  assert foreground==agent_pid
  assert Path(f'/proc/{foreground}/stat').read_text().rsplit(') ',1)[1].split()[19]==agent_start
  cases.append({'id':f'LOCAL-TEXT-CTRL-V-KIMI-{a.mode.upper()}','status':'PASS','observations':{
      'keyboard_route':'mutter','received_hex':receipt.read_bytes()[len(before):].hex(),
      'decoy_bytes':len(other_file.read_bytes()),'new_staged_files':len(staged_after-staged_before),
      'foreground_preserved':True,'text_only_clipboard_observed':True,'clipboard_text_sha256':text_sha}})
  (root/'acceptance.json').write_text(json.dumps({'status':'PASS','cases':cases,
      'scope':'Mutter input, GDK owner, real PTY, generated Kimi clipboard consumer'},indent=2)+'\n')
  print(f'Native Kimi Controls PASS {a.mode}',flush=True)
  sys.exit(0)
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
 controls_cases = []
 if a.controls_attach:
  eventually(lambda: not command('gui', 'ssh-image-paste')['pending'], 8)
  existing = set((root/'stage').rglob('*.png'))
  controls_click(command, control, 'stage-terminal-png')
  message = eventually(lambda: text if (text := command('gui', 'inspect')['status']).startswith('PNG staged:') else None)
  assert '16×12' in message and f'{image.stat().st_size} bytes' in message
  (file,) = set((root/'stage').rglob('*.png')) - existing
  assert file.read_bytes() == image.read_bytes()
  click_widget(command, control, 'Copy file path')
  focus('peer')
  copied = command('peer', 'read-text')
  expected_path = os.fsencode(file)
  assert copied.get('bytes') == len(expected_path)
  assert copied.get('sha256') == hashlib.sha256(expected_path).hexdigest()
  before = receipt.read_bytes()
  controls_case = f'CONTROLS-PNG-{a.agent.upper()}-{a.mode.upper()}'
  def controls_path():
   added = receipt.read_bytes()[len(before):]
   if not added.endswith(b'\x1b[201~'):
    return None
   assert added.startswith(b'\x1b[200~') and added.count(b'\x1b[200~') == added.count(b'\x1b[201~') == 1
   assert b'\r' not in added and b'\n' not in added
   return Path(added[6:-6].decode())
  replacement_offer = command('peer', 'set-png', file='generated.png')
  phase = 'replace-text-clipboard-with-png'
  try:
   assert replacement_offer['accepted'] is True and replacement_offer['sha256'] == digest
   # The peer still owns keyboard focus while publishing its replacement.
   # Confirm the offer there and in the desktop before native Controls input.
   eventually(lambda: 'image/png' in command('peer', 'inspect')['formats'], 5)
   focus('gui')
   eventually(lambda: command('gui', 'ssh-image-paste')['image_offer'], 5)
   phase = 'acknowledge-delivery-warning'
   history = rpc(inner, 'pane.capture', {'pane': session['pane']})['text']
   controls_click(command, control, 'clear-terminal-message')
   eventually(lambda: command('gui', 'inspect')['status'] == 'Delivery warning acknowledged')
   assert rpc(inner, 'pane.capture', {'pane': session['pane']})['text'] == history
   assert command('gui', 'ssh-image-paste')['image_offer'], 'Acknowledgment changed the image offer'
   phase = 'activate-controls'
   controls_click(command, control, 'attach-terminal-png')
   phase = 'receive-attachment'
   attached_file = eventually(controls_path, 10)
  except AssertionError:
   failure = {'id': controls_case, 'status': 'FAIL', 'observations': {
       'phase': phase, 'input_route': 'mutter-controls-click',
       'added_foreground_bytes': len(receipt.read_bytes()) - len(before),
       'decoy_bytes': other_file.stat().st_size,
       'replacement_accepted': replacement_offer['accepted'],
       'staged_png_count': len(list((root / 'stage').rglob('*.png')))}}
   failure_path = root / 'acceptance.json'
   failure_path.write_text(json.dumps({'status': 'FAIL', 'cases': [failure]}, indent=2) + '\n')
   try:
    paste_state = command('gui', 'ssh-image-paste', timeout=2)
    failure['observations'].update(pending=paste_state['pending'], image_offer=paste_state['image_offer'],
        delivery_status=paste_state['status'].replace(str(root), '<fixture>'))
    failure_path.write_text(json.dumps({'status': 'FAIL', 'cases': [failure]}, indent=2) + '\n')
   except (AssertionError, KeyError, OSError):
    pass
   print(json.dumps(failure), flush=True)
   raise
  if a.agent == 'codex' and a.mode == 'direct':
   controls_cases.extend([
    {'id':'CONTROLS-STAGE-PNG', 'status':'PASS', 'observations':{
     'input_route':'mutter-controls-click', 'source_png_sha256':digest,
     'staged_png_sha256':hashlib.sha256(file.read_bytes()).hexdigest(),
     'dimensions_visible':True, 'byte_count_visible':True, 'staged_path_copied':True}},
    {'id':'CONTROLS-CLEAR-MESSAGE', 'status':'PASS', 'observations':{
     'input_route':'mutter-controls-click', 'acknowledgment_visible':True, 'history_preserved':True}},
   ])
  assert other_file.read_bytes() == b''
  attached_digest = hashlib.sha256(attached_file.read_bytes()).hexdigest()
  assert attached_digest == digest
  controls_cases.append({'id': controls_case, 'status':'PASS',
                         'observations': {'submitted':False, 'decoy_bytes':0, 'path_count':1,
                                          'input_route':'mutter-controls-click',
                                          'source_png_sha256':digest, 'staged_png_sha256':attached_digest}})
 agent_bytes=receipt.read_bytes()
 command('gui','tab-select',tab=1);command('gui','focus-view',view=1)
 for code,state in ((29,True),(47,True),(47,False),(29,False),(45,True),(45,False)):
  key(code,state)
 eventually(lambda:other_file.read_bytes()==b'\x16x',5)
 assert receipt.read_bytes()==agent_bytes
 image_case = f'LOCAL-PNG-{a.agent.upper()}-{a.mode.upper()}'
 text = b'generated explicit paste'
 text_sha=offer_text(text)
 # An eligible foreground agent still receives the literal key with text
 # alone in the clipboard. Neither attachment nor desktop paste may run.
 command('gui','tab-select',tab=0)
 command('gui','focus-view',view=0)
 staged_before=set((root/'stage').rglob('*.png'))
 for code,state in ((29,True),(47,True),(47,False),(29,False),(45,True),(45,False)):
  key(code,state)
 eventually(lambda:receipt.read_bytes()==agent_bytes+b'\x16x',5)
 text_only_received=receipt.read_bytes()[len(agent_bytes):]
 assert other_file.read_bytes()==b'\x16x'
 assert set((root/'stage').rglob('*.png'))==staged_before
 assert rpc(inner,'job.query',{'pane':session['pane']})['foreground']['pid']==agent_pid
 agent_bytes=receipt.read_bytes()
 command('gui','tab-select',tab=1);command('gui','focus-view',view=1)
 paste_key=110 if a.configured_paste else 47
 for code,state in ((29,True),(42,True),(paste_key,True),(paste_key,False),(42,False),(29,False)):
  key(code,state)
 expected = b'\x16x\x1b[200~'+text+b'\x1b[201~'
 eventually(lambda:other_file.read_bytes()==expected,5)
 assert receipt.read_bytes()==agent_bytes
 cases = [
  {'id':image_case,'status':'PASS','observations':{
   'keyboard_route':'mutter','path_count':1,'submitted':False,'decoy_bytes_during_image':0,
   'source_png_sha256':digest,'staged_png_sha256':hashlib.sha256(Path(staged).read_bytes()).hexdigest(),
   'foreground_preserved':True}},
  {'id':f'LOCAL-TEXT-CTRL-V-{a.agent.upper()}-{a.mode.upper()}','status':'PASS','observations':{
   'keyboard_route':'mutter','received_hex':text_only_received.hex(),
   'decoy_bytes':0,'new_staged_files':0,'foreground_preserved':True,'clipboard_text_sha256':text_sha}},
  {'id':'NATIVE-ORDINARY-CTRL-V-PNG','status':'PASS','observations':{
   'keyboard_route':'mutter','received_hex':expected[:2].hex(),'draft_preserved':True}},
  {'id':'NATIVE-CONFIGURED-PASTE' if a.configured_paste else 'NATIVE-EXPLICIT-TEXT-PASTE','status':'PASS','observations':{
   'keyboard_route':'mutter','received_hex':other_file.read_bytes()[2:].hex(),
   'expected_hex':expected[2:].hex(),'draft_preserved':True}},
 ]
 cases.extend(controls_cases)
 if a.agent=='codex' and a.mode=='direct':
  malformed=root/'malformed.png'
  malformed.write_bytes(b'generated invalid signature')
  staged_before=set((root/'stage').rglob('*.png'))
  focus('peer');command('peer','set-png',file=malformed.name)
  command('gui','tab-select',tab=0);focus('gui')
  for code,state in ((29,True),(47,True),(47,False),(29,False)):
   key(code,state)
  eventually(lambda:'Invalid PNG signature' in command('gui','inspect')['status'],5)
  assert receipt.read_bytes()==agent_bytes and other_file.read_bytes()==expected
  assert set((root/'stage').rglob('*.png'))==staged_before
  cases.append({'id':'NATIVE-MALFORMED-PNG','status':'PASS','observations':{
   'keyboard_route':'mutter','draft_unchanged':True,'new_staged_files':0,'reported_invalid_png':True}})

  focus('peer');command('peer','set-png',file=image.name);focus('gui')
  for code,state in ((29,True),(42,True),(47,True),(47,False),(42,False),(29,False)):
   key(code,state)
  def explicit_attachment():
   added=receipt.read_bytes()[len(agent_bytes):]
   if not added.startswith(b'\x1b[200~') or not added.endswith(b'\x1b[201~'):
    return None
   assert added.count(b'\x1b[200~')==added.count(b'\x1b[201~')==1
   assert b'\r' not in added and b'\n' not in added
   return Path(added[6:-6].decode())
  explicit_path=eventually(explicit_attachment,10)
  explicit_digest=hashlib.sha256(explicit_path.read_bytes()).hexdigest()
  assert explicit_digest==digest and other_file.read_bytes()==expected
  cases.append({'id':'NATIVE-EXPLICIT-PNG-PASTE','status':'PASS','observations':{
   'keyboard_route':'mutter','path_count':1,'submitted':False,
   'source_png_sha256':digest,'staged_png_sha256':explicit_digest}})
 if a.replace_foreground:
  original_bytes=receipt.read_bytes()
  command('peer','quit');peer.wait(timeout=5)
  delayed_source=peer_script.with_name('delayed_png_offer.c')
  delayed_binary=root/'delayed-png-offer'
  flags=subprocess.check_output(['pkg-config','--cflags','--libs','gtk4'],text=True)
  subprocess.run(['cc','-Wall','-Wextra','-Werror','-o',str(delayed_binary),str(delayed_source),
                  *shlex.split(flags)],check=True)
  delayed=start([str(delayed_binary),str(root)],'delayed-png-peer',{**env,'G_DEBUG':'fatal-criticals'})
  def establish_delayed_offer():
   if delayed.poll() is not None:
    diagnostic_log=(root/'delayed-png-peer.log').read_text(errors='replace')
    raise AssertionError(f'Delayed PNG provider exited ({delayed.returncode}): {diagnostic_log[-4096:]}')
   key(194,True);key(194,False)
   time.sleep(.15)
   if (root/'delayed-png-offered').exists():return True
   key(56,True);key(15,True);key(15,False);key(56,False)
   time.sleep(.2)
   return False
  eventually(establish_delayed_offer,8)
  focus('gui')
  for code,state in ((29,True),(47,True),(47,False),(29,False)):
   key(code,state)
  eventually((root/'png-read-started').exists,4)
  assert Path(f'/proc/{agent_pid}/exe').resolve(strict=True)==agent
  assert rpc(inner,'job.query',{'pane':session['pane']})['foreground']['pid']==agent_pid
  handle=os.pidfd_open(agent_pid)
  try:
   signal.pidfd_send_signal(handle,signal.SIGKILL)
  finally:
   os.close(handle)
  eventually(replacement.exists,4)
  new_pid=rpc(inner,'job.query',{'pane':session['pane']})['foreground']['pid']
  assert new_pid!=agent_pid and Path(f'/proc/{new_pid}/exe').resolve(strict=True)==agent
  (root/'release-png').touch()
  eventually((root/'png-released').exists,4)
  eventually(lambda:command('gui','inspect')['status'].startswith('Image attachment target changed.'),8)
  assert receipt.read_bytes()==original_bytes and replacement.read_bytes()==b''
  assert other_file.read_bytes()==expected and delayed.poll() is None
  assert command('gui','inspect')['target']==session['pane']
  cases.append({'id':'LOCAL-PNG-FOREGROUND-REPLACEMENT','status':'PASS','observations':{
   'keyboard_route':'mutter','original_bytes':0,'replacement_bytes':0,'decoy_bytes':0,
   'foreground_replaced':True,'reported_foreground_change':True}})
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
