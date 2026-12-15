"""One desktop dictation request. stdin EOF revokes consent at any stage."""
import contextlib
from enum import IntEnum
import io
import json
import os
from pathlib import Path
import select
import shutil
import signal
import stat
import subprocess
import sys
import time
import wave


class Failure(IntEnum):
    HELPER = 1
    DEPENDENCIES = 2
    DESKTOP_AUDIO = 3
    DEVICE_LOST = 4
    MODEL = 6
    SILENT = 7
    DECODER = 8
    FILE = 9


class VoiceError(Exception):
    def __init__(self, message, failure=Failure.HELPER):
        super().__init__(message)
        self.failure = failure


class VoiceCancelled(Exception):
    pass


def owned(path, kind, private=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return (kind(info.st_mode) and info.st_uid == os.geteuid()
            and (not private or stat.S_IMODE(info.st_mode) == 0o700))


def stop_process(child):
    if child.poll() is None:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(child.pid, signal.SIGTERM)
        try:
            child.wait(timeout=1)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGKILL)
            child.wait(timeout=1)


def start_process(args, env, cleanup, output=subprocess.DEVNULL, diagnostics=subprocess.DEVNULL):
    child = subprocess.Popen(args, env=env, start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=output, stderr=diagnostics)
    cleanup.callback(stop_process, child)
    return child


def pactl(env, *args):
    result = subprocess.run(['pactl', *args], env=env, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=1)
    return result.stdout.strip() if result.returncode == 0 else ''


def desktop_microphone(env):
    name = pactl(env, 'get-default-source')
    try:
        sources = json.loads(pactl(env, '-f', 'json', 'list', 'sources'))
        source = next(item for item in sources if item['name'] == name)
        monitor = source['monitor_source']
    except (ValueError, StopIteration, KeyError, TypeError) as error:
        raise VoiceError('The default microphone could not be verified', Failure.DESKTOP_AUDIO) from error
    if monitor not in ('', None):
        raise VoiceError('The default source is a speaker monitor', Failure.DESKTOP_AUDIO)
    return name


def check_parent():
    if select.select([sys.stdin.buffer], [], [], 0)[0]:
        raise VoiceCancelled


SECONDS = 60
RATE = 16000


def recording(runtime):
    socket_path = runtime / 'pulse' / 'native'
    if not owned(runtime, stat.S_ISDIR, private=True) or not owned(socket_path, stat.S_ISSOCK):
        raise VoiceError('Desktop audio unavailable', Failure.DESKTOP_AUDIO)
    if not all(shutil.which(command) for command in ('pactl', 'parec')):
        raise VoiceError('Desktop audio helpers unavailable', Failure.DEPENDENCIES)
    env = dict(os.environ, PULSE_SERVER=f'unix:{socket_path}', LC_ALL='C')
    source = desktop_microphone(env)
    check_parent()
    audio = bytearray()
    with contextlib.ExitStack() as cleanup:
        child = start_process(['parec', '--raw', '--format=s16le', '--channels=1',
                               f'--rate={RATE}', '--latency-msec=50', '--stream-name=RUWAC Dictation',
                               '--device=' + source],
                              env, cleanup, output=subprocess.PIPE)
        deadline = time.monotonic() + SECONDS
        while len(audio) < RATE * 2 * SECONDS and time.monotonic() < deadline:
            ready = select.select([0, child.stdout], [], [], 2)[0]
            if 0 in ready:
                if os.read(0, 1) != b's':
                    raise VoiceCancelled
                break
            block = os.read(child.stdout.fileno(), 8192) if ready else b''
            if not block:
                raise VoiceError('Microphone disconnected', Failure.DEVICE_LOST)
            if not audio:
                print('RECORDING', flush=True)
            audio.extend(block)
    return audio[:RATE * 2 * SECONDS], RATE, 1


def selected_wav():
    # The file chooser supplies a local path privately over the control pipe.
    raw = sys.stdin.buffer.readline(4097)
    if not raw.endswith(b'\n') or not raw.startswith(b'/') or b'\0' in raw:
        raise VoiceError('Invalid WAV path', Failure.FILE)
    try:
        fd = os.open(raw[:-1], os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > 12_000_000:
                raise ValueError
            with wave.open(stream, 'rb') as wav:
                rate, channels, frames = wav.getframerate(), wav.getnchannels(), wav.getnframes()
                if (wav.getsampwidth() != 2 or channels not in (1, 2)
                        or not 8000 <= rate <= 48000 or frames > SECONDS * rate):
                    raise ValueError
                data = wav.readframes(frames)
                if len(data) != frames * channels * 2:
                    raise ValueError
                return data, rate, channels
    except (OSError, EOFError, ValueError, wave.Error) as error:
        raise VoiceError('Invalid WAV file', Failure.FILE) from error


def recognize(cli, model, audio, rate, channels):
    if (len(audio) < rate * channels or len(audio) % 2
            or max(map(abs, memoryview(audio).cast('h'))) < 128):
        raise VoiceError('No speech detected', Failure.SILENT)
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as wav:
        wav.setparams((channels, 2, rate, 0, 'NONE', ''))
        wav.writeframes(audio)
    check_parent()
    print('TRANSCRIBING', flush=True)
    # Use pipes for both audio and the draft. Do not retain either on disk.
    args = [cli, '-m', model, '-t', '2', '-ng', '-nt', '-np', '-otxt', '-l', 'auto', '-f', '-']
    with contextlib.ExitStack() as cleanup:
        child = subprocess.Popen(args, start_new_session=True, stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        cleanup.callback(stop_process, child)
        data = buffer.getvalue()
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            check_parent()
            try:
                result, _ = child.communicate(data, timeout=0.15)
                break
            except subprocess.TimeoutExpired:
                data = None
        else:
            raise VoiceError('Transcription timed out', Failure.DECODER)
        if child.returncode or len(result) > 16384:
            raise VoiceError('Transcription failed', Failure.DECODER)
    text = ' '.join(result.decode('utf-8', 'replace').split())
    if len(text) > 4096 or not text.isprintable():
        raise VoiceError('Invalid speech transcript', Failure.DECODER)
    if not text or text.lower() in ('[blank_audio]', '[silence]', '(silence)'):
        raise VoiceError('No speech detected', Failure.SILENT)
    check_parent()
    print(text, flush=True)


def dictate(use_file):
    directory = Path.home() / '.local/share/RUWAC/dictation'
    model = directory / 'ggml-base.bin'
    cli = directory / 'whisper-cli'
    if not cli.is_file() or not os.access(cli, os.X_OK):
        cli = shutil.which('whisper-cli')
    if not cli or not model.is_file():
        raise VoiceError('Install whisper-cli and ggml-base.bin', Failure.MODEL)
    if use_file:
        clip = selected_wav()
    else:
        check_parent()
        clip = recording(Path(os.environ.get('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')))
    recognize(cli, model, *clip)


def cancel(_signal, _frame):
    raise VoiceCancelled


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, cancel)
    signal.signal(signal.SIGHUP, cancel)
    try:
        if sys.argv[1:] not in (['--dictate'], ['--dictate-wav']):
            sys.exit(Failure.HELPER)
        dictate(sys.argv[1] == '--dictate-wav')
    except VoiceCancelled:
        pass
    except VoiceError as error:
        sys.exit(error.failure)
    except (OSError, subprocess.SubprocessError):
        sys.exit(Failure.HELPER)
