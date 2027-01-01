#!/usr/bin/python3
"""Install the live system onto a disk. Reads answers as JSON on stdin; prints 'percent message'."""
import json, os, re, subprocess, sys

T = '/mnt/target'
# removed from Edition 10, which is command line only
DESKTOP = ['xserver-xorg*', 'xorg*', 'xfce4*', 'lightdm*', 'thunar*', 'mousepad', 'xinit', 'x11-xserver-utils',
           'x11-xkb-utils', 'python3-gi', 'gir1.2-gtk-3.0', 'adwaita-icon-theme', 'librsvg2-common',
           'xdg-desktop-portal*', 'dbus-x11']
SQUASHFS = '/run/live/medium/live/filesystem.squashfs'


def say(pct, msg):
    print(pct, msg, flush=True)


def run(*cmd, **kw):
    subprocess.run(cmd, check=True, stdout=sys.stderr, **kw)


def chroot(*cmd, **kw):
    run('chroot', T, *cmd, **kw)


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(T + path), exist_ok=True)
    with open(T + path, 'w') as f:
        f.write(text)
    if mode is not None:
        os.chmod(T + path, mode)


def main():
    a = json.load(sys.stdin)
    disk, user = a['disk'], a['username']
    if not os.path.isdir('/sys/firmware/efi'):
        sys.exit('This computer started in legacy BIOS mode. Turn on UEFI and start Setup again.')

    say(2, 'Preparing the disk')
    run('wipefs', '-a', disk)
    run('sfdisk', '--wipe', 'always', disk,
        input=b'label: gpt\nsize=512MiB, type=U\ntype=L\n')
    run('udevadm', 'settle')
    sep = 'p' if disk[-1].isdigit() else ''
    esp, root = disk + sep + '1', disk + sep + '2'
    say(8, 'Formatting')
    run('mkfs.vfat', '-F', '32', '-n', 'HARDIXEFI', esp)
    run('mkfs.ext4', '-q', '-F', '-L', 'hardix-root', root)
    os.makedirs(T, exist_ok=True)
    run('mount', root, T)
    try:
        say(12, 'Copying files')
        p = subprocess.Popen(['unsquashfs', '-f', '-percentage', '-d', T, SQUASHFS],
                             stdout=subprocess.PIPE, text=True)
        last = 12
        for line in p.stdout:
            if line.strip().isdigit():
                pct = 12 + int(line) * 63 // 100
                if pct > last:
                    last = pct
                    say(pct, 'Copying files (%s%%)' % line.strip())
        if p.wait():
            raise RuntimeError('copying files failed')
        os.makedirs(T + '/boot/efi', exist_ok=True)
        run('mount', esp, T + '/boot/efi')
        for d in ('dev', 'dev/pts', 'proc', 'sys'):
            run('mount', '--bind', '/' + d, T + '/' + d)

        say(76, 'Applying your settings')
        uuid = lambda dev: subprocess.check_output(
            ['blkid', '-s', 'UUID', '-o', 'value', dev], text=True).strip()
        write('/etc/fstab', 'UUID=%s / ext4 errors=remount-ro 0 1\nUUID=%s /boot/efi vfat umask=0077 0 1\n'
              % (uuid(root), uuid(esp)))
        edition = a.get('edition', '10X')
        if edition not in ('10', '10S', '10X'):
            raise ValueError('bad edition')
        write('/etc/hardix-edition', edition + '\n')
        for path, old, new in (
                ('/usr/lib/os-release', 'Hardix Server 10X', 'Hardix Server ' + edition),
                ('/etc/issue', 'Hardix Server 10X', 'Hardix Server ' + edition),
                ('/usr/share/backgrounds/hardix/wallpaper.svg', '>10X</tspan>', '>%s</tspan>' % edition)):
            with open(T + path) as f:
                text = f.read()
            write(path, text.replace(old, new))
        h = a['hostname']
        write('/etc/hostname', h + '\n')
        write('/etc/hosts', '127.0.0.1 localhost\n127.0.1.1 %s\n::1 localhost ip6-localhost\n' % h)
        zone = a['timezone']
        if not re.fullmatch(r'[A-Za-z0-9_+\-/]+', zone) or '..' in zone:
            raise ValueError('bad time zone')
        chroot('ln', '-sfn', '/usr/share/zoneinfo/' + zone, '/etc/localtime')
        write('/etc/timezone', zone + '\n')
        kb = a['keyboard']
        write('/etc/default/keyboard', 'XKBMODEL="pc105"\nXKBLAYOUT="%s"\n' % kb)
        write('/etc/X11/xorg.conf.d/00-keyboard.conf',
              'Section "InputClass"\n  Identifier "keyboard"\n  MatchIsKeyboard "on"\n'
              '  Option "XkbLayout" "%s"\nEndSection\n' % kb)
        if edition == '10':   # before the user is made, so no desktop icons are copied
            chroot('sh', '-c', 'rm -rf /etc/skel/Desktop /etc/xdg/autostart/hardix-manual.desktop '
                   '/usr/share/applications/hardix-manual.desktop /usr/local/bin/hardix-server-manager')
            write('/etc/motd', 'Hardix Server 10 (command line)\n'
                  '  Manual:  hardix-manual\n  Roles:   sudo hardix-role list\n'
                  '           sudo hardix-role add files\n')
        chroot('useradd', '-m', '-s', '/bin/bash', '-U', '-G', 'sudo', user)
        chroot('chpasswd', input=('%s:%s\n' % (user, a['password'])).encode())
        chroot('passwd', '-l', 'root')
        if a.get('sshkey'):
            write('/home/%s/.ssh/authorized_keys' % user, a['sshkey'] + '\n', 0o600)
            os.chmod(T + '/home/%s/.ssh' % user, 0o700)
            chroot('chown', '-R', '%s:%s' % (user, user), '/home/%s/.ssh' % user)

        say(82, 'Removing Setup files')
        chroot('env', 'DEBIAN_FRONTEND=noninteractive', 'apt-get', 'purge', '-y',
               'live-boot', 'live-boot-initramfs-tools')
        chroot('systemctl', 'disable', 'hardix-setup')
        if edition == '10':
            say(85, 'Removing the desktop')
            env = ('env', 'DEBIAN_FRONTEND=noninteractive', 'apt-get', '-y')
            chroot('systemctl', 'set-default', 'multi-user.target')
            chroot(*env, 'purge', *DESKTOP)
            chroot(*env, 'autoremove', '--purge')
        for f in ('/etc/systemd/system/hardix-setup.service',
                  '/etc/systemd/system/lightdm.service.d/not-live.conf'):
            os.remove(T + f)
        for f in ('setup.py', 'setup-session', 'install.py'):
            os.remove(T + '/usr/local/lib/hardix/' + f)

        say(88, 'Preparing startup files')
        # the ISO carries only one copy of the boot image (the one Setup runs from), so build it here
        for name in os.listdir(T + '/boot'):
            if name.startswith('vmlinuz-'):
                chroot('update-initramfs', '-c', '-k', name[len('vmlinuz-'):])
        say(94, 'Installing the boot loader')
        chroot('grub-install', '--target=x86_64-efi', '--efi-directory=/boot/efi',
               '--removable', '--no-nvram', '--uefi-secure-boot')
        # Which signed GRUB ends up on the disk decides where it looks first: the removable-media build
        # reads /boot/grub/grub.cfg on the EFI partition, the other one EFI/ubuntu/grub.cfg. Write both.
        first = ('search --no-floppy --fs-uuid --set=root %s\nset prefix=($root)/boot/grub\n'
                 'configfile $prefix/grub.cfg\n' % uuid(root))
        write('/boot/efi/EFI/ubuntu/grub.cfg', first)
        write('/boot/efi/boot/grub/grub.cfg', first)
        write('/boot/efi/.disk/info', 'Hardix Server\n')
        # keep the fallback boot files current when GRUB or shim get security updates
        chroot('debconf-set-selections', input=b'grub-efi-amd64 grub2/force_efi_extra_removable boolean true\n')
        # /boot/vmlinuz and initrd.img are links that kernel updates keep current
        write('/boot/grub/grub.cfg',
              'insmod part_gpt\ninsmod ext2\nsearch --no-floppy --fs-uuid --set=root %s\n'
              'linux /boot/vmlinuz root=UUID=%s ro console=tty0 console=ttyS0,115200\n'
              'initrd /boot/initrd.img\nboot\n' % (uuid(root), uuid(root)))
    finally:
        subprocess.run(['umount', '-R', T])
    say(100, 'Finished')


if __name__ == '__main__':
    main()
