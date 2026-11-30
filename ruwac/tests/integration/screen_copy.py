#!/usr/bin/env python3
"""Actual PTYs: immutable copy/search, chooser/prompt and 2–5 nested clients."""
import argparse,hashlib,json,os,signal,subprocess,sys,tempfile,time,traceback
from pathlib import Path
from spike import Client,Tui,eventually
p=argparse.ArgumentParser();p.add_argument('--binary',required=True);p.add_argument('--evidence',required=True);p.add_argument('--nested-only',action='store_true');p.add_argument('--history-engine',type=Path,help='Use an older engine for the styled-history session');a=p.parse_args()
binary=Path(a.binary).resolve();root=Path(tempfile.mkdtemp(prefix='screen-copy-',dir=a.evidence));root.chmod(0o700)
servers=[];tuis=[];children=[];results=[];receiver=Path(__file__).resolve().parents[1]/'fixtures/receiver.py'
def server(name,env=None,binary_override=None):
 directory=root/name;directory.mkdir(mode=0o700);sock=directory/'control.sock'
 proc=subprocess.Popen([str(binary_override or binary),'--socket',str(sock),'serve'],env=env,stdout=(directory/'daemon.log').open('wb'),stderr=subprocess.STDOUT);servers.append((proc,sock))
 eventually(lambda:sock.exists() and rpc(sock,'health')['ok']);return sock,directory
def rpc(sock,method,params=None,**kwargs):
 with Client(sock)as c:return c.call(method,params,**kwargs)
def case(name,fn):
 started=time.monotonic()
 try:details=fn();results.append({'id':name,'status':'PASS','seconds':time.monotonic()-started,'details':details});print(name,'PASS',flush=True)
 except Exception as e:results.append({'id':name,'status':'FAIL','error':str(e),'traceback':traceback.format_exc()});print(name,'FAIL',str(e),flush=True);raise

def cleanup():
 for ui in reversed(tuis):
  try:ui.finish('term')
  except Exception:
   if ui.p.poll()is None:ui.p.kill();ui.p.wait()
 for proc,sock in reversed(servers):
  if proc.poll()is None:
   try:rpc(sock,'daemon.stop');proc.wait(timeout=5)
   except Exception:proc.kill();proc.wait()
 for pid in children:
  try:
   if os.getsid(pid)==pid:os.killpg(pid,signal.SIGKILL)
  except ProcessLookupError:pass
 tuis.clear();servers.clear();children.clear()

def create(sock,name,directory,script=None):
 output=directory/(name+'.bin');argv=[sys.executable,str(script or receiver),str(output)]
 row=rpc(sock,'session.create',{'name':name,'argv':argv});children.append(row['pid'])
 rpc(sock,'pane.wait',{'pane':row['pane'],'contains':'RUWAC_RECEIVER_READY','timeout_ms':10000});return row,output
try:
 if not a.nested_only:
  sock,directory=server('main')
  script=directory/'history-writer.py';script.write_text("import os,sys,tty\nfrom pathlib import Path\ntty.setraw(0)\np=Path(sys.argv[1]);p.touch(mode=0o600)\nfor i in range(9000):os.write(1,('row-%05d abcdefghijklmnopqrstuvwxyz\\r\\n'%i).encode())\nos.write(1,('SELECT:ABC界e\\u0301🧪XYZ\\r\\nRECT:abcd\\r\\nRECT:1234\\r\\nWRAP:'+('W'*90)+'END\\r\\nRUWAC_RECEIVER_READY\\r\\n').encode())\nwith p.open('ab',buffering=0)as out:\n while True:\n  b=os.read(0,8192)\n  if not b:break\n  out.write(b)\n")
  row,output=create(sock,'copy',directory,script);t=Tui(binary,sock,row['session'],directory/'copy.pty');tuis.append(t);eventually(lambda:b'RUWAC' in t.data)
  def select():
   rpc(sock,'buffer.set',{'session':row['session'],'text':'KEEP-OLD-BUFFER'})
   t.send(b'\x01[g/ABC\r $\r')
   expected='ABC界e\u0301🧪XYZ';eventually(lambda:rpc(sock,'buffer.get',{'session':row['session']})['text']==expected)
   assert output.read_bytes()==b''
   t.send(b'\x01]');eventually(lambda:output.read_bytes()==expected.encode())
   return {'canonical_rows':9000,'unicode_combining_wide_emoji':True,'internal_paste_exact':True,'modal_input_leak':False}
  case('TUI-COPY-UNICODE-SEARCH',select)
  def rectangle():
   before=output.read_bytes();t.send(b'\x01[g/RECT:abcd\r5l vjlll\r');eventually(lambda:rpc(sock,'buffer.get',{'session':row['session']})['text']=='abcd\n1234')
   assert output.read_bytes()==before
   t.send(b'\x01[g/WRAP:\r $\r');eventually(lambda:rpc(sock,'buffer.get',{'session':row['session']})['text'].startswith('WRAP:'))
   # Select across the canonical physical wrap; no inserted soft-wrap newline.
   t.send(b'\x01[g/WRAP:\r j$\r');expected='WRAP:'+'W'*90+'END';eventually(lambda:rpc(sock,'buffer.get',{'session':row['session']})['text']==expected)
   assert output.read_bytes()==before
   return {'rectangle':'abcd/newline/1234','soft_wrap_joined':True}
  case('TUI-COPY-RECTANGLE-WRAP',rectangle)
  def cancel_limits():
   before=output.read_bytes();rpc(sock,'buffer.set',{'session':row['session'],'text':'PRESERVE-LIMIT'})
   start=len(t.data);t.send(b'\x01[g G$\r');eventually(lambda:b'Selection exceeds 256 KiB'in t.data[start:])
   assert rpc(sock,'buffer.get',{'session':row['session']})['text']=='PRESERVE-LIMIT'
   t.send(b'\x1b[<0;1;1M\x1b[200~\x01d\x1b[201~');time.sleep(.1);assert output.read_bytes()==before and t.p.poll()is None
   t.send(b'\x1b');eventually(lambda:b'Copy cancelled'in t.data[start:]);t.send(b'AFTER-CANCEL');eventually(lambda:output.read_bytes()==before+b'AFTER-CANCEL')
   assert rpc(sock,'buffer.get',{'session':row['session']})['text']=='PRESERVE-LIMIT'
   return {'limit_non_destructive':True,'cancel_non_destructive':True,'mouse_and_bracketed_paste_not_forwarded':True}
  case('TUI-COPY-CANCEL-LIMIT-ISOLATION',cancel_limits)
  def chooser_prompt():
   second=rpc(sock,'window.create',{'session':row['session']});children.append(second['pid'])
   t.send(b'\x01"0\r');eventually(lambda:rpc(sock,'session.list')[0]['active_window']==row['window'])
   before=output.read_bytes();t.send('\x01:rename Unicode ž ; $HOME\r'.encode());eventually(lambda:rpc(sock,'window.list',{'session':row['session']})[0]['name']=='Unicode ž ; $HOME')
   t.send(b'\x01?');eventually(lambda:b'HELP' in t.data);t.send(b'\x1b[6~\x1b[5~\r');time.sleep(.05)
   t.send(b'\x01:zoom\r');eventually(lambda:render()['zoom']is True);t.send(b'\x01z');eventually(lambda:render()['zoom']is False)
   assert output.read_bytes()==before
   t.send(b'\x01"\x1b');eventually(lambda:b'Window choice cancelled'in t.data)
   t.send(b'\x01:unknown\r');eventually(lambda:b'Unknown command'in t.data);t.send(b'\x1b');eventually(lambda:b'Command cancelled'in t.data)
   return {'typed_window_ids':True,'rename_exact_not_shell':True,'zoom_restore':True,'help_chooser_prompt_cancel':True}
  def render():
   with Client(sock)as c:c.call('session.attach',{'session':row['session'],'rows':24,'cols':80});return c.call('client.render')
  case('TUI-CHOOSER-PROMPT-ZOOM-HELP',chooser_prompt)
  t.finish();tuis.remove(t)
  def configured():
   custom,out=create(sock,'custom',directory);env={**os.environ,'RUWAC_SHORTCUTS':'{"prefix":"<Control>b"}','RUWAC_KEYMAP':'{"q":"d"}'}
   ui=Tui(binary,sock,custom['session'],directory/'custom.pty',env=env);tuis.append(ui);eventually(lambda:b'RUWAC' in ui.data)
   ui.send(b'\x01a\x02a');eventually(lambda:out.read_bytes()==b'\x01a\x02')
   ui.send(b'\x1b[200~\x02d\x1b[201~');eventually(lambda:out.read_bytes()==b'\x01a\x02\x02d');assert ui.p.poll()is None
   ui.send(b'\x02q');ui.p.wait(timeout=6);assert ui.finish()==0;tuis.remove(ui)
   invalid=Tui(binary,sock,custom['session'],directory/'invalid-config.pty',env={**env,'RUWAC_SHORTCUTS':'{"prefix":"<Alt>b"}'});tuis.append(invalid);invalid.p.wait(timeout=5)
   import termios
   assert termios.tcgetattr(invalid.slave)==invalid.old and b'\x1b[?1049h' not in invalid.data
   invalid.finish('kill');tuis.remove(invalid)
   return {'ControlB_prefix_and_remap':True,'literal_exact':True,'paste_is_literal':True,'invalid_configuration_before_raw_mode':True}
  case('TUI-PREFIX-CONFIGURATION',configured)

  def remote_history_colors():
   # An outer terminal hosts an attached RUWAC client, as a desktop
   # remote-agent tab does. Use an old row beyond the inner live screen.
   outer,_=server('style')
   fixture=directory/'styled-history.py'
   fixture.write_text(r"""import os, sys, tty
from pathlib import Path
tty.setraw(0)
Path(sys.argv[1]).touch(mode=0o600)
os.write(1, b'\x1b[38;2;23;145;201;48;5;17;1mOLD_HISTORY_COLOR\x1b[0m PLAIN_NEIGHBOR\r\n')
for i in range(36):
    os.write(1, ('output-%02d\r\n' % i).encode())
os.write(1, b'RUWAC_RECEIVER_READY\r\n')
while os.read(0, 4096):
    pass
""")
   inner_sock=sock
   if a.history_engine:
    inner_sock,_=server('old',binary_override=a.history_engine.resolve())
   inner,_=create(inner_sock,'styled-history',directory,fixture)
   tab=rpc(outer,'session.create',{'name':'remote-style-fixture','argv':[
    str(binary),'--socket',str(inner_sock),'attach','--session',inner['session']]})
   children.append(tab['pid'])
   with Client(outer) as reader:
    reader.call('session.attach',{'session':tab['session'],'rows':24,'cols':80})
    def grid():
     return reader.call('client.render')['panes'][0]['grid']
    def ready():
     g=grid()
     return g['mouse'] and any('RUWAC_RECEIVER_READY' in ''.join(c[0] for c in cells) for cells in g['cells'])
    eventually(ready,10)
    def displayed():
     for cells in grid()['cells']:
      if ''.join(cell[0] for cell in cells).startswith('OLD_HISTORY_COLOR PLAIN_NEIGHBOR'):
       return cells
    assert not displayed(), 'Fixture did not scroll the colored row offscreen'
    for _ in range(12):
     reader.call('client.input',{'pane':tab['pane'],'kind':'mouse','text':'',
      'mouse_event':{'button':64,'x':10,'y':10,'release':False}})
    cells=eventually(displayed,10)
   assert cells[0][2:5]==[[23,145,201],17,True], f'REMOTE_SCROLLBACK_COLOR_LOST: {cells[0][2:5]}'
   assert cells[18][2:5]==[256,257,False], f'REMOTE_SCROLLBACK_COLOR_BLEED: {cells[18][2:5]}'
   return {'nested_terminal':True,'historical_rgb_foreground':True,'indexed_background':True,'plain_neighbor_unchanged':True,
    'engine_sha256':hashlib.sha256((a.history_engine or binary).read_bytes()).hexdigest()}
  case('TUI-NESTED-WHEEL-STYLED-HISTORY',remote_history_colors)
 cleanup()
 for depth in range(2,6):
  def nested(depth=depth):
   nodes=[server(f'nested-{depth}-{i}')for i in range(depth)];sessions=[None]*depth
   sessions[-1],out=create(nodes[-1][0],'nested-receiver',nodes[-1][1])
   for i in range(depth-2,-1,-1):
    sessions[i]=rpc(nodes[i][0],'session.create',{'name':f'nested layer {i}','argv':[str(binary),'--socket',str(nodes[i+1][0]),'attach','--session',sessions[i+1]['session']]});children.append(sessions[i]['pid'])
   ui=Tui(binary,nodes[0][0],sessions[0]['session'],nodes[0][1]/'outer.pty');tuis.append(ui)
   eventually(lambda:'RUWAC_RECEIVER_READY'in rpc(nodes[0][0],'pane.capture',{'pane':sessions[0]['pane']})['text'],15)
   ui.send(b'\x01'+b'a'*depth);eventually(lambda:out.read_bytes()==b'\x01',10)
   ui.send(b'\x01'*(2**(depth-1))+b'c');eventually(lambda:len(rpc(nodes[-1][0],'window.list',{'session':sessions[-1]['session']}))==2,10)
   ui.send(b'\x01'*(2**(depth-1))+b'0');eventually(lambda:rpc(nodes[-1][0],'session.list')[0]['active_window']==sessions[-1]['window'],10)
   ui.send(b'/paste-on/');eventually(lambda:out.read_bytes()==b'\x01/paste-on/',10);time.sleep(.25)
   payload='nested Živjo 🧪 '.encode()+b'\x01d';ui.send(b'\x1b[200~'+payload+b'\x1b[201~')
   eventually(lambda:out.read_bytes()==b'\x01/paste-on/\x1b[200~'+payload+b'\x1b[201~',10)
   pid=sessions[-1]['pid'];ui.finish();tuis.remove(ui)
   assert next(p for p in rpc(nodes[-1][0],'pane.list',{'session':sessions[-1]['session']})if p['id']==sessions[-1]['pane'])['pid']==pid
   ui=Tui(binary,nodes[0][0],sessions[0]['session'],nodes[0][1]/'reattach.pty');tuis.append(ui);eventually(lambda:b'RUWAC'in ui.data)
   ui.send(b'REATTACH');eventually(lambda:out.read_bytes().endswith(b'REATTACH'),10);ui.finish();tuis.remove(ui)
   return {'real_RUWAC_layers':depth,'literal_meta_prefix':True,'double_prefix_deep_navigation':True,'deep_window_selection':True,'single_bracketed_paste_pair':True,'same_receiver_pid_after_detach_reattach':pid,'termios_restored':True}
  try:case(f'TUI-NESTED-{depth}',nested)
  finally:cleanup()
finally:
 cleanup()
 receipt={'results':results,'binary_sha256':hashlib.sha256(binary.read_bytes()).hexdigest(),'evidence':str(root)}
 (root/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps(receipt,indent=2))
assert len(results)==(4 if a.nested_only else 10)
