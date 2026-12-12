#!/usr/bin/env python3
"""Native double-click word selection, Unicode/wrap and mouse ownership; private seat only."""
import argparse,hashlib,json,os,subprocess,sys,tempfile,time
from pathlib import Path
import gi
gi.require_version('Gdk','4.0');gi.require_version('Gtk','4.0')
from gi.repository import Gdk,Gio,GLib,Gtk
Gtk.init()
from spike import Client,eventually
p=argparse.ArgumentParser()
for name in ['binary','gui','evidence']:p.add_argument('--'+name,type=Path,required=True)
options=p.add_mutually_exclusive_group()
options.add_argument('--baseline',action='store_true')
options.add_argument('--clipboard-preferences',action='store_true')
a=p.parse_args();assert os.environ.get('WAYLAND_DISPLAY')=='ruwac-test'
r=Path(tempfile.mkdtemp(prefix='wrapped-link-',dir=a.evidence));r.chmod(0o700)
env={**os.environ,'GTK_A11Y':'none','GSETTINGS_BACKEND':'memory','SHELL':'/bin/bash'}
for name in ['HOME','XDG_CONFIG_HOME','XDG_DATA_HOME','XDG_CACHE_HOME']:
 q=r/name;q.mkdir(mode=0o700);env[name]=str(q)
for name in ['RUWAC_SOCKET','RUWAC_SESSION','RUWAC_PANE','TMUX','STY']:env.pop(name,None)
producer=r/'producer.py';producer.write_text("import os,tty\nfrom pathlib import Path\ntty.setraw(0)\np=Path(__file__).with_suffix('.input');p.touch(mode=0o600)\nos.write(1,b'WORD_READY')\nwhile True:\n key=os.read(0,1)\n if not key: break\n modes={b'A':'before alpha_beta-42 after',b'U':'before čebe\\u0301la after',b'C':'before 界 after',b'E':'before 👩\u200d💻 after',b'H':'left\\r\\nright'}\n if key in modes or key in [b'W',b'M']:\n  text=modes.get(key,'before alpha_beta-42 after')\n  if key==b'W':\n   cols=os.get_terminal_size(0).columns;text='x'*(cols-4)+' '+'abcdefgh'\n  mode='\\x1b[?1000h\\x1b[?1006h'if key==b'M'else'\\x1b[?1000l\\x1b[?1006l'\n  os.write(1,(mode+'\\x1b[2J\\x1b[H'+text+'\\r\\n').encode())\n else:\n  with p.open('ab',buffering=0)as out:out.write(key)\n")
children=[];seq=0;sock=r/'control.sock';seat_path=None;display=None
bus=Gio.bus_get_sync(Gio.BusType.SESSION,None);service='org.gnome.Mutter.RemoteDesktop'
def seat(method,args=None):return bus.call_sync(service,seat_path,service+'.Session',method,args,None,Gio.DBusCallFlags.NONE,5000,None)
def start(argv,name):
 q=subprocess.Popen(list(map(str,argv)),env=env,stdout=(r/(name+'.log')).open('wb'),stderr=subprocess.STDOUT);children.append(q);return q
def rpc(method,args=None):
 with Client(sock)as c:return c.call(method,args)
def command(action,**kw):
 global seq
 seq+=1;tmp=r/'request.tmp';tmp.write_text(json.dumps(dict(seq=seq,action=action,**kw)));tmp.replace(r/'gui-request.json')
 def response():
  try:q=json.loads((r/'gui-response.json').read_text());return q['result']if q['seq']==seq else None
  except(OSError,ValueError):return None
 return eventually(response,12)
def key(code,pressed):seat('NotifyKeyboardKeycode',GLib.Variant('(ub)',(code,pressed)));time.sleep(.03)
def clipboard_text(primary=False):
 results=[];reader=Gtk.Window();reader.set_default_size(200,100);reader.present()
 def focused():
  while GLib.MainContext.default().pending():GLib.MainContext.default().iteration(False)
  return reader.is_active()
 eventually(focused,8)
 clip=display.get_primary_clipboard()if primary else display.get_clipboard()
 def done(obj,result):results.append(obj.read_text_finish(result))
 clip.read_text_async(None,done)
 def value():
  while GLib.MainContext.default().pending():GLib.MainContext.default().iteration(False)
  return results if results else None
 try:eventually(value,8);return results[0]
 finally:
  reader.close()
  while GLib.MainContext.default().pending():GLib.MainContext.default().iteration(False)
  eventually(lambda:command('inspect')['active'],8)
def set_desktop_clipboard(text, primary=False):
 reader=Gtk.Window()
 reader.set_default_size(200,100)
 reader.present()
 def focused():
  while GLib.MainContext.default().pending(): GLib.MainContext.default().iteration(False)
  return reader.is_active()
 eventually(focused,8)
 key(194,True);key(194,False)
 clipboard=display.get_primary_clipboard() if primary else display.get_clipboard()
 clipboard.set_content(Gdk.ContentProvider.new_for_value(text))
 for _ in range(10):
  focused()
  time.sleep(.02)
 if primary:
  # Keep the independent Wayland PRIMARY owner mapped during the paste.
  key(56,True);key(15,True);key(15,False);key(56,False)
 else:
  reader.close()
 focused()
 eventually(lambda:command('inspect')['active'],8)
 command('focus-view',view=0)
 return reader


def paste_middle_at(x,y):
 seat('NotifyPointerMotionRelative',GLib.Variant('(dd)',(-10000.,-10000.)))
 time.sleep(.04)
 for _ in range(16):
  seat('NotifyPointerMotionRelative',GLib.Variant('(dd)',(x/16,y/16)))
  time.sleep(.015)
 seat('NotifyPointerButton',GLib.Variant('(ib)',(274,True)))
 time.sleep(.06)
 seat('NotifyPointerButton',GLib.Variant('(ib)',(274,False)))


def paste_in_desktop_entry():
 reader=Gtk.Window()
 field=Gtk.Entry()
 # This independent test application explicitly opts into GTK PRIMARY paste.
 reader.get_settings().set_property('gtk-enable-primary-paste',True)
 reader.set_child(field)
 reader.present()
 reader.maximize()
 def pump():
  while GLib.MainContext.default().pending(): GLib.MainContext.default().iteration(False)
 def ready():
  pump()
  ok,bounds=field.compute_bounds(reader)
  return bounds if ok and reader.is_active() and reader.is_maximized() and field.get_width()>100 else None
 try:
  area=eventually(ready,8)
  paste_middle_at(area.get_x()+area.get_width()/2,area.get_y()+area.get_height()/2)
  def entry_text():
   pump()
   return field.get_text()
  return eventually(entry_text,8)
 finally:
  reader.close()
  pump()
  eventually(lambda:command('inspect')['active'],8)
  command('focus-view',view=0)


def digest(text):
 return hashlib.sha256(text.encode()).hexdigest()


checks=[];named=[]
try:
 seat_path=bus.call_sync(service,'/org/gnome/Mutter/RemoteDesktop',service,'CreateSession',None,None,Gio.DBusCallFlags.NONE,5000,None).unpack()[0];seat('Start');seat('NotifyPointerMotionRelative',GLib.Variant('(dd)',(1.,1.)));key(194,True);key(194,False)
 start([a.binary,'--socket',sock,'serve'],'daemon');eventually(sock.exists)
 row_id=rpc('session.create',{'name':'Generated wrapped link','argv':[sys.executable,str(producer)]})
 app=start([a.gui,'--new-instance','--socket',sock,'--session',row_id['session'],'--fixture-dir',r],'GUI')
 eventually(lambda:command('inspect')['tabs']==1,15);command('focus-view',view=0)
 if a.clipboard_preferences:
  command('chrome',maximized=True)
  eventually(lambda:command('chrome')['maximized'],8)
  command('focus-view',view=0)
  time.sleep(.3)
 else:
  key(29,True);key(56,True);key(28,True);key(28,False);key(56,False);key(29,False);time.sleep(.3)
 display=Gdk.Display.get_default();assert display is not None
 def double_at(col,row=0,shift=False):
  info=command('inspect',view=0);assert info['active'];ox,oy=info['area_origin'];cw,ch=info['cell_metrics']
  seat('NotifyPointerMotionRelative',GLib.Variant('(dd)',(-10000.,-10000.)));time.sleep(.03)
  dx,dy=ox+(col+.5)*cw,oy+(row+.5)*ch
  steps=12 if a.clipboard_preferences else 1
  for _ in range(steps):
   seat('NotifyPointerMotionRelative',GLib.Variant('(dd)',(dx/steps,dy/steps)))
   time.sleep(.015)
  time.sleep(.08)
  if shift:key(42,True)
  for _ in range(2):
   seat('NotifyPointerButton',GLib.Variant('(ib)',(272,True)));time.sleep(.04)
   seat('NotifyPointerButton',GLib.Variant('(ib)',(272,False)));time.sleep(.06)
  if shift:key(42,False)
  time.sleep(.2)
  return command('copy-state',view=0)['selection']
 selected_primary={}
 cases=[('A',10,0,'alpha_beta'),('U',10,0,'čebe\u0301la'),('C',8,0,'界'),('E',8,0,'👩‍💻'),('W',1,1,'abcdefgh'),('H',2,1,'right')]
 for mode,col,row,expected in cases:
  time.sleep(.6)
  rpc('pane.sendText',{'pane':row_id['pane'],'text':mode})
  def ready_word():
   state=command('history-viewport',view=0);cells=state.get('cells')or[]
   if len(cells)<=row:return None
   lines=[''.join(c[0]for c in line if c[1]!=True)for line in cells]
   if mode=='W':return state if 'defgh' in lines[1] else None
   return state if expected in lines[row] else None
  state=eventually(ready_word,12)
  actual=double_at(col,row)
  if a.baseline:
   assert actual!=expected,{'expected':expected,'actual':actual}
   checks.append('published baseline selects a single cell instead of word')
   break
  assert actual==expected,{'mode':mode,'expected':expected,'actual':actual,'copy':command('copy-state',view=0)}
  primary=clipboard_text(primary=True)
  assert primary==expected
  selected_primary[mode]=digest(primary)
  checks.append('Unicode/soft-wrap word '+mode)
 if not a.baseline:
  time.sleep(.6);rpc('pane.sendText',{'pane':row_id['pane'],'text':'M'})
  def app_mouse_enabled():
   with Client(sock)as observer:
    observer.call('session.attach',{'session':row_id['session'],'rows':24,'cols':80,'size_role':'viewer'})
    return any(p['id']==row_id['pane']and p['grid'].get('mouse')for p in observer.call('client.render')['panes'])
  eventually(app_mouse_enabled,3)
  before=producer.with_suffix('.input').read_bytes()
  local=double_at(10)
  after=eventually(lambda:producer.with_suffix('.input').read_bytes()or None,5)
  mouse_delivered=b'\x1b[<' in after[len(before):]
  assert mouse_delivered and local!='alpha_beta'
  checks.append('application owns normal double-click mouse events')
  time.sleep(.6);before=producer.with_suffix('.input').read_bytes()
  assert double_at(10,shift=True)=='alpha_beta'
  assert producer.with_suffix('.input').read_bytes()==before
  checks.append('Shift double click overrides application without injecting mouse')
  named.append({'id':'NATIVE-DOUBLE-CLICK-WORD-SELECTION','status':'PASS','observations':{
      'input_route':'mutter-double-click','primary_sha256_by_mode':selected_primary,
      'normal_click_reached_application':mouse_delivered,
      'shift_override_preserved_application_input':producer.with_suffix('.input').read_bytes()==before}})
 if a.clipboard_preferences:
  def choose(mode,col,expected):
   time.sleep(.55)
   rpc('pane.sendText',{'pane':row_id['pane'],'text':mode})
   eventually(lambda:expected in ''.join(cell[0] for cell in command('history-viewport',view=0)['cells'][0] if cell[1]!=True),8)
   assert double_at(col)==expected
   actual=clipboard_text(primary=True)
   assert actual==expected
   return actual

  def copy_chord(shift):
   key(29,True)
   if shift: key(42,True)
   key(46,True);key(46,False)
   if shift: key(42,False)
   key(29,False)

  input_before=producer.with_suffix('.input').read_bytes()
  sentinel='Independent clipboard selection ž'
  command('chrome', copy_selection_to_clipboard=False, terminal_shortcuts='traditional')
  set_desktop_clipboard(sentinel)
  assert clipboard_text()==sentinel
  traditional=choose('U',10,'čebe\u0301la')
  clipboard_before_copy=clipboard_text()
  assert clipboard_before_copy==sentinel
  copy_chord(shift=True)
  shifted_copy=clipboard_text()
  assert shifted_copy==traditional

  command('chrome', terminal_shortcuts='desktop')
  desktop=choose('A',10,'alpha_beta')
  assert clipboard_text()==shifted_copy
  copy_chord(shift=False)
  plain_copy=clipboard_text()
  assert plain_copy==desktop

  command('chrome', copy_selection_to_clipboard=True)
  auto_primary=choose('E',8,'👩‍💻')
  auto_clipboard=clipboard_text()
  assert auto_clipboard==auto_primary
  assert producer.with_suffix('.input').read_bytes()==input_before
  named.append({'id':'NATIVE-PRIMARY-COPY-PREFERENCES','status':'PASS','observations':{
      'clipboard_preserved_when_disabled_sha256':digest(clipboard_before_copy),
      'ctrl_shift_c_sha256':digest(shifted_copy),'ctrl_c_sha256':digest(plain_copy),
      'automatic_primary_sha256':digest(auto_primary),'automatic_clipboard_sha256':digest(auto_clipboard),
      'no_application_input':True}})
  assert command('copy-state',view=0)['selection']==auto_primary
  key(16,True);key(16,False)  # Ordinary q clears the on-screen selection.
  input_log=producer.with_suffix('.input')
  eventually(lambda: input_log.stat().st_size>len(input_before),8)
  input_after_typing=input_log.read_bytes()
  assert input_after_typing==input_before+b'q'
  cleared_selection=command('copy-state',view=0)['selection']
  assert cleared_selection==''
  desktop_received=paste_in_desktop_entry()
  assert desktop_received==auto_primary
  retained_primary=clipboard_text(primary=True)
  retained_clipboard=clipboard_text()
  assert retained_primary==retained_clipboard==auto_primary
  named.append({'id':'NATIVE-PRIMARY-CLIPBOARD-AFTER-HIGHLIGHT-CLEARS','status':'PASS','observations':{
      'highlight_cleared':cleared_selection=='',
      'pty_input_hex':input_after_typing[len(input_before):].hex(),
      'desktop_primary_sha256':digest(retained_primary),
      'desktop_clipboard_sha256':digest(retained_clipboard)}})
  external_primary='independent middle click žółć'
  owner=set_desktop_clipboard(external_primary,primary=True)
  try:
   assert owner.get_mapped()
   info=command('inspect',view=0)
   ox,oy=info['area_origin'];cw,ch=info['cell_metrics']
   paste_middle_at(ox+15*cw,oy+4.5*ch)
   expected=external_primary.encode()
   def received():
    while GLib.MainContext.default().pending(): GLib.MainContext.default().iteration(False)
    data=input_log.read_bytes()[len(input_after_typing):]
    return data if len(data)>=len(expected) else None
   terminal_received=eventually(received,8)
   assert terminal_received==expected
  finally:
   owner.destroy()
   del owner
   while GLib.MainContext.default().pending(): GLib.MainContext.default().iteration(False)
  named.append({'id':'NATIVE-PRIMARY-DESKTOP-BIDIRECTIONAL','status':'PASS','observations':{
      'input_route':'mutter-middle-click','ruwac_to_desktop_sha256':digest(desktop_received),
      'desktop_to_ruwac_sha256':hashlib.sha256(terminal_received).hexdigest()}})
 command('workspace-close');app.wait(timeout=8)
 (a.evidence/'acceptance.json').write_text(json.dumps(dict(PASS=True,checks=checks,cases=named,PRIMARY=True,real_PTY_and_native_input=True,physical_input=False,owner_desktop_used=False),indent=2)+'\n')
finally:
 if display:display.close()
 if seat_path:
  try:seat('Stop')
  except Exception:pass
 if sock.exists():
  try:rpc('daemon.stop')
  except Exception:pass
 for q in reversed(children):
  if q.poll()is None:q.terminate()
  try:q.wait(timeout=5)
  except subprocess.TimeoutExpired:q.kill();q.wait()
