#!/usr/bin/env python3
"""Mapped sidebar capability filters; generated inventory, no connections."""
import argparse,hashlib,json,os,subprocess,tempfile,time
from pathlib import Path
from gi.repository import Gio, GLib
from spike import Client, eventually
p=argparse.ArgumentParser();p.add_argument('--binary',required=True);p.add_argument('--gui',required=True);p.add_argument('--evidence',type=Path,required=True);a=p.parse_args()
assert os.environ.get('WAYLAND_DISPLAY','').startswith('ruwac-')
root=Path(tempfile.mkdtemp(prefix='machine-filters-',dir=a.evidence));root.chmod(0o700)
env={**os.environ,'GTK_A11Y':'none','GSETTINGS_BACKEND':'memory','SHELL':'/bin/bash'}
for key,name in [('HOME','home'),('XDG_CONFIG_HOME','config'),('XDG_DATA_HOME','data'),('XDG_CACHE_HOME','cache')]:
 env[key]=str(root/name);Path(env[key]).mkdir(mode=0o700)
profile=Path(env['XDG_CONFIG_HOME'])/'RUWAC/machines.json';profile.parent.mkdir(mode=0o700)
def item(i,machine,protocol,codex='',claude='',favorite=False,recent=0):
 return dict(id='endpoint_demo'+str(i),machine_id='machine_demo'+str(machine),name='Generated '+str(machine),group='Generated',protocol=protocol,server='127.0.0.1',username='',secret_reference='',favorite=favorite,last_used=recent,tags=[],preferences=dict(codex_command=codex,claude_command=claude))
items=[item(0,0,'RDP',favorite=True),item(1,1,'SSH',recent=20),item(2,2,'RDP'),item(3,2,'SSH',codex='codex resume --all'),item(4,3,'SSH',claude='claude --resume'),item(5,4,'SSH',codex='codex resume --all',claude='claude --resume')]
items[1].update(name='Generated sourcebox',server='fixture-primary')
items[3]['server']='st-secondary'
profile.write_text(json.dumps(dict(schema=1,items=items,groups=[])));profile.chmod(0o600)
# Keep the fixture socket short even when the evidence archive is deeply nested.
sockets = tempfile.TemporaryDirectory(prefix='mfs-', dir=os.environ.get('RUWAC_VERIFICATION_TMP', '/tmp'))
sock=Path(sockets.name)/'control.sock';fixture=root/'fixture';fixture.mkdir(mode=0o700);children=[];seq=0
seat=None

def start(args,name):
 log=(root/(name+'.log')).open('w');child=subprocess.Popen(args,env=env,stdout=log,stderr=log);children.append((child,log))
def command(action,**kw):
 global seq
 seq+=1;tmp=fixture/'request.tmp';tmp.write_text(json.dumps(dict(seq=seq,action=action,**kw)));tmp.replace(fixture/'gui-request.json')
 def read():
  try:
   q=json.loads((fixture/'gui-response.json').read_text());return q['result']if q['seq']==seq else None
  except(OSError,ValueError):return None
 return eventually(read,12)
try:
 start([a.binary,'--socket',str(sock),'serve'],'daemon');eventually(sock.exists)
 with Client(sock) as daemon:
  terminal=daemon.call('session.create',{'name':'Generated machine search seat','argv':['/usr/bin/sleep','300']})
 start([a.gui,'--new-instance','--socket',str(sock),'--session',terminal['session'],
        '--show-machines','--fixture-dir',str(fixture)],'gui')
 eventually(lambda:command('inspect').get('target'),20)
 command('chrome',width=1100,height=800,collapse=False)
 baseline=profile.read_bytes();checks=[]
 for mode,count in [(0,5),(1,1),(2,1),(3,2),(4,4),(5,2),(6,2),(0,5)]:
  info=command('host-shortcuts',fields={'machine-sidebar-filter':mode})
  assert any(w['name']=='machine-sidebar-filter'and w.get('selected')==mode for w in info['widgets']),info
  result=eventually(lambda:(q if (q:=command('profiles'))['rows']==count else None))
  checks.append(dict(mode=mode,rows=result['rows'],labels=result['labels']))
 command('host-shortcuts',fields={'machine-sidebar-filter':5})
 assert eventually(lambda:(q if(q:=command('profiles',search='Generated 2'))['rows']==1 else None))
 assert eventually(lambda:(q if(q:=command('profiles',search='Generated 0'))['rows']==0 else None))
 assert eventually(lambda:(q if(q:=command('profiles',search=''))['rows']==2 else None))
 assert profile.read_bytes()==baseline,'Filtering must not write inventory'
 # Submit actual Mutter input to the editor and search field. Only setup and
 # the deliberate Save use the existing private fixture interface.
 bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
 service='org.gnome.Mutter.RemoteDesktop'
 seat=bus.call_sync(service,'/org/gnome/Mutter/RemoteDesktop',service,'CreateSession',None,None,
                   Gio.DBusCallFlags.NONE,5000,None).unpack()[0]
 def input_event(method,params=None):
  bus.call_sync(service,seat,service+'.Session',method,params,None,Gio.DBusCallFlags.NONE,5000,None)
 def key(code,down):
  input_event('NotifyKeyboardKeycode',GLib.Variant('(ub)',(code,down)))
  time.sleep(.04)
 def tap(code):
  key(code,True);key(code,False)
 def chord(modifier,code):
  key(modifier,True);tap(code);key(modifier,False)
 input_event('Start');tap(194)
 command('chrome',maximized=True);eventually(lambda:command('chrome')['maximized'])
 command('sidebar-shell',shown=False);command('focus-view')
 input_event('NotifyPointerMotionRelative',GLib.Variant('(dd)',(-10000.,-10000.)))
 input_event('NotifyPointerMotionRelative',GLib.Variant('(dd)',(350.,240.)))
 input_event('NotifyPointerButton',GLib.Variant('(ib)',(272,True)))
 input_event('NotifyPointerButton',GLib.Variant('(ib)',(272,False)))
 eventually(lambda:command('inspect')['active'])
 command('host-shortcuts',fields={'machine-sidebar-filter':0})
 keyboard_cases=[]
 def record(case, **observations):
  keyboard_cases.append(dict(id=case,status='PASS',observations=dict(keyboard_route='mutter',**observations)))
 def inventory_digest():
  return hashlib.sha256(profile.read_bytes()).hexdigest()
 initial_digest=hashlib.sha256(baseline).hexdigest()
 chord(56,50);eventually(lambda:command('sidebar-shell')['shown'])
 tap(31);tap(20)
 eventually(lambda:command('profiles')['rows']==1)
 search_match=command('profiles')['labels'][0]
 assert 'st-secondary' in search_match
 assert profile.read_bytes()==baseline,'Alt+M search wrote the saved inventory'
 record('ALT-M-SEARCH-PRESERVES-SAVED-HOST',query_reached_search='st-secondary' in search_match,
        inventory_before_sha256=initial_digest,inventory_after_sha256=inventory_digest())
 assert command('profiles',search='sourcebox')['rows']==1
 command('profile-editor',operation='edit',response='keep')
 eventually(lambda:command('profile-editor',operation='layout')['dialogs'])
 tap(15);chord(29,30)  # Focus Host and select its text without changing the draft.
 chord(56,50);tap(31);tap(20)
 editor_closed=eventually(lambda:not command('profile-editor',operation='layout')['dialogs'])
 search_match=eventually(lambda:(q if (q:=command('profiles'))['rows']==1 and 'st-secondary' in q['labels'][0] else None))
 assert profile.read_bytes()==baseline,'Search redirected from the editor saved a hostname'
 record('ALT-M-FROM-CLEAN-EDITOR-SEARCHES-WITHOUT-RETARGETING',editor_closed=editor_closed,
        query_reached_search='st-secondary' in search_match['labels'][0],inventory_before_sha256=initial_digest,
        inventory_after_sha256=inventory_digest())
 assert command('profiles',search='sourcebox')['rows']==1
 editor=command('profile-editor',operation='edit',response='keep',fields={'0':'Draft alias'})
 assert editor['applied']
 eventually(lambda:command('profile-editor',operation='layout')['dialogs'])
 tap(15);chord(29,30)
 chord(56,50);tap(31);tap(20);tap(57);tap(28)  # Space and Enter must not activate a dialog action.
 editor_remained_open=bool(command('profile-editor',operation='layout')['dialogs'])
 assert editor_remained_open,'Pending edits were dismissed'
 assert profile.read_bytes()==baseline,'Pending edits were saved without Save'
 before_save=inventory_digest()
 command('profile-editor',operation='update',response='save')
 saved=next(row for row in json.loads(profile.read_text())['items'] if row['id']==items[1]['id'])
 assert saved['name']=='Draft alias' and saved['server']=='fixture-primary',saved
 record('ALT-M-FROM-DIRTY-EDITOR-PROTECTS-HOST-AND-KEEPS-DRAFT',editor_remained_open=editor_remained_open,
        inventory_before_sha256=initial_digest,inventory_after_sha256=before_save,draft_alias=saved['name'],
        expected_host=items[1]['server'],saved_host=saved['server'])
 shortcut_cases=[case['id'] for case in keyboard_cases]
 (a.evidence/'acceptance.json').write_text(json.dumps(dict(PASS=True,cases=checks,search_intersections=3,inventory_unchanged=True,shortcut_cases=shortcut_cases,keyboard_cases=keyboard_cases,owner_sessions_used=False),indent=2)+'\n')
 print('Native machine filters PASS: eight mode transitions, three search intersections, '+
       ', '.join(shortcut_cases))
finally:
 if seat is not None:
  input_event('Stop')
 for child,log in reversed(children):
  if child.poll()is None:child.terminate()
  try:child.wait(timeout=8)
  except subprocess.TimeoutExpired:child.kill();child.wait(timeout=5)
  log.close()
 sockets.cleanup()
