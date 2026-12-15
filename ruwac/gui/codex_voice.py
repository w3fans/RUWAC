"""Codex SSH audio adapter, compiled together with the desktop voice graph helper."""
import tempfile


def voice_endpoint():
    match = re.fullmatch(r'unix:(/tmp/ruwac-voice_[0-9a-f]{32})/pulse',
                         os.environ.get('PULSE_SERVER', ''))
    if not match:
        raise VoiceError('Open a separate RUWAC agent session with audio controls first.')
    endpoint = Path(match[1])
    if (not owned(endpoint, stat.S_ISDIR, private=True)
            or os.environ.get('PULSE_COOKIE') != str(endpoint / 'cookie')
            or os.environ.get('ALSA_CONFIG_PATH') != str(endpoint / 'alsa.conf')):
        raise VoiceError('Private RUWAC audio configuration unavailable.')
    return endpoint


def activation(endpoint):
    """Pin one activation socket. Never follow the alias across a new share."""
    try:
        if owned(endpoint, stat.S_ISDIR, private=True):
            name = os.readlink(endpoint / 'pulse')
            if re.fullmatch(r'pulse-audio_[0-9a-f]{32}', name):
                socket = endpoint / name
                if owned(socket, stat.S_ISSOCK):
                    return socket
    except OSError:
        pass
    return None


def relay(root, endpoint, socket, owner):
    def authorized():
        if select.select([owner], [], [], 0)[0] or activation(endpoint) != socket:
            raise VoiceCancelled

    authorized()
    root.mkdir(mode=0o700)
    with contextlib.ExitStack() as cleanup:
        cleanup.callback(shutil.rmtree, root, ignore_errors=True)
        modules = tunnels(socket, 'ruwac_voice_mic', 'ruwac_voice_speaker')
        env, children = start_graph(root, modules, '', cleanup, before_start=authorized)
        wait_for(lambda: has_devices(env, 'ruwac_voice_mic', 'ruwac_voice_speaker'),
                 children, before_check=authorized)
        # Keep the second tunnel current between turns, just like the desktop.
        authorized()
        children.append(start_process(
            ['pacat', '--record', '--raw', '--format=s16le', '--rate=48000', '--channels=2',
             '--latency-msec=50', '--process-time-msec=10', '--device=ruwac_voice_mic'],
            env, cleanup))
        while all(child.poll() is None for child in children):
            authorized()
            if select.select([owner], [], [], .08)[0]:
                return


def watch_codex(directory, endpoint, owner):
    attempted = None
    while not select.select([owner], [], [], .15)[0]:
        socket = activation(endpoint)
        if socket and socket != attempted:
            attempted = socket
            try:
                relay(directory / 'active', endpoint, socket, owner)
            except (OSError, VoiceCancelled, VoiceError, subprocess.SubprocessError):
                # A stopped share must never restart itself. The next explicit
                # Share action creates a new, independently verified socket.
                continue


def codex_voice():
    endpoint = voice_endpoint()
    if not (hasattr(os, 'pidfd_open') and Path('/etc/alsa/conf.d/50-pipewire.conf').is_file()
            and all(shutil.which(tool) for tool in ('pipewire', 'pipewire-pulse', 'wireplumber',
                                                     'dbus-run-session', 'pactl', 'pacat', 'codex'))):
        raise VoiceError('Codex voice requires PipeWire, pipewire-alsa and the desktop audio tools.')
    if sys.argv[1:] == ['--check']:
        return
    if sys.argv[1:]:
        raise VoiceError('Usage: ruwac codex-voice')

    # The PTY still belongs to Codex. Its process lifetime owns the relay.
    owner = os.pidfd_open(os.getpid())
    directory = Path(tempfile.mkdtemp(prefix='ruwac-codex-', dir='/tmp'))
    if os.fork() == 0:
        try:
            os.setsid()
            with open(os.devnull, 'r+b') as null:
                for fd in (0, 1, 2):
                    os.dup2(null.fileno(), fd)
            watch_codex(directory, endpoint, owner)
        finally:
            shutil.rmtree(directory, ignore_errors=True)
            os._exit(0)
    os.close(owner)
    # Codex passes PIPEWIRE_REMOTE on to its voice host. An absent socket
    # while sharing is off must not select the SSH host's physical devices.
    os.environ['PIPEWIRE_REMOTE'] = str(directory / 'active/run/ruwac-voice')
    os.execvp('codex', ['codex', '-c', 'audio.microphone="PipeWire Sound Server"',
                       '-c', 'audio.speaker="PipeWire Sound Server"', 'resume', '--all'])


try:
    codex_voice()
except VoiceError as error:
    print(str(error), file=sys.stderr)
    sys.exit(1)
except OSError:
    print('Could not launch the private Codex audio session.', file=sys.stderr)
    sys.exit(1)
