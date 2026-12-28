#!/usr/bin/env python3
"""Native history drag, edge scrolling, exact PRIMARY and typing cancellation."""
from pathlib import Path
import argparse,hashlib,json,os,re,subprocess,sys,tempfile,time
from gi.repository import Gio,GLib
from spike import Client,eventually
parser=argparse.ArgumentParser()
for name in ['binary','gui','evidence']:parser.add_argument('--'+name,required=True)
parser.add_argument("--history-delay-ms",type=int)
parser.add_argument("--edge",choices=["inside","outside"],default="inside")
parser.add_argument("--plain-shell",action="store_true")
parser.add_argument("--external-unicode-primary",action="store_true")
parser.add_argument("--nonbreaking-space",action="store_true")
parser.add_argument("--dense-scroll-styles",action="store_true")
parser.add_argument("--truncate-history",action="store_true")
parser.add_argument("--cancel-selection",choices=["focus","typing","timeout"])
a=parser.parse_args()
if a.external_unicode_primary and (not a.plain_shell or a.history_delay_ms is not None or a.dense_scroll_styles):
 parser.error("--external-unicode-primary requires the ordinary shell history scenario")
if a.nonbreaking_space and (not a.plain_shell or a.external_unicode_primary
                            or a.dense_scroll_styles or a.history_delay_ms is not None):
 parser.error("--nonbreaking-space requires a separate ordinary history scenario")
if a.history_delay_ms is not None:assert 0<=a.history_delay_ms<=6000
assert os.environ.get('WAYLAND_DISPLAY')=='ruwac-test','Requires owned compositor'
r=Path(tempfile.mkdtemp(prefix='selection-history-',dir=a.evidence));r.chmod(0o700)
binary=Path(a.binary).resolve();gui=Path(a.gui).resolve()
env={**os.environ,'TERM':'xterm-256color','GTK_A11Y':'none','GSETTINGS_BACKEND':'memory','LP_NUM_THREADS':'2','TOKIO_WORKER_THREADS':'2'}
for k in ['RUWAC_SOCKET','RUWAC_SESSION','RUWAC_PANE','TMUX','STY']:env.pop(k,None)
proxy=None;children=[];seq=0;results={};bus=Gio.bus_get_sync(Gio.BusType.SESSION,None);service='org.gnome.Mutter.RemoteDesktop';seat=None
def start(args,name,e):
 with(r/(name+'.log')).open('wb')as log:p=subprocess.Popen(list(map(str,args)),env=e,stdout=log,stderr=subprocess.STDOUT)
 children.append(p);return p
def rpc(sock,m,p=None):
 with Client(sock)as c:return c.call(m,p)
def control(m,args=None):return bus.call_sync(service,seat,service+'.Session',m,args,None,Gio.DBusCallFlags.NONE,5000,None)
def key(code,down):control('NotifyKeyboardKeycode',GLib.Variant('(ub)',(code,down)))
def command(root,action,**kw):
 global seq
 seq+=1;tmp=root/'request.tmp';tmp.write_text(json.dumps(dict(seq=seq,action=action,**kw)));tmp.replace(root/'gui-request.json')
 def read():
  try:
   d=json.loads((root/'gui-response.json').read_text());return d['result']if d['seq']==seq else None
  except(OSError,ValueError):return None
 deadline=time.monotonic()+8
 while time.monotonic()<deadline:
  result=read()
  if result is not None:return result
  time.sleep(.001)
 raise RuntimeError('GUI fixture response timeout')
def text(root):return '\n'.join(''.join(c[0]for c in row)for row in command(root,'history-viewport')['cells'])
def independent_primary(root):
 import gi
 gi.require_version('Gtk','4.0')
 gi.require_version('Gdk','4.0')
 from gi.repository import Gdk,Gtk
 Gtk.init()
 independent=Gtk.Window()
 independent.set_default_size(200,100)
 actual=[]
 def pump():
  while GLib.MainContext.default().pending(): GLib.MainContext.default().iteration(False)
 def owner_has_focus():
  pump()
  return independent.is_active()
 independent.present()
 try:
  eventually(owner_has_focus,8)
  clipboard=Gdk.Display.get_default().get_primary_clipboard()
  def read_selection(obj,result):
   actual.append(obj.read_text_finish(result))
  clipboard.read_text_async(None,read_selection)
  def offered():
   pump()
   return actual or None
  return eventually(offered,8)[0]
 finally:
  independent.close()
  pump()
  eventually(lambda:command(root,'inspect')['active'],8)
  command(root,'focus-view',view=0)

receiver=r/'echo.py';receiver.write_text('import os,tty\ntty.setraw(0)\nfor i in range(60):os.write(1,("\\x1b[32mROW%04d \\x1b[0m"%i+"abcdefghijklmNOPQRSTUVWXYZ0123456789 "*5+"\\r\\n").encode())\nos.write(1,b"\\r\\nBENCH_READY\\r\\n\\x1b[?1000h\\x1b[?1006h")\ni=0\nwhile True:\n b=os.read(0,1)\n if not b:break\n i+=1\n os.write(1,("ACK%04d\\r\\n"%i).encode())\n')
if a.plain_shell:receiver.write_text(receiver.read_text().replace(r'\x1b[?1000h\x1b[?1006h',''))
unicode_sample='žółć🧪'
if a.external_unicode_primary or a.nonbreaking_space:
 original=receiver.read_text()
 token='abcdefghijklmNOPQRSTUVWXYZ0123456789 '
 assert original.count(token)==1
 receiver.write_text(original.replace(token, f'{unicode_sample} {token}'))
if a.nonbreaking_space:
 receiver.write_text(receiver.read_text().replace(
     '\ni=0', '\nos.write(1,"❯\\u00a0".encode())\ni=0', 1))

if a.dense_scroll_styles:
 receiver.write_text(r"""import os, tty
tty.setraw(0)
for i in range(1_000):
    suffix = b'\x1b[31ma\x1b[32mb' * 36
    os.write(1, (f'DENSE-{i:04d} ').encode() + suffix + b'\x1b[0m\r\n')
os.write(1, b'BENCH_READY\r\n')
while os.read(0, 4096):
    pass
""")

try:
 seat=bus.call_sync(service,'/org/gnome/Mutter/RemoteDesktop',service,'CreateSession',None,None,Gio.DBusCallFlags.NONE,5000,None).unpack()[0];control('Start');control('NotifyPointerMotionRelative',GLib.Variant('(dd)',(1.,1.)));key(194,True);key(194,False)
 root=r/'selection';root.mkdir(mode=0o700);e=dict(env)
 for k,leaf in [('HOME','home'),('XDG_CONFIG_HOME','config'),('XDG_DATA_HOME','data'),('XDG_CACHE_HOME','cache')]:
  d=root/leaf;d.mkdir(mode=0o700);e[k]=str(d)
 e['RUWAC_STATE_FILE']=str(root/'state.json');sock=root/'ctl'
 server=start([binary,'--socket',sock,'serve'],'daemon',e);eventually(sock.exists)
 row=rpc(sock,'session.create',{'name':'owned-selection','argv':[sys.executable,str(receiver)]})
 gui_socket=sock
 if a.history_delay_ms is not None:
  from history_delay import HistoryDelay
  gui_socket=root/'proxy';proxy=HistoryDelay(gui_socket,sock,a.history_delay_ms/1000,truncated=a.truncate_history)
 app=start([gui,'--new-instance','--socket',gui_socket,'--session',row['session'],'--allow-workspace-control','--fixture-dir',root],'GUI',e)
 eventually(lambda:command(root,'inspect').get('target'),15);command(root,'chrome',width=1200,height=850,maximized=True);command(root,'focus-view',view=0);eventually(lambda:'BENCH_READY'in text(root),15)
 eventually(lambda:command(root,'chrome')['maximized']);time.sleep(.2);info=command(root,'inspect');ox,oy=info['area_origin'];cw,ch=info['cell_metrics']
 position=[0.,0.];control('NotifyPointerMotionRelative',GLib.Variant('(dd)',(-10000.,-10000.)))
 def move(x,y):
  control('NotifyPointerMotionRelative',GLib.Variant('(dd)',(float(x)-position[0],float(y)-position[1])));position[:]=[float(x),float(y)];time.sleep(.08)
 if a.nonbreaking_space:
  prompt='❯\u00a0'
  assert prompt in text(root), 'Generated nonbreaking prompt cell is missing'
  def interior(viewport, before=60):
   markers=[]
   for number,cells in enumerate(viewport['cells']):
    if number<5 or number>=len(viewport['cells'])-5:
     continue
    line=''.join(c[0] for c in cells if c[1] is not True)
    match=re.search(r'ROW([0-9]{4})',line)
    if match and int(match[1])<before:
     markers.append((number,match.start(),int(match[1])))
   return markers[len(markers)//2] if markers else None
  latest=command(root,'history-viewport')
  later=interior(latest)
  assert later and latest['offset']==0 and latest['focus']
  later_row,later_column,later_number=later
  move(ox+(later_column+10.5)*cw,oy+(later_row+.5)*ch)
  control('NotifyPointerButton',GLib.Variant('(ib)',(272,True)))
  move(ox+(later_column+15.5)*cw,oy+(later_row+.5)*ch)
  def anchored():
   status=command(root,'inspect')['status']
   if 'Output changed before selection loaded' in status:
    (r/'unexpected-rejection.json').write_text(json.dumps({'status':status,'live_nonbreaking_prompt':True})+'\n')
    raise AssertionError(status)
   viewport=command(root,'history-viewport')
   return not viewport['pending'] and bool(command(root,'copy-state')['selection'])
  eventually(anchored,6)
  control('NotifyPointerAxis',GLib.Variant('(ddu)',(0.,-220.,0)))
  control('NotifyPointerAxis',GLib.Variant('(ddu)',(0.,-220.,1)))
  def scroll_position():
   viewport=command(root,'history-viewport')
   if viewport['offset']>0 and not viewport['pending']:
    return interior(viewport,later_number)
  earlier_row,earlier_column,earlier_number=eventually(scroll_position,6)
  move(ox+(earlier_column+.5)*cw,oy+(earlier_row+.5)*ch)
  control('NotifyPointerButton',GLib.Variant('(ib)',(272,False)))
  selected=command(root,'copy-state')['selection']
  assert f'ROW{earlier_number:04d}' in selected and f'ROW{later_number:04d}' in selected
  assert unicode_sample in selected and len(selected.splitlines())>1
  assert any(len(line)>info['grid_size'][0] for line in selected.splitlines()), 'Selected text lost its soft wrap'
  copied=independent_primary(root)
  assert selected==copied
  assert 'ACK' not in rpc(sock,'pane.capture',{'pane':row['pane'],'lines':100})['text']
  case={'id':'NATIVE-NONBREAKING-SPACE-HISTORY-PRIMARY','status':'PASS','observations':{
       'input_route':'mutter-drag-wheel','live_nonbreaking_prompt':True,'earlier_and_later_markers':True,
       'wrapped_multiline_unicode':True,'application_input':False,
       'source_selected_sha256':hashlib.sha256(selected.encode()).hexdigest(),
       'external_primary_sha256':hashlib.sha256(copied.encode()).hexdigest()}}
  (r/'acceptance.json').write_text(json.dumps({'PASS':True,'cases':[case]},indent=2)+'\n')
  print('Native nonbreaking space history PASS',flush=True)
  raise SystemExit(0)
 if a.dense_scroll_styles:
  with Client(sock) as history:
   pin=history.call('pane.history.freeze',{'pane':row['pane'],'styles':True})
   try:
    assert pin['styles_truncated'], 'Fixture did not exhaust the engine style budget'
    oldest=history.call('pane.history',{'pane':row['pane'],'snapshot':pin['snapshot'],'offset':0,'lines':1})
    assert not oldest['rows'][0]['styles'], 'Oldest row should exceed the style budget'
    recent=history.call('pane.history',{'pane':row['pane'],'snapshot':pin['snapshot'],'offset':pin['total_lines']-32,'lines':32})
    assert any(line['styles'] for line in recent['rows']), 'Engine did not retain any recent styles'
   finally:
    history.call('pane.history.release',{'snapshot':pin['snapshot']})
  move(ox+20*cw,oy+8*ch)
  control('NotifyPointerAxis',GLib.Variant('(ddu)',(0.,-90.,0)));control('NotifyPointerAxis',GLib.Variant('(ddu)',(0.,-90.,1)))
  def scrolled_dense():
   viewport=command(root,'history-viewport')
   if viewport['offset'] and not viewport['pending']:
    return [cells for cells in viewport['cells'] if ''.join(c[0] for c in cells).startswith('DENSE-')]
  colored=eventually(scrolled_dense,30)
  assert all({1,2} <= {c[2] for c in line} for line in colored), 'DENSE_SCROLLBACK_COLOR_LOST'
  (r/'acceptance.json').write_text(json.dumps({
   'PASS':True,'engine_budget_exhausted':True,'colored_rows':len(colored),
   'binary_sha256':hashlib.sha256(binary.read_bytes()).hexdigest(),'gui_sha256':hashlib.sha256(gui.read_bytes()).hexdigest(),
  },indent=2)+'\n')
  print('Dense native scrollback colors PASS',flush=True)
  sys.exit(0)
 if a.plain_shell:
  move(ox+20*cw,oy+8*ch)
  control('NotifyPointerAxis',GLib.Variant('(ddu)',(0.,-90.,0)));control('NotifyPointerAxis',GLib.Variant('(ddu)',(0.,-90.,1)))
  eventually(lambda:command(root,'history-viewport')['offset']>0)
  scrolled=command(root,'history-viewport')
  old_rows=[line for line in scrolled['cells'] if 'ROW' in ''.join(c[0] for c in line)]
  assert old_rows and all(any(c[2]==2 for c in line)for line in old_rows),'WHEEL_SCROLLBACK_COLORS_LOST'
  control('NotifyPointerAxis',GLib.Variant('(ddu)',(0.,10000.,0)));control('NotifyPointerAxis',GLib.Variant('(ddu)',(0.,10000.,1)))
  eventually(lambda:command(root,'history-viewport')['offset']==0)
 if proxy is not None:
  if a.cancel_selection or a.truncate_history:
   # Wayland clipboard ownership needs a real input serial, not only a
   # synthetic fixture command. Shift itself sends no bytes to the PTY.
   key(42,True);key(42,False);time.sleep(.05)
   command(root,'copy',primary=True);eventually(lambda:command(root,'copy-state')['visible'])
   command(root,'focus-view',view=0);command(root,'copy',primary=True)
   def primary_seed():
    value=command(root,'read-text',primary=True)
    (r/'primary-seed.json').write_text(json.dumps(value)+'\n')
    return value.get('sha256')
   prior_primary=eventually(primary_seed)
   command(root,'switch',view=0);eventually(lambda:command(root,'history-viewport')['focus'])
   (r/'primary-after-seed-hide.json').write_text(json.dumps(command(root,'read-text',primary=True))+'\n')
  visible_markers=set(re.findall(r'ROW[0-9]{4}',text(root)))
  assert visible_markers,'Fixture starting screen has no row markers'
  # All native events are submitted without an artificial held-button delay.
  # Delay injection happens after the real daemon has frozen its canonical data.
  key(42,True);move(ox+10*cw,oy+6*ch)
  control('NotifyPointerButton',GLib.Variant('(ib)',(272,True)))
  # Keep the pointer inside the canvas so GDK focus remains on this terminal.
  control('NotifyPointerMotionRelative',GLib.Variant('(dd)',(5*cw,-6*ch)))
  for _ in range(3):
   control('NotifyPointerAxis',GLib.Variant('(ddu)',(0.,-30.,0)))
   control('NotifyPointerAxis',GLib.Variant('(ddu)',(0.,-30.,1)))
  control('NotifyPointerButton',GLib.Variant('(ib)',(272,False)));key(42,False)
  eventually(proxy.frozen.is_set,5)
  if a.truncate_history:
   eventually(lambda:not command(root,'history-viewport')['pending'],8)
   assert command(root,'copy-state')['selection']=='','Truncated prefix was selected'
   assert '8 MiB limit' in command(root,'inspect')['status'],'Inline cap lacks visible feedback'
   assert command(root,'inspect')['tab_status']=='ReadyWithWarning','Live terminal with advisory shown as failed'
   command(root,'switch',view=0,text='z')
   eventually(lambda:'ACK'in rpc(sock,'pane.capture',{'pane':row['pane']})['text'])
   assert command(root,'inspect')['tab_status']=='ReadyWithWarning','Healthy terminal lost its warning/health distinction'
   assert command(root,'read-text',primary=True).get('sha256')==prior_primary,'Truncated prefix replaced PRIMARY'
   (r/'acceptance.json').write_text(json.dumps({'PASS':True,'truncated_refused':True,'primary_unchanged':True,'scope':'Real worker8MiB accumulation cap, synthetic sub1MiB RPC pages behind actual frozen daemon snapshot','binary_sha256':hashlib.sha256(binary.read_bytes()).hexdigest(),'gui_sha256':hashlib.sha256(gui.read_bytes()).hexdigest()},indent=2)+'\n')
   raise SystemExit(0)
  if a.cancel_selection:
   assert a.history_delay_ms>=500,'Cancellation must precede the delayed reply'
   if a.cancel_selection=='focus':
    command(root,'about');eventually(lambda:not command(root,'history-viewport')['focus'])
    key(56,True);key(62,True);key(62,False);key(56,False) # Alt+F4 closes the focused About window.
    eventually(lambda:command(root,'history-viewport')['focus'])
   elif a.cancel_selection=='typing':command(root,'switch',view=0,text='x')
   else:assert a.history_delay_ms>5000,'Timeout case must exceed the copy intent deadline'
   eventually(lambda:not command(root,'history-viewport')['pending'],8)
   time.sleep(a.history_delay_ms/1000+.25)
   assert command(root,'copy-state')['selection']=='','Cancelled selection resurrected'
   if a.cancel_selection=='timeout':assert 'timed out' in command(root,'inspect')['status'],'Timeout lacks visible feedback'
   if a.cancel_selection=='timeout':assert command(root,'inspect')['tab_status']=='ReadyWithWarning'
   command(root,'focus-view',view=0)
   focus_state=command(root,'history-viewport')
   primary_after=command(root,'read-text',primary=True)
   (r/'primary-after-cancel.json').write_text(json.dumps({'primary':primary_after,'focus':focus_state['focus']})+'\n')
   assert primary_after.get('sha256')==prior_primary,'Cancelled selection replaced PRIMARY'
   (r/'acceptance.json').write_text(json.dumps({'PASS':True,'history_delay_ms':a.history_delay_ms,'cancellation':a.cancel_selection,'primary_unchanged':True,'binary_sha256':hashlib.sha256(binary.read_bytes()).hexdigest(),'gui_sha256':hashlib.sha256(gui.read_bytes()).hexdigest()},indent=2)+'\n')
   print('Pending history copy cancellation PASS',a.cancel_selection,flush=True)
   raise SystemExit(0)
  eventually(lambda:not command(root,'history-viewport')['pending'],8)
  selected=command(root,'copy-state')['selection'];assert selected,'Fast release lost its selection'
  viewport=command(root,'history-viewport');assert viewport['offset']>0,viewport
  assert command(root,'inspect')['tab_status']=='Ready','Healthy terminal lacks ready icon'
  assert len(selected)>500,'Fast release silently copied only the visible fragment'
  historical_markers=set(re.findall(r'ROW[0-9]{4}',selected))-visible_markers
  assert historical_markers,'Fast release silently copied only the starting screen'
  expected_hash=hashlib.sha256(selected.encode()).hexdigest()
  eventually(lambda:command(root,'read-text',primary=True).get('sha256')==expected_hash,8)
  assert 'ACK'not in rpc(sock,'pane.capture',{'pane':row['pane'],'lines':100})['text'],'Mouse input leaked to application'
  (r/'acceptance.json').write_text(json.dumps({'PASS':True,'history_delay_ms':a.history_delay_ms,'historical_markers':sorted(historical_markers),'selected_bytes':len(selected.encode()),'selected_logical_lines':len(selected.splitlines()),'offset':viewport['offset'],'primary_sha256':expected_hash,'binary_sha256':hashlib.sha256(binary.read_bytes()).hexdigest(),'gui_sha256':hashlib.sha256(gui.read_bytes()).hexdigest(),'scope':'Actual Mutter Shift+drag+wheel+immediate release; real frozen RPC reply delayed by proxy'},indent=2)+'\n')
  print('Fast history release PASS',a.history_delay_ms,flush=True)
  raise SystemExit(0)
 # Moving along the first row must not scroll before the pointer is held there.
 key(42,not a.plain_shell);move(ox+2*cw,oy+ch*.5)
 control('NotifyPointerButton',GLib.Variant('(ib)',(272,True)))
 for col in [8,12,16,20]:move(ox+col*cw,oy+ch*.5)
 time.sleep(.3)
 assert command(root,'history-viewport')['offset']==0,'Horizontal first-row selection was mistaken for an edge-scroll request'
 move(ox+20*cw,oy+ch*1.5)
 control('NotifyPointerButton',GLib.Variant('(ib)',(272,False)));key(42,False)
 eventually(lambda:not command(root,'history-viewport')['pending'])
 assert command(root,'history-viewport')['offset']==0,'Moving across the first row scrolled the selection'
 assert command(root,'copy-state')['selection'],'Moving first-row selection was lost'
 key(42,not a.plain_shell);move(ox+10*cw,oy+6*ch);control('NotifyPointerButton',GLib.Variant('(ib)',(272,True)));time.sleep(.08)
 move(ox+15*cw,oy+3*ch);time.sleep(.2)
 pinned=command(root,'history-viewport');assert any(c[2]!=256 for row in pinned['cells']for c in row),'Starting-screen colours disappeared'
 key(42,False) # Local selection remains captured after Shift is released.
 move(ox+15*cw,oy+(ch*.5 if a.edge=='inside'else-ch))
 if a.external_unicode_primary:
  def earlier_viewport():
   viewport=command(root,'history-viewport')
   return viewport if viewport['offset']>info['grid_size'][1] else None
  edge=eventually(earlier_viewport,5)
 else:
  time.sleep(2.5)
  edge=command(root,'history-viewport')
 selected_before=command(root,'copy-state').get('selection','');assert selected_before,'Drag failed to begin'
 move(ox+15*cw,oy+2*ch);control('NotifyPointerAxis',GLib.Variant('(ddu)',(0.,30.,0)));control('NotifyPointerAxis',GLib.Variant('(ddu)',(0.,30.,1)));time.sleep(.15)
 after=command(root,'history-viewport');selected_after=command(root,'copy-state').get('selection','')
 control('NotifyPointerButton',GLib.Variant('(ib)',(272,False)));key(42,False)
 assert edge['offset']>0,edge
 historical_rows=[row for row in edge['cells'] if 'ROW' in ''.join(c[0] for c in row)]
 assert historical_rows and all(any(c[2]==2 for c in row) for row in historical_rows),'SCROLLBACK_COLORS_LOST'
 assert edge['offset']>info['grid_size'][1],(edge['offset'],info['grid_size']) # Soft-wrapped logical lines are not viewport rows.
 assert selected_after,'Wheel cleared the history-anchored selection'
 assert selected_before.rsplit('\n',1)[-1]==selected_after.rsplit('\n',1)[-1],'Selection anchor moved'
 assert 'ACK'not in rpc(sock,'pane.capture',{'pane':row['pane'],'lines':100})['text'],'Mouse input leaked to application'
 assert command(root,'copy-state')['selection']==selected_after
 expected_hash=hashlib.sha256(selected_after.encode()).hexdigest()
 eventually(lambda:command(root,'read-text',primary=True).get('sha256')==expected_hash,8)
 assert after['offset']<edge['offset'],'Wheel did not scroll the held selection toward newer history'
 # Stationary edge holds must keep scrolling; the middle and release must stop.
 move(ox+10*cw,oy+6*ch);key(42,not a.plain_shell)
 control('NotifyPointerButton',GLib.Variant('(ib)',(272,True)))
 move(ox+15*cw,oy+3*ch);time.sleep(.15)
 move(ox+15*cw,oy+ch*.5);time.sleep(.5)
 held_first=command(root,'history-viewport')['offset'];time.sleep(.5)
 held_second=command(root,'history-viewport')['offset']
 assert held_second>held_first>0,'Stationary top-edge hold did not keep scrolling'
 move(ox+15*cw,oy+3*ch)
 # A slow frontend can finish one queued edge step after the pointer moves.
 # Let it handle the move, then require a longer period without scrolling.
 offsets=[]
 def settled():
  time.sleep(.15);offsets.append(command(root,'history-viewport')['offset'])
  return len(offsets)>1 and offsets[-1]==offsets[-2]
 eventually(settled,2)
 middle=offsets[-1];time.sleep(.4)
 assert command(root,'history-viewport')['offset']==middle,'Middle-of-pane drag kept scrolling'
 move(ox+15*cw,oy+(info['grid_size'][1]-.5)*ch);time.sleep(.25)
 bottom=command(root,'history-viewport')['offset']
 assert bottom<middle,'Visible bottom edge did not scroll toward newer history'
 if a.external_unicode_primary:
  # Having verified the bottom edge, move off it so its scroll timer cannot
  # undo the earlier-history wheel motion before the viewport is observed.
  move(ox+15*cw,oy+3*ch)
  wheel_start=command(root,'history-viewport')['offset']
  control('NotifyPointerAxis',GLib.Variant('(ddu)',(0.,-90.,0)))
  control('NotifyPointerAxis',GLib.Variant('(ddu)',(0.,-90.,1)))
  eventually(lambda:command(root,'history-viewport')['offset']>wheel_start)
 control('NotifyPointerButton',GLib.Variant('(ib)',(272,False)));key(42,False)
 released=command(root,'history-viewport')['offset'];time.sleep(.2)
 assert command(root,'history-viewport')['offset']==released,'Released selection kept scrolling'
 assert command(root,'copy-state')['selection'],'Edge scrolling lost the selection'
 assert 'ACK'not in rpc(sock,'pane.capture',{'pane':row['pane'],'lines':100})['text'],'Selection leaked mouse input'
 external_case=None
 if a.external_unicode_primary:
  selected_at_edge=command(root,'copy-state')['selection']
  assert unicode_sample in selected_at_edge and len(selected_at_edge.splitlines())>1
  assert any(len(line)>info['grid_size'][0] for line in selected_at_edge.splitlines()), 'Soft wrap interrupted a selected logical line'
  copied=independent_primary(root)
  assert copied==selected_at_edge
  external_case={'id':'NATIVE-WHEEL-DRAG-UNICODE-PRIMARY','status':'PASS','observations':{
      'input_route':'mutter-drag-wheel-and-edge-release','wrapped_and_multiline':True,
      'unicode_sample':unicode_sample,'source_selected_sha256':hashlib.sha256(selected_at_edge.encode()).hexdigest(),
      'external_primary_sha256':hashlib.sha256(copied.encode()).hexdigest(),
      'edge_release_stops_scrolling':True}}
 # A key cancels the pinned snapshot, returns to live output and cannot
 # resurrect the old selection when a subsequent history reply arrives.
 command(root,'switch',view=0,text='x')
 eventually(lambda:'ACK'in rpc(sock,'pane.capture',{'pane':row['pane']})['text'])
 time.sleep(.2)
 assert command(root,'copy-state')['selection']=='','Typing retained selection'
 assert command(root,'history-viewport')['offset']==0,'Typing retained history offset'
 receipt={'typing_cancels_selection':True,'PASS':True,'edge_hold_offset':edge['offset'],'wheel_offset':after['offset'],'selection_before_bytes':len(selected_before.encode()),'selected_logical_lines':len(selected_before.splitlines()),'selected_visual_rows':edge['offset']+7,'visible_rows':info['grid_size'][1],'selection_after_bytes':len(selected_after.encode()),'edge':a.edge,'plain_shell':a.plain_shell,'stationary_hold':[held_first,held_second],'bottom_offset':bottom,'release_stops':True,'scope':'Actual isolated Mutter held selection at visible top/bottom rows and native wheel; outside-edge mode retained; no owner clipboard or physical/remote claim'}
 if external_case is not None: receipt['cases']=[external_case]
 (r/'acceptance.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps(receipt),flush=True)
 command(root,'workspace-close');app.wait(timeout=8);rpc(sock,'daemon.stop');server.wait(timeout=5)
finally:
 if proxy is not None:proxy.close()
 if seat:
  try:control('Stop')
  except Exception:pass
 for p in reversed(children):
  if p.poll()is None:p.terminate()
 for p in reversed(children):
  try:p.wait(timeout=3)
  except subprocess.TimeoutExpired:p.kill();p.wait()
