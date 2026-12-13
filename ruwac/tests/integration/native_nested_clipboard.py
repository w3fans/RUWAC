#!/usr/bin/env python3
"""Native nested-session copy to the desktop CLIPBOARD; private seat only.

GUI -> outer engine pane -> nested `ruwac -r inner` client -> inner engine.
Checks that the selection made in a nested bash pane, and an application's
OSC 52 CLIPBOARD write backed by a click, reach the desktop CLIPBOARD as read
by another Wayland client, and that an unsolicited OSC 52 write does not.
--inner-binary/--outer-binary run the inner/outer engine from another (e.g. preserved older)
release; its OSC 52 CLIPBOARD result is then recorded, not asserted.
"""
import argparse,json,os,re,shlex,subprocess,sys,tempfile,time
from contextlib import ExitStack
from pathlib import Path
import gi
gi.require_version('Gdk','4.0');gi.require_version('Gtk','4.0')
from gi.repository import Gdk,Gio,GLib,GObject,Gtk
Gtk.init()
from spike import Client,eventually
from remote_audio_forward import start_fixture_sshd
p=argparse.ArgumentParser()
for name in ['binary','gui','evidence']:p.add_argument('--'+name,type=Path,required=True)
p.add_argument('--delayed-primary', action='store_true',
               help='Verify delayed desktop PRIMARY with a supporting outer engine')
p.add_argument('--delayed-primary-only', action='store_true',
               help='Run only the delayed desktop PRIMARY regression')
p.add_argument('--cross-ssh-primary', action='store_true',
               help='Select shell output in an SSH-attached RUWAC and paste PRIMARY into an independent SSH terminal')
p.add_argument('--osc52-only', action='store_true',
               help='Verify nested application OSC 52 writes with and without native mouse consent')
p.add_argument('--kimi-node-selection', action='store_true',
               help='Verify nested selection and application mouse routing for the Kimi Code Node process title')
p.add_argument('--inner-binary',type=Path);p.add_argument('--outer-binary',type=Path);p.add_argument('--baseline',action='store_true')
a=p.parse_args();assert os.environ.get('WAYLAND_DISPLAY')=='ruwac-test'
if sum((a.cross_ssh_primary, a.kimi_node_selection, a.osc52_only)) > 1 or (
    (a.cross_ssh_primary or a.kimi_node_selection or a.osc52_only)
    and (a.delayed_primary or a.delayed_primary_only or a.baseline)
):
 p.error('Choose an individual native clipboard acceptance scenario')
inner_binary=a.inner_binary or a.binary;outer_binary=a.outer_binary or a.binary;legacy_inner=a.inner_binary is not None
r=Path(tempfile.mkdtemp(prefix='nested-clipboard-',dir=a.evidence));r.chmod(0o700)
env={**os.environ,'GTK_A11Y':'none','GSETTINGS_BACKEND':'memory','SHELL':'/bin/bash','TERM':'xterm-256color'}
for name in ['HOME','XDG_CONFIG_HOME','XDG_DATA_HOME','XDG_CACHE_HOME']:
 q=r/name;q.mkdir(mode=0o700);env[name]=str(q)
for name in ['RUWAC_SOCKET','RUWAC_SESSION','RUWAC_PANE','TMUX','STY']:env.pop(name,None)
(r/'rc').write_text("PS1='$ '\nunset PROMPT_COMMAND\n")
producer=r/'producer.py';producer.write_text("""import base64,os,sys,time,tty
tty.setraw(0)
os.write(1,b'\\x1b[?1000h\\x1b[?1006hOSC52_PRODUCER_READY\\r\\n')
def offer(text):os.write(1,b'\\x1b]52;c;'+base64.b64encode(text.encode())+b'\\x07')
if sys.argv[1:]==['unsolicited']:
 time.sleep(1.5);offer('UNSOLICITED clipboard write')
 os.write(1,b'OSC52_UNSOLICITED_SENT\\r\\n')
count=0;pending=b''
while True:
 data=os.read(0,256)
 if not data or b'\\x03' in data:break
 pending+=data
 while b'\\x1b[<' in pending:
  start=pending.index(b'\\x1b[<');end=min([i for i in(pending.find(b'M',start),pending.find(b'm',start))if i>=0],default=-1)
  if end<0:break
  report=pending[start:end+1];pending=pending[end+1:]
  if report.endswith(b'm'):
   count+=1;offer('osc52 clipboard text '+str(count))
""")
# The release runner nests evidence directories, which may exceed the Unix socket limit.
sockets=tempfile.TemporaryDirectory(prefix='ncp-',dir=os.environ.get('RUWAC_VERIFICATION_TMP','/tmp'))
socket_root=Path(sockets.name)
children=[];seq=0;outer=socket_root/'outer'/'c.sock';inner=socket_root/'inner'/'c.sock';peer_socket=socket_root/'peer'/'c.sock';seat_path=None;display=None
for q in [outer,inner]:q.parent.mkdir(mode=0o700)
bus=Gio.bus_get_sync(Gio.BusType.SESSION,None);service='org.gnome.Mutter.RemoteDesktop'
def seat(method,args=None):return bus.call_sync(service,seat_path,service+'.Session',method,args,None,Gio.DBusCallFlags.NONE,5000,None)
def start(argv,name):
 q=subprocess.Popen(list(map(str,argv)),env=env,stdout=(r/(name+'.log')).open('wb'),stderr=subprocess.STDOUT);children.append(q);return q
def rpc(sock,method,args=None):
 with Client(sock)as c:return c.call(method,args)
def pump():
 context=GLib.MainContext.default()
 for _ in range(64):
  if not context.pending():break
  context.iteration(False)
def command(action,**kw):
 global seq
 seq+=1;tmp=r/'request.tmp';tmp.write_text(json.dumps(dict(seq=seq,action=action,**kw)));tmp.replace(r/'gui-request.json')
 def response():
  pump()
  try:q=json.loads((r/'gui-response.json').read_text());return q['result']if q['seq']==seq else None
  except(OSError,ValueError):return None
 return eventually(response,12)
def key(code,pressed):seat('NotifyKeyboardKeycode',GLib.Variant('(ub)',(code,pressed)));time.sleep(.03)
def chord(code,shift=False):
 key(29,True)
 if shift:key(42,True)
 key(code,True);key(code,False)
 if shift:key(42,False)
 key(29,False);time.sleep(.3)
def clipboard_text(primary=False, view=0):
 """Read the compositor offer with this independent native client."""
 results=[]
 reader=Gtk.Window()
 reader.set_default_size(200,100)
 reader.present()
 clip=display.get_primary_clipboard() if primary else display.get_clipboard()
 selection='PRIMARY' if primary else 'CLIPBOARD'
 def offered_text():
  pump()
  return reader.is_active() and clip.get_formats().contain_gtype(GObject.TYPE_STRING)
 def done(obj,result):
  try:results.append(obj.read_text_finish(result))
  except GLib.Error as error:results.append(error)
 def value():
  pump()
  return results if results else None
 try:
  # On Wayland, a new window can become active before the compositor
  # announces the selection and GDK advertises its text representation.
  try:eventually(offered_text,8)
  except AssertionError as error:
   raise AssertionError({'selection':selection,'reader_active':reader.is_active(),
                         'offered_formats':list(clip.get_formats().get_mime_types())}) from error
  clip.read_text_async(None,done)
  eventually(value,8)
  if isinstance(results[0],GLib.Error):
   raise AssertionError(f'Could not read independent Wayland {selection}: {results[0]}')
  return results[0]
 finally:
  reader.close();pump()
  eventually(lambda:command('inspect',view=view)['active'],8);command('focus-view',view=view);time.sleep(.2)
def set_clipboard(text):
 """Another native client owns CLIPBOARD with `text` (a real input serial is required)."""
 reader=Gtk.Window();reader.set_default_size(200,100);reader.present()
 def focused():
  pump();return reader.is_active()
 eventually(focused,8);key(194,True);key(194,False);pump()
 display.get_clipboard().set_content(Gdk.ContentProvider.new_for_value(text))
 for _ in range(10):
  pump();time.sleep(.02)
 reader.close();pump()
 eventually(lambda:command('inspect')['active'],8);command('focus-view',view=0);time.sleep(.2)
def screen_lines(view=0):
 cells=command('history-viewport',view=view).get('cells')or[]
 return[''.join(c[0]for c in line if c[1]!=True)for line in cells]
def locate(text, view=0):
 def found():
  for row,line in enumerate(screen_lines(view)):
   col=line.find(text)
   if col>=0:return(row,col)
 return eventually(found,12)
def pointer_to(col,row,view=0):
 info=command('inspect',view=view);assert info['active'];ox,oy=info['area_origin'];cw,ch=info['cell_metrics']
 seat('NotifyPointerMotionRelative',GLib.Variant('(dd)',(-10000.,-10000.)));time.sleep(.03)
 dx,dy=ox+(col+.5)*cw,oy+(row+.5)*ch
 # Use the same small pointer motions as the native word-selection fixture.
 steps=12 if a.cross_ssh_primary or a.osc52_only else 1
 for _ in range(steps):
  seat('NotifyPointerMotionRelative',GLib.Variant('(dd)',(dx/steps,dy/steps)))
  time.sleep(.015)
 time.sleep(.08)
 return cw
def drag(text,shift=False,view=0):
 row,col=locate(text,view=view);cw=pointer_to(col,row,view=view)
 if shift:key(42,True)
 seat('NotifyPointerButton',GLib.Variant('(ib)',(272,True)));time.sleep(.08)
 steps=len(text)-1
 for _ in range(steps):
  seat('NotifyPointerMotionRelative',GLib.Variant('(dd)',(cw,0.)));time.sleep(.02)
 time.sleep(.1);seat('NotifyPointerButton',GLib.Variant('(ib)',(272,False)));time.sleep(.1)
 if shift:key(42,False)
 time.sleep(.6)
def click(text):
 row,col=locate(text);pointer_to(col,row)
 seat('NotifyPointerButton',GLib.Variant('(ib)',(272,True)));time.sleep(.08)
 seat('NotifyPointerButton',GLib.Variant('(ib)',(272,False)));time.sleep(.8)
def ssh_terminal(root, cleanup, argv):
 user, port, identity, known, _ = start_fixture_sshd(env, root, cleanup, permit_tty=True)
 route = ['ssh', '-tt', '-F', '/dev/null', '-p', str(port), '-i', str(identity),
          '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'StrictHostKeyChecking=yes',
          '-o', f'UserKnownHostsFile={known}', '--', f'{user}@127.0.0.1', shlex.join(argv)]
 return route, port, known.read_bytes().split()[-1]
checks=[];failures=[];observed={};cases=[]
def check(name,ok,detail):
 observed[name]=detail
 if ok:checks.append(name)
 else:failures.append(name)
cleanup=ExitStack()
try:
 seat_path=bus.call_sync(service,'/org/gnome/Mutter/RemoteDesktop',service,'CreateSession',None,None,Gio.DBusCallFlags.NONE,5000,None).unpack()[0];seat('Start');seat('NotifyPointerMotionRelative',GLib.Variant('(dd)',(1.,1.)));key(194,True);key(194,False)
 start([inner_binary,'--socket',inner,'serve'],'inner-daemon');eventually(inner.exists)
 if a.kimi_node_selection:
  fixture = Path(__file__).resolve().parents[1] / 'fixtures' / 'kimi_node_title.c'
  node = r / 'node'
  kimi_log = r / 'fixture-mouse.input'
  subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-o', str(node), str(fixture)], check=True)
  inner_argv = ['/bin/bash', '-c', 'export RUWAC_KIMI_FIXTURE_LOG="$2"; exec -a kimi-code "$1" ""',
                'generated-kimi-node', str(node), str(kimi_log)]
 else:
  inner_argv = ['/bin/bash','--rcfile',str(r/'rc'),'-i']
 inner_ids=rpc(inner,'session.create',{'name':'inner','argv':inner_argv})
 start([outer_binary,'--socket',outer,'serve'],'outer-daemon');eventually(outer.exists)
 inner_client = [str(a.binary), '--socket', str(inner), '-r', 'inner']
 if a.cross_ssh_primary:
  inner_client, source_port, source_host_key = ssh_terminal(r, cleanup, inner_client)
 outer_ids = rpc(outer, 'session.create', {'name': 'outer', 'argv': inner_client})
 tabs = ['--session', outer_ids['session']]
 if a.cross_ssh_primary:
  received_ssh = r / 'ssh-primary-receiver.bin'
  receiver = Path(__file__).resolve().parents[1] / 'fixtures' / 'receiver.py'
  receiver_root = r / 'receiver-ssh'
  receiver_root.mkdir(mode=0o700)
  receiver_route, receiver_port, receiver_host_key = ssh_terminal(
      receiver_root, cleanup, [sys.executable, str(receiver), str(received_ssh)])
  distinct = source_port != receiver_port and source_host_key != receiver_host_key
  assert distinct
  other = rpc(outer, 'session.create', {'name': 'Independent SSH receiver', 'argv': receiver_route})
  rpc(outer, 'pane.wait', {'pane': other['pane'], 'contains': 'RUWAC_RECEIVER_READY', 'timeout_ms': 5000})
  tabs.extend(['--session', other['session']])
  shell = ['/bin/bash', '--rcfile', str(r / 'rc'), '-i']
  shell_routes = (
      ('LOCAL', shell, 'PRIMARY_local_ls_output'),
      ('DIRECT-SSH', [*receiver_route[:-1], shlex.join(shell)], 'PRIMARY_direct_ssh_ls_output'),
  )
  shell_targets = []
  for route, argv, marker in shell_routes:
   target = rpc(outer, 'session.create', {'name': f'{route} shell selection', 'argv': argv})
   shell_targets.append((route, target['pane'], marker))
   tabs.extend(['--session', target['session']])
  received_nested = r / 'nested-primary-receiver.bin'
  nested = rpc(inner, 'session.create', {'name': 'Nested PRIMARY receiver',
      'argv': [sys.executable, str(receiver), str(received_nested)]})
  nested_argv = [*inner_client[:-1], shlex.join([str(a.binary), '--socket', str(inner), '-r', nested['session']])]
  nested_view = rpc(outer, 'session.create', {'name': 'SSH nested receiver', 'argv': nested_argv})
  received_local = r / 'local-primary-receiver.bin'
  local = rpc(outer, 'session.create', {'name': 'Local PRIMARY receiver',
      'argv': [sys.executable, str(receiver), str(received_local)]})
  for target in (nested_view, local):
   tabs.extend(['--session', target['session']])
  # The second SSH host models its own engine, PTY and Screen clipboard buffer.
  peer_socket.parent.mkdir(mode=0o700)
  start([inner_binary, '--socket', peer_socket, 'serve'], 'peer-daemon')
  eventually(peer_socket.exists)
  received_peer = r / 'peer-primary-receiver.bin'
  peer_receiver = rpc(peer_socket, 'session.create', {'name': 'Peer nested PRIMARY receiver',
      'argv': [sys.executable, str(receiver), str(received_peer)]})
  peer_argv = [*receiver_route[:-1], shlex.join([str(a.binary), '--socket', str(peer_socket), '-r', peer_receiver['session']])]
  peer_view = rpc(outer, 'session.create', {'name': 'Peer SSH nested receiver', 'argv': peer_argv})
  tabs.extend(['--session', peer_view['session']])
 app=start([a.gui,'--new-instance','--socket',outer,*tabs,'--fixture-dir',r],'GUI')
 eventually(lambda:command('inspect')['tabs']==len(tabs)//2,15)
 if a.cross_ssh_primary:
  command('tab-select', tab=0)
 command('focus-view',view=0)
 # Pointer coordinates are relative to the window; align its origin to the owned display.
 command('chrome', maximized=True)
 eventually(lambda: command('chrome')['maximized'], 8)
 command('focus-view', view=0)
 display=Gdk.Display.get_default();assert display is not None
 observed['inner_engine']=subprocess.run([str(inner_binary),'--version'],capture_output=True,text=True).stdout.strip()
 if a.kimi_node_selection:
  def click_agent():
   row,col=locate('KIMI_NODE_READY')
   pointer_to(col+3,row)
   start=len(kimi_log.read_bytes())
   seat('NotifyPointerButton', GLib.Variant('(ib)', (272, True)))
   time.sleep(.15)
   seat('NotifyPointerButton', GLib.Variant('(ib)', (272, False)))
   return eventually(lambda: re.search(rb'\x1b\[<0;\d+;\d+m', kimi_log.read_bytes()[start:]) is not None,5)
  received_click = click_agent()
  seat('NotifyPointerAxis',GLib.Variant('(ddu)',(0.,-30.,0)))
  seat('NotifyPointerAxis',GLib.Variant('(ddu)',(0.,-30.,1)))
  received_wheel = eventually(lambda: b'\x1b[<64;' in kimi_log.read_bytes(),5)
  prior_mouse = len(kimi_log.read_bytes())
  expected = 'Generated Kimi selection'
  drag(expected)
  independent_text = clipboard_text(primary=True)
  drag_log = kimi_log.read_bytes()[prior_mouse:]
  drag_bytes = sum(len(event) for event in re.findall(rb'\x1b\[<(?:0|32);\d+;\d+[Mm]', drag_log))
  click_after_selection = click_agent()
  probe=rpc(inner,'agent.probe',{'pane':inner_ids['pane']})
  observations={'input_route':'mutter', 'provider_detected':probe['process_detected'] and probe['adapter']=='kimi',
                'external_primary_hex':(independent_text or '').encode().hex(), 'drag_bytes':drag_bytes,
                'normal_click_reached_application':bool(received_click and click_after_selection),
                'wheel_reached_application':bool(received_wheel)}
  passed = observations['provider_detected'] and independent_text==expected and drag_bytes==0 and received_click and click_after_selection and received_wheel
  case='NATIVE-KIMI-NODE-MOUSE-SELECTION'
  cases.append({'id':case,'status':'PASS' if passed else 'FAIL','observations':observations})
  check(case,passed,observations)
 elif a.cross_ssh_primary:
  expected_text = 'PRIMARY_cross_endpoint_ls_output'
  generated = r / 'listed-directory'
  generated.mkdir(mode=0o700)
  (generated / expected_text).touch()
  rpc(inner, 'pane.sendText', {'pane': inner_ids['pane'],
      'text': 'clear; ls -1 -- ' + shlex.quote(str(generated)) + '\r'})
  drag(expected_text)
  independent_text = clipboard_text(primary=True)
  source_screen = rpc(inner, 'pane.capture', {'pane': inner_ids['pane']})['text']
  rpc(outer, 'buffer.set', {'session': other['session'], 'text': 'Stale independent Screen buffer'})
  command('tab-select', tab=1)
  command('focus-view', view=1)
  def receiver_ready():
   info = command('inspect', view=1)
   return (info['active'] and info['target'] == other['pane'] and info['selected_tab'] == 1
       and info['clipboard_owner'] == other['session']
       and command('history-viewport', view=1)['focus'])
  eventually(receiver_ready, 5)
  assert independent_text == expected_text, {'desktop_primary': independent_text}
  row, col = locate('RUWAC_RECEIVER_READY', view=1)
  pointer_to(col, row, view=1)
  seat('NotifyPointerButton', GLib.Variant('(ib)', (274, True)))
  time.sleep(.08)
  seat('NotifyPointerButton', GLib.Variant('(ib)', (274, False)))
  try:
   eventually(lambda: received_ssh.stat().st_size, 5)
  except AssertionError as error:
   raise AssertionError({'selected_view': command('inspect', view=1),
                         'desktop_primary': independent_text,
                         'receiver_bytes': received_ssh.read_bytes().hex()}) from error
  time.sleep(.15)
  actual = received_ssh.read_bytes()
  expected = expected_text.encode()
  source_unchanged = rpc(inner, 'pane.capture', {'pane': inner_ids['pane']})['text'] == source_screen
  observations = {'selection_route': 'mutter-unmodified-drag', 'paste_route': 'mutter-middle-click',
                  'independent_ssh_endpoints': distinct, 'source_unchanged': source_unchanged,
                  'desktop_primary_hex': (independent_text or '').encode().hex(),
                  'received_hex': actual.hex(), 'expected_hex': expected.hex()}
  passed = independent_text == expected_text and actual == expected and source_unchanged
  case = 'NATIVE-PRIMARY-CROSS-SSH'
  cases.append({'id': case, 'status': 'PASS' if passed else 'FAIL', 'observations': observations})
  check(case, passed, observations)
  shell_panes = {2: shell_targets[0][1], 3: shell_targets[1][1]}
  nested_receivers = {4: (inner, nested['session']), 6: (peer_socket, peer_receiver['session'])}
  def transfer_primary(route, source_view, target_view, target, receiver_file):
   if source_view == 0:
    source_socket, source_pane, visible_pane = inner, inner_ids['pane'], outer_ids['pane']
   else:
    source_socket = outer
    source_pane = visible_pane = shell_panes[source_view]
   marker = 'PRIMARY_' + route.lower().replace('-', '_')
   listed = generated / route
   listed.mkdir(mode=0o700)
   (listed / marker).touch()
   select_view(source_view, visible_pane)
   rpc(source_socket, 'pane.sendText', {'pane': source_pane,
       'text': 'clear; ls -1 -- ' + shlex.quote(str(listed)) + '\r'})
   drag(marker, view=source_view)
   desktop_text = clipboard_text(primary=True, view=source_view)
   source_before = rpc(source_socket, 'pane.capture', {'pane': source_pane})['text']
   select_view(target_view, target['pane'])
   rpc(outer, 'buffer.set', {'session': target['session'], 'text': 'Obsolete outer selection'})
   if target_view in nested_receivers:
    nested_socket, nested_session = nested_receivers[target_view]
    rpc(nested_socket, 'buffer.set', {'session': nested_session, 'text': 'Obsolete nested selection'})
   row, col = locate('RUWAC_RECEIVER_READY', view=target_view)
   pointer_to(col, row, view=target_view)
   receivers = (received_ssh, received_nested, received_local, received_peer)
   before = {path: path.read_bytes() for path in receivers}
   seat('NotifyPointerButton', GLib.Variant('(ib)', (274, True)))
   time.sleep(.08)
   seat('NotifyPointerButton', GLib.Variant('(ib)', (274, False)))
   try:
    eventually(lambda: receiver_file.stat().st_size > len(before[receiver_file]), 6)
   except AssertionError:
    # Record the observed bytes and fail this named case even if none arrived.
    pass
   time.sleep(.15)
   after = {path: path.read_bytes() for path in receivers}
   actual = after[receiver_file][len(before[receiver_file]):]
   wrong_bytes = sum(len(after[path]) - len(before[path]) for path in receivers if path != receiver_file)
   source_unchanged = rpc(source_socket, 'pane.capture', {'pane': source_pane})['text'] == source_before
   observations = {'selection_route': 'mutter-unmodified-drag', 'paste_route': 'mutter-middle-click',
       'desktop_primary_hex': (desktop_text or '').encode().hex(), 'received_hex': actual.hex(),
       'expected_hex': marker.encode().hex(), 'inactive_receiver_bytes': wrong_bytes,
       'source_unchanged': source_unchanged}
   if target_view in nested_receivers:
    observations['independent_ssh_endpoints'] = distinct
   case = 'NATIVE-PRIMARY-' + route
   passed = desktop_text == marker and actual == marker.encode() and wrong_bytes == 0 and source_unchanged
   cases.append({'id': case, 'status': 'PASS' if passed else 'FAIL', 'observations': observations})
   check(case, passed, observations)

  def select_view(view, pane):
   command('tab-select', tab=view)
   command('focus-view', view=view)
   def ready():
    info = command('inspect', view=view)
    return (info['active'] and info['target'] == pane and info['selected_tab'] == view
        and command('history-viewport', view=view)['focus'])
   eventually(ready, 5)

  for view, (route, pane, marker) in enumerate(shell_targets, start=2):
   listed = generated / f'case-{view}'
   listed.mkdir(mode=0o700)
   (listed / marker).touch()
   command('tab-select', tab=view)
   command('focus-view', view=view)
   eventually(lambda: command('inspect', view=view)['target'] == pane)
   rpc(outer, 'pane.wait', {'pane': pane, 'contains': '$', 'timeout_ms': 5000})
   rpc(outer, 'pane.sendText', {'pane': pane, 'text': 'clear; ls -1 -- ' + shlex.quote(str(listed)) + '\r'})
   drag(marker, view=view)
   independent_text = clipboard_text(primary=True, view=view)
   observations = {'selection_route': 'mutter-unmodified-drag', 'command': 'ls',
                   'desktop_primary_hex': (independent_text or '').encode().hex()}
   case = f'NATIVE-{route}-SHELL-PRIMARY-SELECTION'
   passed = independent_text == marker
   cases.append({'id': case, 'status': 'PASS' if passed else 'FAIL', 'observations': observations})
   check(case, passed, observations)
  for path in (received_nested, received_local, received_peer):
   eventually(path.exists, 5)
  transfer_primary('LOCAL-TO-SSH', 2, 1, other, received_ssh)
  transfer_primary('SSH-TO-NESTED', 3, 4, nested_view, received_nested)
  transfer_primary('SSH-TO-LOCAL', 3, 5, local, received_local)
  transfer_primary('LOCAL-TO-LOCAL', 2, 5, local, received_local)
  transfer_primary('NESTED-TO-NESTED', 0, 6, peer_view, received_peer)
 elif not a.delayed_primary_only and not a.osc52_only:
  rpc(inner,'pane.sendText',{'pane':inner_ids['pane'],'text':'clear; echo NESTCOPY_alpha_beta; echo SHIFTCOPY_delta_eps\r'})
  locate('SHIFTCOPY_delta_eps')

  set_clipboard('clipboard sentinel 1')
  drag('NESTCOPY_alpha_beta');chord(46,shift=True)
  got=clipboard_text()
  check('nested bash drag then Ctrl+Shift+C sets desktop CLIPBOARD',got=='NESTCOPY_alpha_beta',{'clipboard':got,'primary':clipboard_text(primary=True),'buffer':rpc(inner,'buffer.get',{'session':inner_ids['session']}).get('text')})

  # The view owns CLIPBOARD now. An unfocused data-control client (wl-copy, as
  # Claude Code uses natively) replaces it; the focused view must paste the new text.
  pasted=r/'pasted.txt'
  rpc(inner,'pane.sendText',{'pane':inner_ids['pane'],'text':'clear; echo READ_PASTE; IFS= read -r line; printf %s "$line" > '+str(pasted)+'\r'})
  locate('READ_PASTE');time.sleep(.3)
  q=subprocess.run(['wl-copy','external unfocused copy 1'],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10);time.sleep(.8)
  chord(47,shift=True);time.sleep(.6)
  rpc(inner,'pane.sendText',{'pane':inner_ids['pane'],'text':'\r'})
  got=eventually(lambda:pasted.read_text() if pasted.exists() else None,8)
  check('focused view pastes text an unfocused client copied after the view',got=='external unfocused copy 1',{'pasted':got,'wl_copy_exit':q.returncode,'desktop':clipboard_text()})
  rpc(inner,'pane.sendText',{'pane':inner_ids['pane'],'text':'clear; echo NESTCOPY_alpha_beta; echo SHIFTCOPY_delta_eps\r'})
  locate('SHIFTCOPY_delta_eps')

  set_clipboard('clipboard sentinel 2')
  drag('SHIFTCOPY_delta_eps',shift=True);chord(46,shift=True)
  got=clipboard_text()
  check('nested Shift+drag then Ctrl+Shift+C sets desktop CLIPBOARD',got=='SHIFTCOPY_delta_eps',{'clipboard':got})

  # Drag above the window: the selection continues into history beyond the
  # visible page, and a release outside the terminal still completes it.
  rpc(inner,'pane.sendText',{'pane':inner_ids['pane'],'text':'clear; i=1; while [ $i -le 300 ]; do echo edge-$i; i=$((i+1)); done\r'})
  locate('edge-300');time.sleep(.5)
  visible=[int(n) for line in screen_lines() for n in __import__('re').findall(r'edge-(\d+)',line)]
  row,col=locate('edge-%d'%max(visible));cw=pointer_to(col,row)
  seat('NotifyPointerButton',GLib.Variant('(ib)',(272,True)));time.sleep(.1)
  info=command('inspect',view=0);oy=info['area_origin'][1];ch=info['cell_metrics'][1]
  for _ in range(row+4):
   seat('NotifyPointerMotionRelative',GLib.Variant('(dd)',(0.,-ch)));time.sleep(.03)
  time.sleep(1.5);seat('NotifyPointerButton',GLib.Variant('(ib)',(272,False)));time.sleep(.8)
  selected=rpc(inner,'buffer.get',{'session':inner_ids['session']}).get('text') or ''
  numbers=[int(n) for n in __import__('re').findall(r'edge-(\d+)',selected)]
  check('drag above the window selects history beyond the visible page',bool(numbers) and min(numbers)<min(visible),
   {'first_visible':min(visible),'selected_first':min(numbers) if numbers else None,'selected_lines':len(numbers)})
 if not (a.delayed_primary_only or a.kimi_node_selection or a.cross_ssh_primary):
  original = 'clipboard sentinel 3'
  set_clipboard(original)
  rpc(inner, 'pane.sendText', {'pane': inner_ids['pane'],
      'text': 'clear; ' + shlex.join([sys.executable, str(producer), 'unsolicited']) + '\r'})
  locate('OSC52_PRODUCER_READY')
  # Keep the existing observation window for unsolicited publication.
  time.sleep(3.5)
  # The marker follows the OSC write through the same nested PTY stream.
  locate('OSC52_UNSOLICITED_SENT')
  got = clipboard_text()
  preserved = got == original
  check('unsolicited application OSC 52 CLIPBOARD write is ignored', preserved, {'clipboard': got})
  cases.append({'id': 'NATIVE-OSC52-NESTED-UNSOLICITED-REFUSED',
                'status': 'PASS' if preserved else 'FAIL',
                'observations': {'external_clipboard_hex': (got or '').encode().hex(),
                                 'application_offer_emitted': True}})

  click('OSC52_PRODUCER_READY')
  got = clipboard_text()
  name = 'application OSC 52 CLIPBOARD write after a click reaches desktop CLIPBOARD'
  if legacy_inner:
   observed['legacy_inner_osc52_clipboard'] = got
   checks.append('legacy inner engine OSC 52 CLIPBOARD result recorded')
  else:
   published = got == 'osc52 clipboard text 1'
   check(name, published, {'clipboard': got})
   cases.append({'id': 'NATIVE-OSC52-NESTED-USER-CLICK-PUBLISHES',
                 'status': 'PASS' if published else 'FAIL',
                 'observations': {'external_clipboard_hex': (got or '').encode().hex(),
                                  'consent_route': 'mutter-application-click'}})

 if a.delayed_primary or a.delayed_primary_only:
  # Change the foreground to the raw receiver, then offer PRIMARY from its
  # own Wayland client. The internal Screen buffer deliberately differs.
  if not a.delayed_primary_only:
   chord(46)
  locate('$ ')
  fixtures = Path(__file__).resolve().parents[1] / 'fixtures'
  stale = 'Stale internal selection'
  desktop = 'Current desktop PRIMARY žółć'
  received = r / 'primary-received.bin'
  provider = r / 'delayed-primary'
  (r / 'generated.txt').write_text(desktop, encoding='utf-8')
  flags = shlex.split(subprocess.check_output(['pkg-config', '--cflags', '--libs', 'gtk4'], text=True))
  subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-o', str(provider),
                  str(fixtures / 'delayed_png_offer.c'), *flags], check=True)
  peer = start([provider, r, '--primary'], 'delayed-primary')

  def switch_window():
   key(56, True);key(15, True);key(15, False);key(56, False)
   time.sleep(.2)

  def offer_primary():
   assert peer.poll() is None
   key(194, True);key(194, False)
   time.sleep(.15)
   if (r / 'delayed-png-offered').exists():
    return True
   switch_window()

  eventually(offer_primary, 8)
  for _ in range(8):
   if command('inspect')['active']:
    break
   switch_window()
  assert command('inspect')['active']
  command('focus-view', view=0)
  raw_command = shlex.join([sys.executable, str(fixtures / 'receiver.py'), str(received)])
  decoy = r / 'primary-decoy.bin'
  second = rpc(inner, 'session.create', {
   'name': 'Unselected session',
   'argv': [sys.executable, str(fixtures / 'receiver.py'), str(decoy)],
  })
  rpc(inner, 'pane.wait', {'pane': second['pane'], 'contains': 'RUWAC_RECEIVER_READY', 'timeout_ms': 5000})
  rpc(inner, 'pane.sendText', {'pane': inner_ids['pane'], 'text': raw_command + '\r'})
  row, col = locate('RUWAC_RECEIVER_READY')
  rpc(inner, 'buffer.set', {'session': inner_ids['session'], 'text': stale})
  pointer_to(col, row)
  seat('NotifyPointerButton', GLib.Variant('(ib)', (274, True)))
  time.sleep(.08)
  seat('NotifyPointerButton', GLib.Variant('(ib)', (274, False)))
  eventually((r / 'png-read-started').exists, 4)
  # Hold the real clipboard owner beyond either legacy fallback deadline.
  time.sleep(1.0)
  early = received.read_bytes()
  (r / 'release-png').touch()
  eventually((r / 'png-released').exists, 4)
  eventually(lambda: received.stat().st_size, 4)
  time.sleep(.2)
  final = received.read_bytes()
  expected = desktop.encode('utf-8')
  passed = early == b'' and final == expected and decoy.stat().st_size == 0
  observations = {'input_route': 'mutter-middle-click', 'early_hex': early.hex(),
                  'receiver_hex': final.hex(), 'expected_hex': expected.hex(),
                  'stale_hex': stale.encode('utf-8').hex(), 'decoy_bytes': decoy.stat().st_size}
  case = 'NATIVE-NESTED-PRIMARY-DELAYED'
  cases.append({'id': case, 'status': 'PASS' if passed else 'FAIL', 'observations': observations})
  check(case, passed, observations)

 command('workspace-close');app.wait(timeout=8)
 if a.baseline:
  assert failures,{'baseline_unexpectedly_passed':checks}
  result=dict(PASS=True,baseline=True,baseline_failures=failures,checks=checks,observed=observed)
 else:
  result=dict(PASS=not failures,checks=checks,observed=observed,legacy_inner=legacy_inner,real_PTY_and_native_input=True,physical_input=False,owner_desktop_used=False)
 if cases:
  result['cases'] = cases
 (a.evidence/'acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
 if not a.baseline:
  assert not failures,{'failures':failures,'observed':observed}
 print(f'Nested clipboard PASS {len(checks)} checks')
finally:
 (a.evidence/'nested-clipboard-observed.json').write_text(json.dumps(dict(checks=checks,failures=failures,observed=observed),indent=2)+'\n')
 if display:display.close()
 if seat_path:
  try:seat('Stop')
  except Exception:pass
 for sock in (outer, inner, peer_socket):
  if sock.exists():
   try:rpc(sock,'daemon.stop')
   except Exception:pass
 for q in reversed(children):
  if q.poll()is None:q.terminate()
  try:q.wait(timeout=5)
  except subprocess.TimeoutExpired:q.kill();q.wait()
 cleanup.close()
 sockets.cleanup()
