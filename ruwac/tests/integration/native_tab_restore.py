"""Restored and replaced tabs share the row width on an isolated display; generated PTYs only.

Requires the existing native fixture wrapper with RUWAC_TEST_MUTTER_INPUT=1.
Never run this against an owner desktop, daemon socket or configuration.
"""
from pathlib import Path
import argparse,json,os,subprocess,time
from gi.repository import Gio,GLib
from spike import Client,eventually
p=argparse.ArgumentParser()
for n in ['binary','gui','evidence']:p.add_argument('--'+n,required=True)
a=p.parse_args();assert os.environ.get('WAYLAND_DISPLAY')=='ruwac-test'
r=Path(a.evidence)/'tab-acceptance';r.mkdir(mode=0o700);sock=r/'s';children=[];seq=0;checks=[]
env={**os.environ,'GTK_A11Y':'none','GSETTINGS_BACKEND':'memory','SHELL':'/bin/bash'}
for k,n in [('HOME','home'),('XDG_CONFIG_HOME','config'),('XDG_DATA_HOME','data'),('XDG_CACHE_HOME','cache')]:
 d=r/n;d.mkdir(mode=0o700);env[k]=str(d)
for k in ['RUWAC_STATE_FILE','RUWAC_SOCKET','RUWAC_SESSION','RUWAC_PANE','TMUX','STY']:env.pop(k,None)
(r/'config/RUWAC').mkdir(mode=0o700)
prefs_path=r/'config/RUWAC/ui.json'
old={'schema':3,'scheme':'graphite','term_font':'Fira Code','term_size_pt':13,'pinned':False,'width':280,'collapsed_groups':['Generated group']}
prefs_path.write_text(json.dumps(old));prefs_path.chmod(0o600)
def start(args,name):
 q=subprocess.Popen(list(map(str,args)),env=env,stdout=(r/(name+'.log')).open('w'),stderr=subprocess.STDOUT);children.append(q);return q
def rpc(m,p=None,gui=False):
 with Client(sock.with_suffix('.gui.sock')if gui else sock)as c:return c.call(m,p)
def command(action,**kw):
 global seq
 seq+=1;t=r/'request.tmp';t.write_text(json.dumps({'seq':seq,'action':action,**kw}));t.replace(r/'gui-request.json')
 def answer():
  try:v=json.loads((r/'gui-response.json').read_text());return v['result']if v['seq']==seq else None
  except(OSError,ValueError):return None
 return eventually(answer,12)
def save(name,value):
 (r/(name+'.json')).write_text(json.dumps(value,indent=2)+'\n')
def mark(name,**details):
 checks.append({'name':name,**details});print(name,'PASS',flush=True);save('checks',checks)
def panes():return {p['id']:p['pid']for s in rpc('session.list')for p in rpc('pane.list',{'session':s['id']})}
def chrome():return command('chrome')
def tabs():return chrome()['tab_layout']['tabs']
def selected():return next(t for t in tabs()if t['selected'])
def key(code,down):seat('NotifyKeyboardKeycode',GLib.Variant('(ub)',(code,down)))
def press(code):key(code,True);key(code,False);time.sleep(.12)
def chord(mod,code):key(mod,True);press(code);key(mod,False);time.sleep(.2)
def pointer(x,y):
 seat('NotifyPointerMotionRelative',GLib.Variant('(dd)',(-10000.,-10000.)));seat('NotifyPointerMotionRelative',GLib.Variant('(dd)',(float(x),float(y))));time.sleep(.08)
def button(code=272,down=True):seat('NotifyPointerButton',GLib.Variant('(ib)',(code,down)))
def click(tab,code=272):
 x,y=tab['origin'];pointer(x+max(2,tab['width']/2),y+tab['height']/2);button(code);button(code,False);time.sleep(.25)
bus=Gio.bus_get_sync(Gio.BusType.SESSION,None);service='org.gnome.Mutter.RemoteDesktop';session=None
try:
 start([a.binary,'--socket',sock,'serve'],'daemon');eventually(sock.exists)
 session=bus.call_sync(service,'/org/gnome/Mutter/RemoteDesktop',service,'CreateSession',None,None,Gio.DBusCallFlags.NONE,5000,None).unpack()[0]
 def seat(method,args=None):return bus.call_sync(service,session,service+'.Session',method,args,None,Gio.DBusCallFlags.NONE,5000,None)
 seat('Start');pointer(1,400);press(194)
 seeds=[rpc('session.create',{'name':'generated-'+str(i),'argv':['/bin/sleep','600']})['session']for i in range(4)]
 baseline=panes();problems=[]
 def look(name):
  time.sleep(.8);state=chrome();save(name,state);layout=state['tab_layout']
  for row in range(layout['rows']):
   members=[t for t in layout['tabs']if t['row']==row]
   gap=layout['available'][row]-layout['row_widths'][row]
   info=dict(case=name,row=row,window=state['window_width'],available=layout['available'][row],gap=gap,arrows=layout['arrows'][row]['visible'],widths=[t['width']for t in members],requests=[t['width_request']for t in members])
   bad=len(set(info['widths']))>1 or(not info['arrows']and not -2<=gap<=max(6,len(members)*3))
   print(json.dumps({'BAD':bad,**info}),flush=True)
   if bad:problems.append(info)
 def launch(name,*extra):
  for n in ['gui-request.json','gui-response.json']:(r/n).unlink(missing_ok=True)
  return start([a.gui,'--socket',sock,'--allow-workspace-control','--fixture-dir',r,*extra],name)
 def close(gui):
  command('workspace-close');gui.wait(timeout=10)
 def sessions(n):return [x for s in seeds[:n]for x in('--session',s)]
 for two,maximized in [(False,True),(True,True),(True,False)]:
  tag=f'{two}-{maximized}';count=4
  # A restart restores the saved tabs, then a saved layout is rebuilt in place.
  gui=launch('make-'+tag,*sessions(count));eventually(lambda:command('inspect').get('tabs')==count,15)
  command('chrome',two_tab_rows=two,maximized=maximized);look('opened-'+tag);close(gui)
  gui=launch('restore-'+tag);eventually(lambda:command('inspect').get('tabs')==count,15);look('startup-'+tag)
  saved=rpc('workspace.save',{'name':'Layout '+tag},gui=True)
  rpc('workspace.restore',{'id':saved['id']},gui=True);look('in-place-'+tag)
  close(gui)
 # Restarting an ended tab attaches its replacement and closes the old page in
 # one turn, so the row sees the same tab count with a new, unsized tab.
 for two in [False,True]:
  ended=[rpc('session.create',{'name':'ended-'+str(i),'argv':['/bin/sleep','600']})['session']for i in range(3)]
  gui=launch('replace-'+str(two),'--new-instance','--session',seeds[0],*[x for s in ended for x in('--session',s)])
  eventually(lambda:command('inspect').get('tabs')==4,15);command('chrome',two_tab_rows=two,maximized=True);look('before-replace-'+str(two))
  for n,s in enumerate(ended):
   old={t['id']for t in tabs()}
   command('tab-select',tab=1);time.sleep(.3);os.kill(rpc('pane.list',{'session':s})[0]['pid'],15);eventually(lambda:command('terminal-recovery',view=1)['ended'],8)
   command('terminal-recovery',view=1,operation='terminal-replace-ended')
   eventually(lambda:len(tabs())==4 and len({t['id']for t in tabs()}-old)==1,10);look(f'replaced-{two}-{n}')
  gui.terminate();gui.wait(timeout=10)
 save('problems',problems);assert set(baseline.items())<=set(panes().items());assert not problems,('UNSCALED_TABS',[p['case']for p in problems])
 (Path(a.evidence)/'acceptance.json').write_text(json.dumps({'PASS':True,'scope':'Isolated native compositor: startup restore, in-place layout restore and ended-tab replacement keep equal full-row tab widths; owner desktop untouched'},indent=2)+'\n')
finally:
 if session:
  try:seat('Stop')
  except Exception:pass
 for q in reversed(children):
  if q.poll()is None:q.terminate()
 for q in reversed(children):
  try:q.wait(timeout=5)
  except subprocess.TimeoutExpired:q.kill();q.wait()
