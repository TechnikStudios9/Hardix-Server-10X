#!/usr/bin/python3
"""Runs two real servers on this computer and tries good, bad and damaged packets."""
import base64, os, subprocess, sys, tempfile, time
import sd

here = os.path.dirname(os.path.abspath(__file__))
os.chdir(tempfile.mkdtemp())
subprocess.run('openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=hardix '
               '-keyout key.pem -out cert.pem'.split(), check=True, capture_output=True)
env = dict(os.environ, SD_PASSWORD='test-password')


def serve(folder, port, *extra):
    return subprocess.Popen([sys.executable, here + '/sd.py', 'serve', '--cert', 'cert.pem', '--key', 'key.pem',
                             '--dir', folder, '--port', str(port), *extra], env=env)


def send(name, data, password='test-password', port=7411):
    open(name, 'wb').write(data)
    return sd.send('127.0.0.1:%d' % port, 'cert.pem', name, password)


def damaged_sender(name, data, times):
    """Announce data but send the first `times` pieces damaged; then say the piece is lost."""
    sock, f = sd.connect('127.0.0.1:7411', 'cert.pem')
    with sock:
        sd.put(f, type='ping')
        sd.get(f)
        sd.put(f, type='packet', password='test-password', name=name, size=len(data),
               sha256=sd.digest(data), pieces=[sd.digest(data)])
        n = 0
        while (r := sd.get(f))['status'] == 'send':
            n += 1
            good = base64.b64encode(data).decode()
            sd.put(f, data=base64.b64encode(b'garbage').decode() if n <= times else good)
        return r, n


def check(label, ok):
    print(('PASS ' if ok else 'FAIL ') + label)
    if not ok:
        raise SystemExit(1)


servers = [serve('peer', 7412), serve('main', 7411, '--peer', '127.0.0.1:7412')]
try:
    time.sleep(1.5)
    big = os.urandom(200000)
    check('good packet accepted', send('notes.bin', big)['status'] == 'done'
          and open('main/inbox/notes.bin', 'rb').read() == big)
    check('wrong password rejected', send('a.txt', b'hi', 'wrong-password')['reason'] == 'wrong password')
    r = send('evil.sh', b'#!/bin/sh\nrm -rf /\n')
    check('script quarantined', r['status'] == 'rejected' and not os.path.exists('main/inbox/evil.sh'))
    held = [n for n in os.listdir('main/quarantine') if n.endswith('.quarantined')]
    check('quarantine files are locked down', held and all(
        os.stat('main/quarantine/' + n).st_mode & 0o777 == 0o600 for n in held))
    r, n = damaged_sender('fix.txt', b'damaged once, then fine', 1)
    check('damaged piece asked for again', r['status'] == 'done' and n == 2)
    rare = b'only the nearby computer still has this'
    check('nearby computer got its copy', send('rare.txt', rare, port=7412)['status'] == 'done')
    r, n = damaged_sender('rare.txt', rare, 99)
    check('lost piece rebuilt from nearby computer', r['status'] == 'done'
          and open('main/inbox/rare.txt', 'rb').read() == rare)
    r, n = damaged_sender('gone.txt', b'nobody has this one', 99)
    check('truly lost data reported, nothing saved',
          r['status'] == 'failed' and not os.path.exists('main/inbox/gone.txt'))
finally:
    for s in servers:
        s.terminate()
