#!/usr/bin/env python3
"""Exercise the desktop voice helper between isolated graphs with generated sound.

For the compiled-desktop test, bind one fresh fixture directory at both
/run/user/UID and the account home in a private mount namespace. Create a
mode-0700 pulse directory inside it. Pass its path as --private-runtime and
the released or candidate binary as --desktop. The test only uses virtual
audio nodes and a generated loopback SSH peer.
"""
import argparse
import contextlib
import hashlib
import json
import math
import os
import pwd
from pathlib import Path
import runpy
import select
import shlex
import shutil
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import time
import uuid

from remote_audio_forward import open_fixture_master


def tone_amplitude(samples, frequency, sample_rate=48000):
    angles = [math.tau * frequency * index / sample_rate for index in range(len(samples))]
    return 2 * math.hypot(
        sum(sample * math.cos(angle) for sample, angle in zip(samples, angles)),
        sum(sample * math.sin(angle) for sample, angle in zip(samples, angles)),
    ) / len(samples)


def write_tone(path, frequencies, frames, before=b'', after=b''):
    tone = b''.join(struct.pack('<hh', *(round(11000 * math.sin(math.tau * rate * i / 48000))
                                        for rate in frequencies)) for i in range(frames))
    path.write_bytes(before + tone + after)


def measure(frames, frequencies, sample_rate=48000, sample_type='h'):
    frame = struct.Struct('<' + sample_type * len(frequencies))
    frames = frames[:len(frames) // frame.size * frame.size]
    result = []
    for channel, frequency in enumerate(frequencies):
        samples = [row[channel] for row in frame.iter_unpack(frames)]
        if sample_type == 'f':
            samples = [sample * 32768 for sample in samples]
        audible = [index for index, value in enumerate(samples) if abs(value) > 2000]
        assert audible, 'No generated tone arrived'
        span = audible[-1] - audible[0] + 1
        # The lowest fixture frequency produces crossings far more often than
        # every 5 ms. An internal gap can otherwise pass the duration check.
        max_gap = max((after - before for before, after in zip(audible, audible[1:])), default=0)
        assert max_gap <= sample_rate // 200, (frequency, 'tone interrupted', max_gap)
        offset = audible[0] + 500 * sample_rate // 48000
        length = 4000 * sample_rate // 48000
        window = samples[offset:offset + length]
        assert len(window) == length
        amplitude = tone_amplitude(window, frequency, sample_rate)
        # Separate PipeWire clocks can resample the signal. Check the full
        # tone duration and each channel within the same tolerance at any rate.
        assert 8000 * sample_rate <= span * 48000 <= 11000 * sample_rate and 8500 <= amplitude <= 13500, (
            frequency, span, amplitude
        )
        result.append({'frequency_hz': frequency, 'frames': span, 'amplitude': round(amplitude),
                       'largest_gap_frames': max_gap})
    return result


def sink_objects():
    return '\n'.join(f'''{{ factory = adapter args = {{
        factory.name = support.null-audio-sink
        node.name = {name}
        media.class = "Audio/Sink"
        audio.position = [ FL FR ]
        monitor.passthrough = true
        adapter.auto-port-config = {{ mode = dsp monitor = true position = preserve }}
    }} }}''' for name in ('fixture_mic', 'fixture_speaker'))


def set_default(bridge, env, kind, name):
    bridge['pactl'](env, f'set-default-{kind}', name)
    return bridge['pactl'](env, f'get-default-{kind}') == name


def start_fixture_desktop(bridge, runtime, cleanup, logs):
    desktop = runtime / 'desktop'
    desktop.mkdir(mode=0o700)
    env, children = bridge['start_graph'](desktop, '', sink_objects(), cleanup, logs)
    pactl, wait_for = bridge['pactl'], bridge['wait_for']
    wait_for(lambda: 'fixture_mic.monitor' in pactl(env, 'list', 'short', 'sources'), children)
    module = pactl(env, 'load-module', 'module-remap-source',
                   'master=fixture_mic.monitor', 'source_name=fixture_input')
    assert module.isdigit(), 'Could not create the generated capture device'
    wait_for(lambda: set_default(bridge, env, 'source', 'fixture_input'), children)
    wait_for(lambda: set_default(bridge, env, 'sink', 'fixture_speaker'), children)
    return env, children, module


RAW_STEREO = ['--raw', '--format=s16le', '--rate=48000', '--channels=2',
              '--latency-msec=50', '--process-time-msec=10']
ALSA_STEREO = ['-q', '-D', 'default', '-t', 'raw', '-f', 'S16_LE', '-r', '48000', '-c', '2']
DUPLEX_MARKER_HZ = 370


def marker_amplitudes(data, frequency):
    samples = [left for left, _ in struct.iter_unpack('<hh', data[:len(data) // 4 * 4])]
    return [tone_amplitude(samples[start:start + 960], frequency)
            for start in range(0, len(samples) - 959, 960)]


def start_recording(bridge, args, env, cleanup, logs, output=subprocess.DEVNULL):
    def clients():
        return {row.split()[0] for row in bridge['pactl'](env, 'list', 'short', 'source-outputs').splitlines()}

    existing = clients()
    child = bridge['start_process'](args, env, cleanup, output=output, diagnostics=logs)
    bridge['wait_for'](lambda: clients() - existing, [child])
    return child


def tone_test(bridge, runtime, cleanup, logs, name, emitter, recorder, output, input_, frequencies,
              alsa=None, previous_share_marker=None):
    capture_args = (['arecord', *ALSA_STEREO, '-'] if alsa == 'capture'
                    else ['pacat', '--record', *RAW_STEREO, '--device=' + input_])
    playback_args = (['aplay', *ALSA_STEREO] if alsa == 'playback'
                     else ['pacat', '--playback', *RAW_STEREO, '--device=' + output])
    with tempfile.TemporaryFile(dir=runtime) as captured:
        capture = start_recording(bridge, capture_args, recorder, cleanup, logs, captured)
        generated = runtime / f'{name}.raw'
        write_tone(generated, frequencies, 9600, before=bytes(192000), after=bytes(96000))
        subprocess.run([*playback_args, generated],
                       env=emitter, stdout=logs, stderr=logs, timeout=8, check=True)
        time.sleep(0.35)
        bridge['stop_process'](capture)
        captured.seek(0)
        data = captured.read(2 * 1024 * 1024)
    if previous_share_marker is not None:
        previous_peak = max(marker_amplitudes(data, previous_share_marker), default=0)
        assert previous_peak <= 2500, f'New share replayed the previous share ({round(previous_peak)})'
    result = measure(data[:len(data) // 4 * 4], frequencies)
    if previous_share_marker is not None:
        result[0]['previous_share_peak'] = round(previous_peak)
    return result


def play_capture_marker(marker, emitter, logs):
    subprocess.run(['pacat', '--playback', *RAW_STEREO, '--device=fixture_mic', marker],
                   env=emitter, stdout=logs, stderr=logs, timeout=8, check=True)


def record_marker(bridge, runtime, logs, emitter, recorder, marker, tail, capture_args=None):
    if capture_args is None:
        capture_args = ['pacat', '--record', *RAW_STEREO, '--device=ruwac_voice_mic']
    with contextlib.ExitStack() as cleanup:
        captured = cleanup.enter_context(tempfile.TemporaryFile(dir=runtime))
        capture = start_recording(bridge, capture_args, recorder, cleanup, logs, captured)
        time.sleep(.25)
        play_capture_marker(marker, emitter, logs)
        time.sleep(tail)
        bridge['stop_process'](capture)
        captured.seek(0)
        return captured.read(2 * 1024 * 1024)


def freshness_peaks(data, prior_frequency, current_frequency):
    prior_peak = max(marker_amplitudes(data, prior_frequency), default=0)
    fresh_peaks = marker_amplitudes(data, current_frequency)
    assert sum(peak > 2500 for peak in fresh_peaks) >= 20 and max(fresh_peaks) > 8500, 'Fresh input was missing'
    return {'peak_prior_amplitude': round(prior_peak), 'peak_fresh_amplitude': round(max(fresh_peaks))}


def capture_freshness(bridge, runtime, logs, emitter, recorder):
    # Play a distinct marker while the agent has no open recording stream.
    prior_frequency, current_frequency = 470, 1090
    prior, current = runtime / 'prior.raw', runtime / 'current.raw'
    write_tone(prior, (prior_frequency, prior_frequency), 48000)
    write_tone(current, (current_frequency, current_frequency), 33600)
    play_capture_marker(prior, emitter, logs)
    time.sleep(.33)
    data = record_marker(bridge, runtime, logs, emitter, recorder, current, tail=.55)
    result = freshness_peaks(data, prior_frequency, current_frequency)
    assert result['peak_prior_amplitude'] <= 2500, f'Capture replayed audio from before recording: {result}'
    return result


def recording_reopen(bridge, runtime, logs, emitter, recorder, evidence):
    # A share can outlive an individual voice turn. The next recording
    # must not hear the old turn even if the SSH route is still open.
    prior_frequency, current_frequency = 510, 1310
    prior, current = runtime / 'previous-turn.raw', runtime / 'next-turn.raw'
    write_tone(prior, (prior_frequency, prior_frequency), 48000)
    write_tone(current, (current_frequency, current_frequency), 33600)
    results = []
    idle_clients = bridge['pactl'](recorder, 'list', 'short', 'source-outputs')
    for gap in (.06, .33):
        previous = record_marker(bridge, runtime, logs, emitter, recorder, prior, tail=0)
        previous_peak = max(marker_amplitudes(previous, prior_frequency), default=0)
        assert previous_peak > 8500, 'The previous turn did not record its marker'
        assert bridge['pactl'](recorder, 'list', 'short', 'source-outputs') == idle_clients
        time.sleep(gap)
        data = record_marker(bridge, runtime, logs, emitter, recorder, current, tail=.6)
        results.append({'idle_seconds': gap, **freshness_peaks(data, prior_frequency, current_frequency)})
    (evidence / 'recording-reopen.json').write_text(json.dumps(results, indent=2) + '\n')
    assert all(result['peak_prior_amplitude'] <= 2500 for result in results), (
        f'Reopening the recording replayed the previous turn: {results}'
    )
    return results


def alsa_speech_formats(bridge, runtime, logs, emitter, recorder):
    results = {}
    for rate, pcm, sample_type, frequencies in (
        (16000, 'S16_LE', 'h', (797,)),
        (48000, 'FLOAT_LE', 'f', (829, 1061)),
    ):
        channels = len(frequencies)
        marker = runtime / f'alsa-{rate}-{channels}.raw'
        write_tone(marker, frequencies if channels == 2 else frequencies * 2,
                   9600, before=bytes(192000), after=bytes(96000))
        args = ['arecord', '-q', '-D', 'default', '-t', 'raw', '-f', pcm, '-r', str(rate), '-c', str(channels), '-']
        samples = record_marker(bridge, runtime, logs, emitter, recorder, marker, tail=.35, capture_args=args)
        results[f'{rate}-{channels}-{pcm}'] = measure(samples, frequencies, rate, sample_type)
    return results


def ssh_round_trip_ms(peer):
    samples = []
    for index in range(65):
        payload = bytes((0x21 + index,))
        start = time.monotonic_ns()
        peer.stdin.write(payload)
        peer.stdin.flush()
        assert select.select([peer.stdout], [], [], 5)[0], 'SSH never returned the input byte'
        assert os.read(peer.stdout.fileno(), 1) == payload, 'SSH returned different input'
        samples.append((time.monotonic_ns() - start) / 1_000_000)
        time.sleep(.015)
    return samples[1:]


def measure_ssh_with_audio(bridge, runtime, logs, emitter, recorder, peer):
    generated = runtime / 'duplex-traffic.raw'
    write_tone(generated, (DUPLEX_MARKER_HZ, 891), 48000 * 3)
    with contextlib.ExitStack() as cleanup:
        captured = cleanup.enter_context(tempfile.TemporaryFile(dir=runtime))
        capture = bridge['start_process'](['pacat', '--record', *RAW_STEREO,
                                           '--device=ruwac_voice_mic'],
                                          recorder, cleanup, output=captured, diagnostics=logs)
        playback = bridge['start_process'](['pacat', '--playback', *RAW_STEREO,
                                            '--device=ruwac_voice_speaker', generated],
                                           recorder, cleanup, diagnostics=logs)
        source = bridge['start_process'](['pacat', '--playback', *RAW_STEREO, '--device=fixture_mic',
                                          generated], emitter, cleanup, diagnostics=logs)
        bridge['wait_for'](lambda: os.fstat(captured.fileno()).st_size,
                           [capture, playback, source])
        offset = os.fstat(captured.fileno()).st_size
        samples = ssh_round_trip_ms(peer)
        assert capture.poll() is None and playback.poll() is None and source.poll() is None
        data = os.pread(captured.fileno(), 48000 * 4, offset)
        assert max(marker_amplitudes(data, DUPLEX_MARKER_HZ), default=0) > 8500, (
            'No microphone marker was received during the input probe'
        )
        return samples


def drain_sample(process):
    fields = (process / 'stat').read_text().rsplit(') ', 1)[1].split()
    return (time.monotonic_ns(), int(fields[11]) + int(fields[12]),
            int(fields[21]) * os.sysconf('SC_PAGE_SIZE'))


def run(evidence, driver, compiled_desktop=None, private_runtime=None, alsa=False):
    source = Path(__file__).resolve().parents[3]
    assert evidence != source and source not in evidence.parents
    script = source / 'scripts/voice-audio.py'
    audio_runtime = Path(f'/run/user/{os.getuid()}')
    auth_root = None
    forwarding = compiled_desktop is not None or driver is not None
    if compiled_desktop is not None:
        assert private_runtime != audio_runtime and evidence in private_runtime.parents
        assert audio_runtime.samefile(private_runtime), 'An isolated user runtime mount is required'
        # The unprivileged namespace cannot map parent paths owned by root.
        # sshd StrictModes can still verify the key beneath the fixture home.
        auth_root = Path(pwd.getpwuid(os.getuid()).pw_dir)
        assert auth_root.samefile(private_runtime), 'An isolated user home mount is required'
        assert stat.S_IMODE(auth_root.stat().st_mode) == 0o700, 'The fixture home must have mode 0700'
        assert (audio_runtime / 'pulse').is_dir() and not (audio_runtime / 'pulse/native').exists()
        binary = compiled_desktop.read_bytes()
        assert script.read_bytes() in binary, 'Desktop was compiled with a different audio helper'
        desktop_sha256 = hashlib.sha256(binary).hexdigest()
        del binary
    bridge = runpy.run_path(str(script))
    pactl, wait_for = bridge['pactl'], bridge['wait_for']
    evidence.mkdir(mode=0o700, parents=True, exist_ok=True)
    evidence = Path(tempfile.mkdtemp(prefix='local-voice-', dir=evidence))
    with contextlib.ExitStack() as cleanup:
        runtime = Path(cleanup.enter_context(tempfile.TemporaryDirectory(
            prefix='rva-', dir=f'/run/user/{os.getuid()}')))
        logs = cleanup.enter_context((evidence / 'audio.log').open('wb'))
        env, desktop_children, module = start_fixture_desktop(bridge, runtime, cleanup, logs)
        desktop = runtime / 'desktop'

        def select_default(kind, name):
            return set_default(bridge, env, kind, name)

        voice_id = 'voice_' + uuid.uuid4().hex
        endpoint_runtime = audio_runtime if forwarding else runtime
        if compiled_desktop is not None:
            # Give the production helper its normal socket name in the isolated
            # mount. A hard link retains the socket inode and avoids symlinks.
            socket_alias = audio_runtime / 'pulse/native'
            os.link(desktop / 'pulse', socket_alias)
            cleanup.callback(socket_alias.unlink)
        endpoint = endpoint_runtime / 'ruwac-voice' / voice_id
        if forwarding:
            target = Path('/tmp') / f'ruwac-{voice_id}'
            agent = runpy.run_path(str(source / 'scripts/remote-agent.py'))
            agent['prepare_voice_settings'](target)
            cleanup.callback(shutil.rmtree, target)
            force_command = None
            if compiled_desktop is not None:
                pause = evidence / 'hold-remote-ready'
                waiting = evidence / 'remote-ready-waiting'
                remote = evidence / 'remote-launch.py'
                remote.write_text("""
import os, select, shlex, sys
from pathlib import Path

command = os.environ['SSH_ORIGINAL_COMMAND']
if Path(sys.argv[1]).exists() and shlex.split(command)[-3:-2] == ['--hold-voice']:
    Path(sys.argv[2]).touch()
    select.select([sys.stdin.buffer], [], [], 12)
    raise SystemExit(0)
os.execv('/bin/bash', ['/bin/bash', '-c', command])
""")
                force_command = shlex.join([sys.executable, str(remote), str(pause), str(waiting)])
            token, master, bound_ssh, _ = open_fixture_master(
                driver, env, evidence, cleanup, auth_root=auth_root, force_command=force_command,
            )
        else:
            target = endpoint
        voice = dict(env, PULSE_SERVER=f'unix:{target}/pulse')
        assert not endpoint.exists()
        code = """
import json, runpy, sys
from pathlib import Path
script, runtime, voice, pulse, *forward = sys.argv[1:]
request = (forward[0], json.loads(forward[1])) if forward else None
runpy.run_path(script)['serve'](Path(runtime), voice, Path(pulse), request)
"""
        def helper(executable=None, pid=None):
            if compiled_desktop is not None:
                return [sys.executable, '-I', '-c', script.read_text(),
                        voice_id, executable, token, str(pid)]
            argv = [sys.executable, '-I', '-c', code, script,
                    endpoint_runtime, voice_id, desktop / 'pulse']
            if forwarding:
                argv.extend([executable, json.dumps({'token': token, 'pid': pid, 'voice_id': voice_id})])
            return argv

        candidate_worker = compiled_desktop or driver
        master_pid = master.pid if forwarding else None
        command = helper(candidate_worker, master_pid)
        if forwarding:
            stalled_driver = evidence / 'stalled-forward'
            requested = evidence / 'forward-started'
            stalled_driver.write_text(
                f'#!{sys.executable}\n'
                'import sys\n'
                'from pathlib import Path\n'
                'sys.stdin.buffer.readline()\n'
                f'Path({str(requested)!r}).touch()\n'
                'sys.stdin.buffer.read()\n'
            )
            stalled_driver.chmod(0o700)
        cancelled = subprocess.run(command, env=env, stdin=subprocess.DEVNULL,
                                   capture_output=True, timeout=4)
        assert cancelled.returncode == 0 and not cancelled.stdout and not endpoint.exists()

        # Exercise a server selecting a real monitor node as the default.
        # This WirePlumber fixture does not itself pick monitors as defaults.
        commands = runtime / 'commands'
        commands.mkdir()
        pactl_wrapper = commands / 'pactl'
        real_pactl = shutil.which('pactl', path=env['PATH'])
        assert real_pactl
        pactl_wrapper.write_text(
            '#!/bin/sh\n'
            'if [ "$1" = get-default-source ]; then echo fixture_speaker.monitor; exit 0; fi\n'
            f'exec {shlex.quote(real_pactl)} "$@"\n'
        )
        pactl_wrapper.chmod(0o700)
        monitor_env = dict(env, PATH=os.pathsep.join([str(commands), env['PATH']]))
        with subprocess.Popen(command, env=monitor_env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, start_new_session=True) as monitor:
            assert select.select([monitor.stdout], [], [], 6)[0], 'No monitor-source decision'
            reply = monitor.stdout.readline()
            monitor.stdin.close()
            assert monitor.wait(timeout=20) == (3 if compiled_desktop else 1) and not reply, reply
            assert b'speaker monitor' in monitor.stderr.read()
        assert not endpoint.exists()
        if forwarding:
            assert not (target / 'pulse').is_symlink()

        if forwarding:
            refused = subprocess.Popen(helper(candidate_worker, master.pid + 1), env=env, stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=logs, start_new_session=True)
            cleanup.callback(bridge['stop_process'], refused)
            assert refused.wait(timeout=23) == (5 if compiled_desktop else 1)
            assert not refused.stdout.read() and not endpoint.exists()
            assert not (target / 'pulse').is_symlink() and master.poll() is None

            stalled = subprocess.Popen(helper(stalled_driver, master_pid), env=env,
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=logs, start_new_session=True)
            cleanup.callback(bridge['stop_process'], stalled)
            wait_for(requested.exists, [stalled])
            assert not select.select([stalled.stdout], [], [], 0)[0]
            stalled.stdin.close()
            assert stalled.wait(timeout=5) == 0
            assert not stalled.stdout.read() and not endpoint.exists()

        if compiled_desktop is not None:
            # Exercise the compiled worker over a real SSH control channel
            # that has withheld readiness until consent is revoked.
            pause.touch()
            endpoint.mkdir(mode=0o700)
            with contextlib.ExitStack() as pending:
                pending.callback(shutil.rmtree, endpoint)
                listener = pending.enter_context(socket.socket(socket.AF_UNIX))
                listener.bind(str(endpoint / 'pulse'))
                worker_env = dict(env, RUWAC_WEB_FORWARD_WORKER='1')
                held = subprocess.Popen([compiled_desktop], env=worker_env, stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=logs, start_new_session=True)
                pending.callback(bridge['stop_process'], held)
                request = {'token': token, 'pid': master.pid, 'voice_id': voice_id}
                held.stdin.write((json.dumps(request) + '\n').encode())
                held.stdin.flush()
                wait_for(waiting.exists, [held])
                held.stdin.close()
                assert held.wait(timeout=3) == 1, 'SSH worker ignored revoked consent'
                assert not held.stdout.read()
                assert not (target / 'pulse').is_symlink() and master.poll() is None
            pause.unlink()

        closed_drains = 0
        active_drain = None

        def activate():
            nonlocal active_drain
            worker = subprocess.Popen(command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=logs, start_new_session=True)
            cleanup.callback(bridge['stop_process'], worker)
            assert select.select([worker.stdout], [], [], 24)[0], 'Desktop audio helper did not answer'
            assert worker.stdout.readline() == b'READY\n', 'Desktop audio helper refused activation'
            if forwarding:
                assert (target / 'pulse').is_symlink()
            streams = json.loads(pactl(voice, '-f', 'json', 'list', 'source-outputs'))
            drain, = streams
            pid = int(drain['properties']['application.process.id'])
            process = Path('/proc') / str(pid)
            assert (process / 'exe').resolve().name == 'pacat'
            assert (process / 'fd/1').readlink() == Path('/dev/null')
            handle = os.pidfd_open(pid)
            cleanup.callback(os.close, handle)
            active_drain = (process, handle, drain_sample(process))
            return worker

        drain_activity = None

        def sample_drain_activity():
            process, _, started = active_drain
            elapsed, ticks, rss = drain_sample(process)
            seconds = (elapsed - started[0]) / 1e9
            cpu_seconds = (ticks - started[1]) / os.sysconf('SC_CLK_TCK')
            return {'seconds': round(seconds, 3), 'cpu_seconds': round(cpu_seconds, 3),
                    'rss_bytes_at_start': started[2], 'rss_bytes_at_end': rss}

        def assert_drain_stopped():
            nonlocal active_drain, closed_drains
            _, handle, _ = active_drain
            assert select.select([handle], [], [], 0)[0], 'The microphone drain survived share closure'
            closed_drains += 1
            active_drain = None

        def assert_stopped():
            assert_drain_stopped()
            assert not endpoint.exists()
            if forwarding:
                assert not (target / 'pulse').is_symlink()
                assert master.poll() is None

        ssh_interaction = None
        if forwarding:
            with contextlib.ExitStack() as connection:
                peer = subprocess.Popen([*bound_ssh, 'cat'], env=env, stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=logs, start_new_session=True)
                connection.callback(bridge['stop_process'], peer)
                idle_samples = ssh_round_trip_ms(peer)
                worker = activate()
                # Assess a first attachment before the latency workload can
                # start a recording and drain buffered input.
                freshness = capture_freshness(bridge, runtime, logs, env, voice)
                reopen = recording_reopen(bridge, runtime, logs, env, voice, evidence)
                duplex_samples = measure_ssh_with_audio(bridge, runtime, logs, env, voice, peer)
                drain_activity = sample_drain_activity()
                worker.stdin.close()
                assert worker.wait(timeout=22) == 0
                assert_stopped()
                peer.stdin.close()
                assert peer.wait(timeout=5) == 0
            ssh_interaction = {'fixture': '64 input/echo bytes per state on one OpenSSH channel',
                               'idle_ms': idle_samples, 'duplex_audio_ms': duplex_samples}
            (evidence / 'ssh-interaction.json').write_text(json.dumps(ssh_interaction, indent=2) + '\n')
            # The duplex workload can leave samples in the graph even after
            # its clients exit. Run signal-integrity checks on a fresh share.
            worker = activate()
        else:
            worker = activate()
            freshness = capture_freshness(bridge, runtime, logs, env, voice)
            reopen = recording_reopen(bridge, runtime, logs, env, voice, evidence)
        microphone = tone_test(
            bridge, runtime, cleanup, logs, 'microphone', env, voice, 'fixture_mic',
            'ruwac_voice_mic', (719, 883), previous_share_marker=DUPLEX_MARKER_HZ if forwarding else None,
        )
        if forwarding:
            (evidence / 'share-restart.json').write_text(json.dumps(microphone, indent=2) + '\n')
        speaker = tone_test(bridge, runtime, cleanup, logs, 'speaker', voice, env, 'ruwac_voice_speaker', 'fixture_speaker.monitor', (997, 1117))
        alsa_result = None
        if alsa:
            # Exercise the actual production default PCM. Only the test
            # process sees these settings and the optional plugin directory.
            alsa_env = dict(
                voice, ALSA_CONFIG_PATH=str(target / 'alsa.conf'),
                PULSE_CLIENTCONFIG=str(target / 'client.conf'),
                PULSE_COOKIE=str(target / 'cookie'),
            )
            if plugin_dir := os.environ.get('ALSA_PLUGIN_DIR'):
                alsa_env['ALSA_PLUGIN_DIR'] = plugin_dir
            alsa_result = {
                'capture': tone_test(bridge, runtime, cleanup, logs, 'alsa-mic', env, alsa_env,
                                     'fixture_mic', 'ruwac_voice_mic', (673, 907), alsa='capture'),
                'playback': tone_test(bridge, runtime, cleanup, logs, 'alsa-speaker', alsa_env, env,
                                      'ruwac_voice_speaker', 'fixture_speaker.monitor', (991, 1087),
                                      alsa='playback'),
                'speech_capture': alsa_speech_formats(bridge, runtime, logs, env, alsa_env),
            }
        active_capture = start_recording(
            bridge, ['pacat', '--record', *RAW_STEREO, '--device=ruwac_voice_mic'],
            voice, cleanup, logs,
        )
        if drain_activity is None:
            drain_activity = sample_drain_activity()
        worker.stdin.close()
        assert worker.wait(timeout=22) == 0
        assert active_capture.wait(timeout=6) != 0
        assert_stopped()
        assert all(child.poll() is None for child in desktop_children)
        assert pactl(env, 'get-default-sink') == 'fixture_speaker'

        worker = activate()
        pactl(env, 'unload-module', module)
        assert worker.wait(timeout=22) == (4 if compiled_desktop else 1)
        assert_stopped()
        assert all(child.poll() is None for child in desktop_children)

        if forwarding:
            module = pactl(env, 'load-module', 'module-remap-source',
                           'master=fixture_mic.monitor', 'source_name=fixture_input')
            assert module.isdigit()
            wait_for(lambda: select_default('source', 'fixture_input'), desktop_children)
            worker = activate()
            master.terminate()
            master.wait(timeout=5)
            assert worker.wait(timeout=12) == (5 if compiled_desktop else 1)
            assert_drain_stopped()
            assert not endpoint.exists() and not (target / 'pulse').is_symlink()

    result = {
        'PASS': True, 'helper_sha256': hashlib.sha256(script.read_bytes()).hexdigest(),
        'microphone': microphone, 'speaker': speaker, 'active_capture_disconnected': True,
        'freshness': freshness,
        'recording_reopen': reopen,
        'microphone_drain': {**drain_activity, 'shares_closed': closed_drains, 'output': '/dev/null'},
        'ssh_interaction': ssh_interaction,
        'selected_device_loss_cleaned_up': True, 'desktop_graph_preserved': True,
        'cancelled_before_start': True, 'speaker_monitor_refused': True, 'authenticated_ssh_forward': forwarding,
        'wrong_ssh_process_refused': forwarding,
        'cancelled_while_forward_starts': forwarding,
        'ssh_disconnect_cleaned_up': forwarding,
        'scope': 'Generated stereo signals between real isolated PipeWire and PulseAudio graphs',
    }
    if compiled_desktop is not None:
        result.update(compiled_desktop_sha256=desktop_sha256, production_helper_entrypoint=True,
                      cancelled_while_remote_channel_waits=True)
    if alsa_result is not None:
        result['alsa_default_pcm'] = alsa_result
    (evidence / 'acceptance.json').write_text(json.dumps(result, indent=2) + '\n')
    print(evidence)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', required=True, type=Path)
    parser.add_argument('--driver', type=Path, help='Also exercise the actual SSH audio forwarding worker')
    parser.add_argument('--desktop', type=Path, help='Use this compiled desktop as the SSH audio worker')
    parser.add_argument('--private-runtime', type=Path,
                        help='Fixture directory mounted at /run/user/UID and the account home')
    parser.add_argument('--alsa', action='store_true',
                        help='Also verify default ALSA capture and playback with the PulseAudio plugin')
    options = parser.parse_args()
    if options.alsa and not options.desktop:
        parser.error('--alsa needs the compiled-desktop fixture')
    if options.desktop and not options.private_runtime:
        parser.error('--desktop needs an isolated --private-runtime')
    run(options.evidence.resolve(), options.driver.resolve() if options.driver else None,
        options.desktop.resolve() if options.desktop else None,
        options.private_runtime.resolve() if options.private_runtime else None, options.alsa)
