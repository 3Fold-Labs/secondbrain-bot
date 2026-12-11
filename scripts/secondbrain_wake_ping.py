#!/usr/bin/env python3
"""SecondBrain wake ping v0.1.0.

Once per day, the first time this computer is in a real user wake after morning_hour
(5 AM by default) local time, tell the owner's SecondBrain bot to check the previous
night's vault run.

On a Mac, a real user wake means a full wake with the lid open, or a full wake with the
lid closed but an external display awake (clamshell mode). Lid-closed DarkWakes
(maintenance wakes that macOS starts on its own) are skipped and never set the daily
marker. On other systems every wake counts as a real user wake.

If the config names an app_executable (for example the bot's desktop app), the ping
also waits for that app to be running, up to app_wait_seconds.

The webhook URL and signing key are set per install. The key is read from a
file (mode 600 on Unix) and is never printed or logged.

Test switches (never set by the scheduler):
  SECONDBRAIN_WAKE_PING_DRY_RUN=1     evaluate every gate and log the decision, but
                                     never POST and never write the daily marker.
  SECONDBRAIN_WAKE_PING_STATE_FILE    path to a JSON file that overrides the detected
                                     power state and app state, for testing, e.g.
                                     {"full_wake": false, "lid_closed": true,
                                      "external_awake": false, "app_running": true,
                                      "now": "2026-12-09T05:21:00",
                                      "stamp_path": "/tmp/stamp"}
"""
import argparse
import ctypes
import datetime
import hashlib
import hmac
import json
import os
import plistlib
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

VERSION = '0.1.0'
DEFAULT_CONFIG_NAME = 'secondbrain_wake_ping.json'
DEFAULT_MORNING_HOUR = 5
DEFAULT_APP_WAIT_SECONDS = 120
APP_POLL_SECONDS = 10
GRAPHICS_BIT = 0x02          # kIOPMSystemCapabilityGraphics: set in FullWake, clear in DarkWake
DRY_RUN = os.environ.get('SECONDBRAIN_WAKE_PING_DRY_RUN') == '1'


def log(msg):
    now = datetime.datetime.now()
    tag = ' [dry-run]' if DRY_RUN else ''
    print('[%s]%s %s' % (now.strftime('%m/%d/%Y %I:%M:%S %p'), tag, msg), flush=True)


def load_overrides():
    p = os.environ.get('SECONDBRAIN_WAKE_PING_STATE_FILE')
    if not p:
        return {}
    try:
        with open(p, encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


OV = load_overrides()


def power_state():
    """Mac only. Return (full_wake, lid_closed) from IOPMrootDomain."""
    if 'full_wake' in OV or 'lid_closed' in OV:
        return bool(OV.get('full_wake')), bool(OV.get('lid_closed'))
    out = subprocess.run(['/usr/sbin/ioreg', '-a', '-r', '-n', 'IOPMrootDomain', '-d', '1'],
                         capture_output=True, timeout=20).stdout
    d = plistlib.loads(out)[0]
    caps = d.get('System Capabilities')
    if caps is None:
        raise RuntimeError('System Capabilities missing')
    return bool(int(caps) & GRAPHICS_BIT), bool(d.get('AppleClamshellState'))


def external_display_awake():
    """Mac only. True if any non-built-in online display is not asleep (clamshell mode with a monitor)."""
    if 'external_awake' in OV:
        return bool(OV['external_awake'])
    cg = ctypes.CDLL('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')
    ids = (ctypes.c_uint32 * 16)()
    n = ctypes.c_uint32()
    cg.CGGetOnlineDisplayList(16, ids, ctypes.byref(n))
    for i in range(n.value):
        if not cg.CGDisplayIsBuiltin(ids[i]) and not cg.CGDisplayIsAsleep(ids[i]):
            return True
    return False


def app_running(app_executable):
    if 'app_running' in OV:
        return bool(OV['app_running'])
    if os.name == 'nt':
        out = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'], capture_output=True, text=True, timeout=20).stdout
        want = os.path.basename(app_executable).lower()
        return any(line.split('","')[0].strip('"').lower() == want for line in out.splitlines())
    out = subprocess.run(['/bin/ps', '-axo', 'comm='], capture_output=True, text=True, timeout=20).stdout
    return any(line.strip() == app_executable for line in out.splitlines())


def real_user_wake(required):
    """Return (ok, reason)."""
    if not required:
        return True, 'real-user-wake check off'
    if sys.platform != 'darwin' and 'full_wake' not in OV and 'lid_closed' not in OV:
        return True, 'not a Mac; every wake counts'
    try:
        full_wake, lid_closed = power_state()
    except Exception as e:
        # Fail open so an unreadable power state cannot silence the morning check forever.
        return True, 'could not read power state (%s); treated as a real wake' % type(e).__name__
    if not full_wake:
        return False, 'DarkWake (no graphics capability)'
    if not lid_closed:
        return True, 'full wake, lid open'
    try:
        ext = external_display_awake()
    except Exception as e:
        return True, 'lid closed, could not read displays (%s); treated as a real wake' % type(e).__name__
    if ext:
        return True, 'full wake, lid closed, external display awake'
    return False, 'lid closed and no external display awake'


def config_path_from_args(args):
    if args.config:
        return os.path.abspath(args.config)
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(here, DEFAULT_CONFIG_NAME)


def load_config(path):
    with open(path, encoding='utf-8') as f:
        cfg = json.load(f)
    if not isinstance(cfg, dict):
        raise ValueError('config must be a JSON object')
    base = os.path.dirname(os.path.abspath(path))
    url = (cfg.get('webhook_url') or '').strip()
    if not url:
        raise ValueError('webhook_url is missing')
    key_file = cfg.get('key_file') or 'wake_ping.key'
    stamp_file = cfg.get('stamp_file') or 'wake_ping.last'
    if not os.path.isabs(key_file):
        key_file = os.path.join(base, key_file)
    if not os.path.isabs(stamp_file):
        stamp_file = os.path.join(base, stamp_file)
    hour = int(cfg.get('morning_hour', DEFAULT_MORNING_HOUR))
    if hour < 0 or hour > 23:
        raise ValueError('morning_hour must be 0..23')
    real_wake = cfg.get('require_real_user_wake', True)
    if not isinstance(real_wake, bool):
        raise ValueError('require_real_user_wake must be true or false')
    app_executable = str(cfg.get('app_executable') or '').strip()
    app_wait = int(cfg.get('app_wait_seconds', DEFAULT_APP_WAIT_SECONDS))
    if app_wait < 0 or app_wait > 1800:
        raise ValueError('app_wait_seconds must be 0..1800')
    return {
        'webhook_url': url,
        'key_file': key_file,
        'stamp_file': stamp_file,
        'morning_hour': hour,
        'require_real_user_wake': real_wake,
        'app_executable': app_executable,
        'app_wait_seconds': app_wait,
    }


def today_stamp(now=None):
    now = now or datetime.datetime.now()
    return now.strftime('%m-%d-%Y')


def already_sent(stamp_file, today):
    try:
        with open(stamp_file, encoding='utf-8') as f:
            return f.read().strip() == today
    except FileNotFoundError:
        return False


def write_stamp(stamp_file, today):
    tmp = stamp_file + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(today)
    os.replace(tmp, stamp_file)


def read_key(key_file):
    with open(key_file, 'rb') as f:
        key = f.read().strip()
    if not key:
        raise ValueError('key file is empty')
    return key


def ping(url, key, today, host, event='computer_awake', extra=None):
    payload = {'event': event, 'date': today, 'host': host}
    if extra:
        payload.update(extra)
    body = json.dumps(payload, separators=(',', ':')).encode('utf-8')
    t = str(int(time.time()))
    sig = hmac.new(key, t.encode('utf-8') + b'.' + body, hashlib.sha256).hexdigest()
    req = urllib.request.Request(url, data=body, method='POST', headers={
        'Content-Type': 'application/json',
        'X-SecondBrain-Signature': 't=%s,v1=%s' % (t, sig),
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def main(argv=None):
    ap = argparse.ArgumentParser(
        description='Ping the SecondBrain morning check once per day after morning_hour.')
    ap.add_argument('--config', help='path to secondbrain_wake_ping.json')
    ap.add_argument('--check', action='store_true',
                    help='print whether a ping would be sent; write nothing')
    ap.add_argument('--problem', nargs='?', const='unspecified', default=None,
                    help='send an intake-problem ping now; used only when the local health check finds a new missed or failed run. Does not count as the daily morning ping.')
    ap.add_argument('--version', action='store_true')
    args = ap.parse_args(argv)
    if args.version:
        print(VERSION)
        return 0
    try:
        cfg = load_config(config_path_from_args(args))
    except FileNotFoundError:
        log('ping skipped: config file missing')
        return 0
    except (ValueError, json.JSONDecodeError) as e:
        log('ping skipped: bad config (%s)' % e)
        return 0
    now = datetime.datetime.fromisoformat(OV['now']) if 'now' in OV else datetime.datetime.now()
    today = today_stamp(now)
    stamp_file = OV.get('stamp_path', cfg['stamp_file'])
    if args.problem:
        issue = str(args.problem)
        if args.check or DRY_RUN:
            key_ok = os.path.isfile(cfg['key_file'])
            print('would send intake_problem (%s); key file %s' % (issue, 'present' if key_ok else 'missing'))
            return 0 if key_ok else 1
        try:
            key = read_key(cfg['key_file'])
        except (FileNotFoundError, ValueError):
            log('problem ping skipped: key file missing or unusable')
            return 1
        host = socket.gethostname()
        try:
            code = ping(cfg['webhook_url'], key, today, host, event='intake_problem', extra={'issue': issue})
        except Exception as e:
            log('problem ping failed: %s' % type(e).__name__)
            return 1
        if 200 <= code < 300:
            log('problem ping sent (%s, HTTP %s)' % (issue, code))
            return 0
        log('problem ping rejected HTTP %s' % code)
        return 1
    if now.hour < cfg['morning_hour']:
        if args.check or DRY_RUN:
            print('before morning_hour; would not ping')
        return 0
    if already_sent(stamp_file, today):
        if args.check or DRY_RUN:
            print('already sent for %s; would not ping' % today)
        return 0

    ok, reason = real_user_wake(cfg['require_real_user_wake'])
    if not ok:
        log('skip: not a real user wake: %s; daily marker not set, will check again' % reason)
        return 0

    app = cfg['app_executable']
    if app:
        waited = 0
        while not app_running(app) and waited < cfg['app_wait_seconds'] and not (args.check or DRY_RUN):
            time.sleep(APP_POLL_SECONDS)
            waited += APP_POLL_SECONDS
        if not app_running(app):
            log('skip: real user wake (%s) but the configured app is not running after %ss; will retry' % (reason, waited))
            return 0

    if args.check or DRY_RUN:
        key_ok = os.path.isfile(cfg['key_file'])
        print('would ping for %s (%s); key file %s; nothing sent, marker not set' % (today, reason, 'present' if key_ok else 'missing'))
        return 0 if key_ok else 1
    try:
        key = read_key(cfg['key_file'])
    except FileNotFoundError:
        log('ping skipped: key file missing, will retry')
        return 0
    except ValueError:
        log('ping skipped: key file unusable, will retry')
        return 0
    host = socket.gethostname()
    try:
        code = ping(cfg['webhook_url'], key, today, host)
    except Exception as e:
        log('ping failed, will retry: %s' % type(e).__name__)
        return 0
    if 200 <= code < 300:
        write_stamp(stamp_file, today)
        log('ping sent for %s (HTTP %s; %s)' % (today, code, reason))
        return 0
    log('ping rejected HTTP %s, will retry' % code)
    return 0


if __name__ == '__main__':
    sys.exit(main())
