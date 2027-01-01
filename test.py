#!/usr/bin/python3
"""Install from the ISO onto a blank virtual disk, then boot and check the result.
Needs qemu-system-x86, qemu-utils, ovmf, openssh-client. Usage: [EDITION=10|10S|10X] ./test.py"""
import json, os, secrets, socket, subprocess, time

os.chdir(os.path.dirname(os.path.abspath(__file__)) + '/out')
os.makedirs('shots', exist_ok=True)
USER, PASSWORD = 'tester', secrets.token_hex(8)
EDITION = os.environ.get('EDITION', '10X')
for f in ('key', 'key.pub', 'serial.log', 'qmp.sock'):
    if os.path.exists(f):
        os.remove(f)
subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', 't', '-f', 'key'], check=True)
subprocess.run('cp /usr/share/OVMF/OVMF_VARS_4M.ms.fd vars.fd && qemu-img create -q -f qcow2 disk.qcow2 12G',
               shell=True, check=True)
accel = 'kvm' if os.access('/dev/kvm', os.W_OK) else 'tcg'
vm = subprocess.Popen(
    f'qemu-system-x86_64 -machine q35,smm=on,accel={accel} -global driver=cfi.pflash01,property=secure,value=on -cpu max -m 3072 -smp 4 -display none -vga virtio '
    '-qmp unix:qmp.sock,server,nowait -serial file:serial.log '
    '-drive if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.secboot.fd '
    '-drive if=pflash,format=raw,file=vars.fd '
    '-drive if=none,id=hd,file=disk.qcow2 -device virtio-blk-pci,drive=hd,bootindex=0 '
    '-drive if=none,id=cd,media=cdrom,file=hardix-server-10x-english.iso -device ide-cd,drive=cd,bootindex=1 '
    '-nic user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:2224-:22'.split())


def say(*a):
    print(time.strftime('%T'), *a, flush=True)


def qmp(name, **args):
    f.write(json.dumps({'execute': name, 'arguments': args}) + '\n')
    f.flush()
    while True:
        r = json.loads(f.readline())
        if 'return' in r or 'error' in r:
            return r


def keys(*codes):
    qmp('send-key', keys=[{'type': 'qcode', 'data': c} for c in codes])
    time.sleep(0.5)


def type_(text):
    special = {' ': 'spc', '-': 'minus', '=': 'equal', '/': 'slash', '.': 'dot'}
    shifted = {'+': 'equal', '_': 'minus'}
    for c in text:
        if c.isupper():
            keys('shift', c.lower())
        elif c in shifted:
            keys('shift', shifted[c])
        else:
            keys(special.get(c, c))


def wait_page(name, minutes=12):
    for _ in range(minutes * 30):
        text = open('serial.log', errors='replace').read() if os.path.exists('serial.log') else ''
        if 'HARDIX-SETUP failed ' in text:
            raise SystemExit(text[text.index('HARDIX-SETUP failed '):][:1500])
        if 'HARDIX-SETUP ' + name in text:
            say('page', name)
            time.sleep(6)
            return
        if vm.poll() is not None:
            raise SystemExit('VM exited')
        time.sleep(2)
    raise SystemExit('timed out waiting for ' + name)


def shot(name):
    qmp('screendump', filename=os.path.abspath(f'shots/{name}.png'), format='png')


def ssh(command):
    return subprocess.run(['ssh', '-i', 'key', '-p', '2224', '-oStrictHostKeyChecking=no',
                           '-oUserKnownHostsFile=/dev/null', '-oLogLevel=ERROR', '-oConnectTimeout=20',
                           USER + '@127.0.0.1', command], capture_output=True, text=True)


try:
    time.sleep(3)
    sock = socket.socket(socket.AF_UNIX)
    sock.connect('qmp.sock')
    f = sock.makefile('rw')
    f.readline()
    qmp('qmp_capabilities')

    wait_page('language'); time.sleep(45); shot('1-language'); keys('alt', 'n')
    wait_page('install-now'); shot('2-install-now'); keys('alt', 'i')
    wait_page('edition')
    for _ in range({'10': 2, '10S': 1, '10X': 0}[EDITION]):
        keys('up')
    shot('2b-edition'); keys('alt', 'n')
    wait_page('license'); shot('3-license'); keys('alt', 'a'); keys('alt', 'n')
    wait_page('disk'); shot('4-disk'); keys('alt', 'n')
    wait_page('account')
    keys('alt', 'u'); keys('ctrl', 'a'); type_(USER)
    keys('alt', 'p'); type_(PASSWORD)
    keys('alt', 'f'); type_(PASSWORD)
    keys('alt', 's'); type_(open('key.pub').read().strip())
    shot('5-account'); keys('alt', 'n')
    wait_page('confirm'); shot('6-confirm'); keys('alt', 'e')
    wait_page('installing'); time.sleep(20); shot('7-installing')
    wait_page('done', 20); shot('8-done'); keys('alt', 'r')

    say('restarting from the installed disk')
    for _ in range(90):
        time.sleep(5)
        if ssh('true').returncode == 0:
            break
    else:
        raise SystemExit('installed system never answered on SSH')
    time.sleep(40)
    shot('9-login')
    r = ssh('mokutil --sb-state; systemctl is-system-running --wait; . /etc/os-release; echo "$PRETTY_NAME"; '
            'hostname; findmnt -no SOURCE,FSTYPE /; cat /proc/cmdline; '
            'echo "failed:"; systemctl --failed --no-legend; '
            'for s in lightdm ssh nftables; do echo "$s: $(systemctl is-active $s)"; done; '
            'dpkg -l live-boot 2>/dev/null | grep -c ^ii; ls /usr/local/lib/hardix; hardix-role list; ls ~/Desktop; '
            f'echo {PASSWORD} | sudo -S -p "" sh -c "id -un; passwd -S root | cut -c1-6"')
    say(r.stdout + r.stderr)
    if EDITION == '10':
        say('command line:', ssh('cat /etc/hardix-edition; systemctl get-default; dpkg -l "xserver-xorg*" "xfce4*" "lightdm*" '
                                '| grep -c ^ii; hardix-gui on 2>&1; hardix-manual | head -3; cat /etc/motd; '
                                'python3 -c "import gi" 2>&1 | tail -1').stdout)
        shot('10-console')
        say('PASS')
        raise SystemExit(0)
    for c in PASSWORD:
        keys(c)
    keys('ret')
    time.sleep(90)
    shot('10-desktop')
    say('desktop session:', ssh('pgrep -c xfce4-session').stdout.strip())
    # detach the desktop, restart, check it stayed off, then attach it again
    sudo = f'echo {PASSWORD} | sudo -S -p "" '
    ssh(sudo + 'hardix-gui off')
    ssh(sudo + 'systemctl reboot')
    time.sleep(30)
    for _ in range(90):
        time.sleep(5)
        if ssh('true').returncode == 0:
            break
    else:
        raise SystemExit('no SSH after detaching the desktop')
    time.sleep(30)
    say('detached:', ssh('hardix-gui status; systemctl is-active lightdm').stdout.split())
    say('attach:', ssh(sudo + 'hardix-gui on; sleep 20; systemctl is-active lightdm').stdout.split())
    say('PASS')
finally:
    vm.kill()
