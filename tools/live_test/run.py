"""Pre-release test run: unit tests, release-package boot, and in-game scenarios on a real dedicated server.

Usage:  python tools/live_test/run.py [--skip-unit] [--keep-server]

Needs Docker with the volume `pz-server-files` (dedicated server installed by steamcmd, see README.md),
the Project Zomboid client of the same version, and the profiles in .pztest/server and .pztest/client
(the server profile's world must already contain the `admin` character). While it runs, the script
clicks the game window to pass "Click to start", so leave the mouse alone.

Writes .pztest/live-report.json and exits non-zero on any failure.
"""
import argparse, ctypes, json, os, re, shutil, socket, struct, subprocess, sys, time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RT = ROOT / '.pztest'
SERVER_PROFILE, CLIENT_PROFILE = RT / 'server', RT / 'client'
PACKAGE = RT / 'package' / 'SlidingGates'
HARNESS = ROOT / 'tools' / 'live_test' / 'SGLiveTest'
GAME = Path(r'E:\SteamLibrary\steamapps\common\ProjectZomboid')
CONTAINER, IMAGE, VOLUME = 'sg-livetest', 'steamcmd/steamcmd:ubuntu-24', 'pz-server-files'
RCON_PORT, RCON_PASSWORD = 27025, 'sglt'
SERVER_NAME, ADMIN_PASSWORD = 'sgintegration', 'sgintegration'

report = {'started': datetime.now().isoformat(), 'steps': [], 'failures': []}


def note(step, ok, detail=''):
    report['steps'].append({'step': step, 'ok': ok, 'detail': detail})
    if not ok:
        report['failures'].append(f'{step}: {detail}')
    print(f"[{'PASS' if ok else 'FAIL'}] {step}{' - ' + detail if detail else ''}", flush=True)


def sh(*args, check=True, **kw):
    return subprocess.run(args, check=check, capture_output=True, text=True, encoding='utf-8', errors='replace', **kw)


# ---------------------------------------------------------------- unit tests

def unit_tests():
    results = []
    for test in sorted((ROOT / 'tests').glob('test_*.py')):
        r = subprocess.run([sys.executable, str(test)], cwd=ROOT, capture_output=True, text=True, errors='replace')
        results.append((test.name, r.returncode == 0, r.stdout[-300:] + r.stderr[-600:]))
    failed = [(n, out) for n, ok, out in results if not ok]
    note('unit tests', not failed, f'{len(results) - len(failed)}/{len(results)} scripts passed'
         + ''.join(f'\n  {n}: {out.strip().splitlines()[-1] if out.strip() else ""}' for n, out in failed))


# ---------------------------------------------------------------- package and profiles

def link(target, source):
    """Directory junction target -> source (replaces an existing link or junction)."""
    if os.path.lexists(target):
        if not (os.path.islink(target) or os.path.isjunction(target)):
            raise SystemExit(f'{target} is a real directory, refusing to replace it')
        try:
            os.unlink(target)
        except OSError:
            os.rmdir(target)
    sh('cmd', '/c', 'mklink', '/J', str(target), str(source))


def set_keys(path, keys):
    text = path.read_text(encoding='utf-8') if path.exists() else ''
    for k, v in keys.items():
        if re.search(rf'(?m)^{k}=', text):
            text = re.sub(rf'(?m)^{k}=.*$', f'{k}={v}', text)
        else:
            text += f'\n{k}={v}'
    path.write_text(text.strip() + '\n', encoding='utf-8')


def prepare():
    # Release copy: exactly what is copied into Zomboid/Workshop/SlidingGates/Contents/mods.
    if PACKAGE.exists():
        shutil.rmtree(PACKAGE)
    shutil.copytree(ROOT / 'mod' / 'SlidingGates', PACKAGE)
    set_keys(SERVER_PROFILE / 'Server' / f'{SERVER_NAME}.ini', {
        'Mods': 'SlidingGates;SGLiveTest', 'WorkshopItems': '', 'Open': 'true', 'Public': 'false',
        'PauseEmpty': 'false', 'DefaultPort': '16361', 'UDPPort': '16362', 'DoLuaChecksum': 'true',
        'RCONPort': '27015', 'RCONPassword': RCON_PASSWORD})
    mods = CLIENT_PROFILE / 'mods'
    mods.mkdir(parents=True, exist_ok=True)
    link(mods / 'SlidingGates', PACKAGE)
    link(mods / 'SGLiveTest', HARNESS)
    (mods / 'default.txt').write_text('VERSION = 1,\nmods { mod = SlidingGates, mod = SGLiveTest, }\nmaps { }\n')
    (SERVER_PROFILE / 'Lua').mkdir(exist_ok=True)


def phase(name):
    (SERVER_PROFILE / 'Lua' / 'sglt_phase.txt').write_text(name + '\n')


# ---------------------------------------------------------------- server

def docker_path(p):
    return str(p).replace('\\', '/')


def server_create():
    sh('docker', 'rm', '-f', CONTAINER, check=False)
    sh('docker', 'run', '-d', '--name', CONTAINER,
       '-p', '127.0.0.1:16361:16361/udp', '-p', '127.0.0.1:16362:16362/udp', '-p', f'127.0.0.1:{RCON_PORT}:27015/tcp',
       '-v', f'{VOLUME}:/data', '-v', f'{docker_path(SERVER_PROFILE)}:/root/Zomboid',
       '-v', f'{docker_path(PACKAGE)}:/root/Zomboid/mods/SlidingGates:ro',
       '-v', f'{docker_path(HARNESS)}:/root/Zomboid/mods/SGLiveTest:ro',
       '--workdir', '/data', '--entrypoint', 'bash', IMAGE,
       '-c', f'exec ./start-server.sh -nosteam -servername {SERVER_NAME} -adminpassword {ADMIN_PASSWORD}',
       env={**os.environ, 'MSYS_NO_PATHCONV': '1'})


def server_log():
    return sh('docker', 'logs', CONTAINER, check=False).stdout


def wait_for(fn, timeout, what, interval=2):
    end = time.time() + timeout
    while time.time() < end:
        value = fn()
        if value:
            return value
        time.sleep(interval)
    raise TimeoutError(what)


def wait_server_started(count):
    wait_for(lambda: server_log().count('*** SERVER STARTED ****') >= count, 900, 'server start')


def rcon(command):
    with socket.create_connection(('127.0.0.1', RCON_PORT), timeout=10) as s:
        def packet(rid, kind, body):
            data = struct.pack('<ii', rid, kind) + body.encode() + b'\x00\x00'
            s.sendall(struct.pack('<i', len(data)) + data)

        def read():
            size = struct.unpack('<i', s.recv(4))[0]
            data = b''
            while len(data) < size:
                data += s.recv(size - len(data))
            rid, _ = struct.unpack('<ii', data[:8])
            return rid, data[8:-2].decode(errors='replace')

        packet(1, 3, RCON_PASSWORD)
        rid, _ = read()
        if rid == -1:
            rid, _ = read()
        if rid != 1:
            raise RuntimeError('RCON authentication failed')
        packet(2, 2, command)
        return read()[1]


# ---------------------------------------------------------------- client

user32 = ctypes.WinDLL('user32', use_last_error=True)


def client_running():
    return 'ProjectZomboid64.exe' in sh('tasklist', '/FI', 'IMAGENAME eq ProjectZomboid64.exe', check=False).stdout


def client_start():
    log = CLIENT_PROFILE / 'console.txt'
    if log.exists():
        log.unlink()
    return subprocess.Popen([str(GAME / 'ProjectZomboid64.exe'), '-nosteam', '-debug', f'-cachedir={CLIENT_PROFILE}'],
                            cwd=GAME, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def client_stop(proc):
    if proc and proc.poll() is None:
        sh('taskkill', '/PID', str(proc.pid), '/T', '/F', check=False)
        time.sleep(3)


def client_log():
    p = CLIENT_PROFILE / 'console.txt'
    return p.read_text(encoding='utf-8', errors='replace') if p.exists() else ''


def click_window(pid):
    """Click the centre of the game window (the client waits on "Click to start" after loading)."""
    user32.SetProcessDPIAware()
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(visit, 0)
    if not found:
        return False
    rect = wintypes.RECT()
    user32.GetWindowRect(found[0], ctypes.byref(rect))
    user32.SetForegroundWindow(found[0])
    time.sleep(0.3)
    user32.SetCursorPos((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)
    user32.mouse_event(2, 0, 0, 0, 0)
    time.sleep(0.08)
    user32.mouse_event(4, 0, 0, 0, 0)
    return True


def client_join():
    proc = client_start()
    end = time.time() + 900
    while time.time() < end:
        log = client_log()
        if '[SGLT CLIENT] WORLD STARTED' in log:
            return proc
        if 'LoadingQueueState' in log:
            click_window(proc.pid)
        if proc.poll() is not None:
            break
        time.sleep(5)
    client_stop(proc)
    raise TimeoutError('client did not reach the world')


def wait_marker(marker, timeout):
    def seen():
        log = server_log()
        if '[SGLT SERVER] FATAL' in log:
            raise RuntimeError(re.findall(r'\[SGLT SERVER\] FATAL.*', log)[-1])
        return marker in log
    wait_for(seen, timeout, marker, interval=3)


# ---------------------------------------------------------------- report

ERROR_PATTERNS = [r'attempt to (index|call|perform|compare|concatenate)', r'SG_[A-Za-z]+\.lua:\d+', r'SGLT_[A-Za-z]+\.lua:\d+',
                  r'MOD:Sliding Gates\).*(ERROR|Exception)']


def collect():
    server, client = server_log(), client_log()
    for side, text in (('server', server), ('client', client)):
        lines = re.findall(rf'\[SGLT {side.upper()}\] (PASS|FAIL) (.*)', text)
        report.setdefault('scenario', {})[side] = [f'{a} {b.strip()}' for a, b in lines]
        for verdict, what in lines:
            if verdict == 'FAIL':
                report['failures'].append(f'{side}: {what.strip()}')
        errors = sorted({line.strip()[:240] for line in text.splitlines() if any(re.search(p, line) for p in ERROR_PATTERNS)})
        report.setdefault('lua_errors', {})[side] = errors
        note(f'no mod Lua errors on the {side}', not errors, '\n  '.join(errors[:10]))
    passes = sum(len([l for l in v if l.startswith('PASS')]) for v in report['scenario'].values())
    fails = sum(len([l for l in v if l.startswith('FAIL')]) for v in report['scenario'].values())
    note('in-game scenario checks', fails == 0 and passes > 0, f'{passes} passed, {fails} failed')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--skip-unit', action='store_true')
    ap.add_argument('--keep-server', action='store_true')
    ap.add_argument('--only-a', action='store_true', help='stop after phase A (no restart, no non-admin step)')
    args = ap.parse_args()
    if not args.skip_unit:
        unit_tests()
    if client_running():
        raise SystemExit('Close Project Zomboid first: the run starts its own client.')
    prepare()
    proc = None
    try:
        phase('A')
        server_create()
        wait_server_started(1)
        boot = server_log()
        note('release package loads on the dedicated server', 'loading SlidingGates' in boot and 'loading SGLiveTest' in boot)
        proc = client_join()
        note('client joins with Lua checksum on (package matches)', True)
        wait_marker('PHASE A DONE', 1800)
        if args.only_a:
            return
        client_stop(proc)
        proc = None
        print(rcon('save'), flush=True)
        time.sleep(10)
        print(rcon('quit'), flush=True)
        wait_for(lambda: 'running' not in sh('docker', 'inspect', '-f', '{{.State.Status}}', CONTAINER).stdout, 180, 'server quit')
        phase('B')
        sh('docker', 'start', CONTAINER)
        wait_server_started(2)
        note('server restarts on the saved world', True)
        proc = client_join()
        wait_marker('NONADMIN READY', 600)
        print(rcon('setaccesslevel admin user'), flush=True)
        try:
            wait_marker('NONADMIN DONE', 300)
        finally:
            print(rcon('setaccesslevel admin admin'), flush=True)
        wait_marker('PHASE B DONE', 300)
    except Exception as e:  # recorded, then the logs are still collected
        note('run completed', False, f'{type(e).__name__}: {e}')
    finally:
        collect()
        client_stop(proc)
        if not args.keep_server:
            try:
                rcon('quit')
            except OSError:
                pass
            sh('docker', 'stop', '-t', '60', CONTAINER, check=False)
        (RT / 'live-server.log').write_text(server_log(), encoding='utf-8')
        report['finished'] = datetime.now().isoformat()
        (RT / 'live-report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
        print(f"\n{'FAILED' if report['failures'] else 'ALL PASSED'}: {len(report['failures'])} failure(s). Report: {RT / 'live-report.json'}")
    sys.exit(1 if report['failures'] else 0)


if __name__ == '__main__':
    main()
