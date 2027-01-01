#!/bin/bash
# Build the Hardix installer ISO (UEFI). Run as root on Ubuntu/Debian.
# Usage: ./build.sh            (KERNEL=generic for physical hardware)
#        FULL=1 ./build.sh     (keep all drivers, languages and manuals)
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

SUITE=resolute
MIRROR=${MIRROR:-http://archive.ubuntu.com/ubuntu}
KERNEL=${KERNEL:-virtual}
FULL=${FULL:-0}
if [ "$FULL" = 1 ]; then
  ISO=hardix-server-10x-full.iso; VOLID=HARDIX_10X_FULL; LABEL=Full
else
  ISO=hardix-server-10x-english.iso; VOLID=HARDIX_10X_EN; LABEL=English
fi
[ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
OUT=$PWD/out; R=$OUT/rootfs
cleanup() { for m in dev/pts dev proc sys; do mountpoint -q "$R/$m" && umount -l "$R/$m"; done; true; }
trap cleanup EXIT
cleanup; rm -rf --one-file-system "$OUT"; mkdir -p "$R"

# gutsy is the script all newer Ubuntu releases link to
debootstrap --variant=minbase --components=main,universe "$SUITE" "$R" "$MIRROR" \
  /usr/share/debootstrap/scripts/gutsy

mount -t proc proc "$R/proc"; mount -t sysfs sys "$R/sys"
mount --bind /dev "$R/dev"; mount --bind /dev/pts "$R/dev/pts"

cat > "$R/etc/apt/sources.list" <<L
deb $MIRROR $SUITE main universe
deb $MIRROR $SUITE-updates main universe
deb http://security.ubuntu.com/ubuntu $SUITE-security main universe
L
printf '#!/bin/sh\nexit 101\n' > "$R/usr/sbin/policy-rc.d"; chmod +x "$R/usr/sbin/policy-rc.d"
mkdir -p "$R/etc/initramfs-tools/conf.d"; echo COMPRESS=xz > "$R/etc/initramfs-tools/conf.d/hardix-compress"
if [ "$FULL" != 1 ]; then
# English ISO: no other translations, now or in packages installed later
cat > "$R/etc/dpkg/dpkg.cfg.d/hardix-english" <<L
path-exclude=/usr/share/locale/*
path-include=/usr/share/locale/locale.alias
path-include=/usr/share/locale/en*
path-exclude=/usr/share/man/*
path-include=/usr/share/man/man[1-9]*
L
find "$R/usr/share/locale" -mindepth 1 -maxdepth 1 -type d ! -name 'en*' -exec rm -rf {} +
find "$R/usr/share/man" -mindepth 1 -maxdepth 1 ! -name 'man[1-9]*' -exec rm -rf {} +
fi
chroot "$R" apt-get update
chroot "$R" env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  $(grep -v '^#' packages.list) "linux-image-$KERNEL"

cp -r --no-preserve=ownership overlay/. "$R/"
chmod 755 "$R/etc/nftables.conf"
chmod 755 "$R/usr/local/sbin/hardix-gui" "$R/usr/local/bin/hardix-manual"
sed -i 's/^PRETTY_NAME=.*/PRETTY_NAME="Hardix Server 10X (based on Ubuntu 26.04 LTS)"/' "$R/usr/lib/os-release"

# Ubuntu's Xfce looks here for its default wallpaper (the loader goes by content, not extension)
install -d "$R/usr/share/xfce4/backdrops"
ln -s /usr/share/backgrounds/hardix/wallpaper.svg "$R/usr/share/xfce4/backdrops/xubuntu-wallpaper.png"
# no web browser is shipped, so remove its dock launcher and menu entry
sed -i '/<value type="int" value="15"\/>/d' "$R/etc/xdg/xfce4/panel/default.xml"
chroot "$R" dpkg-divert --rename --divert /usr/share/applications/xfce4-web-browser.desktop.orig \
  --add /usr/share/applications/xfce4-web-browser.desktop
chroot "$R" systemctl enable lightdm
chroot "$R" systemctl set-default graphical.target

chroot "$R" systemctl enable apparmor auditd fail2ban hardix-setup ssh nftables systemd-networkd systemd-resolved systemd-timesyncd
ln -sf ../run/systemd/resolve/stub-resolv.conf "$R/etc/resolv.conf"

# host keys and machine-id must be unique per install, so make them on first boot
rm -f "$R"/etc/ssh/ssh_host_* "$R/usr/sbin/policy-rc.d"
: > "$R/etc/machine-id"
cat > "$R/etc/systemd/system/hardix-hostkeys.service" <<L
[Unit]
Description=Generate SSH host keys on first boot
Before=ssh.service
ConditionPathExists=!/etc/ssh/ssh_host_ed25519_key
[Service]
Type=oneshot
ExecStart=/usr/bin/ssh-keygen -A
[Install]
WantedBy=multi-user.target
L
chroot "$R" systemctl enable hardix-hostkeys
chroot "$R" apt-get clean
mkdir -p "$R/boot/efi"
if [ "$FULL" != 1 ]; then
# No TV tuner, capture card or webcam drivers. Shared video code (v4l2-core, common, cec, rc, mc, ...)
# and the tea575x helper stay, because touchpad, graphics and sound drivers depend on them.
for m in "$R"/usr/lib/modules/*; do
  rm -rf "$m"/kernel/drivers/media/{tuners,dvb-core,dvb-frontends,pci,mmc,firewire,usb}
  [ ! -d "$m/kernel/drivers/media/radio" ] || find "$m/kernel/drivers/media/radio" -type f ! -name 'tea575x*' -delete
  find "$m" \( -name 'v4l2loopback*.ko*' -o -name 'usb_f_uvc.ko*' -o -name 'dvb-ttpci.ko*' \
      -o -name 'b2c2-flexcop*' -o -name 'cxd2880*' -o -name 'intel-ipu7*' -o -name 'smsdvb*' -o -name 'videobuf2-dvb*' \) -delete
  # no sound drivers. The small sound core stays: ThinkPad support and one keyboard driver use it.
  find "$m/kernel/sound" -mindepth 1 -maxdepth 1 ! -name core ! -name 'soundcore.ko*' -exec rm -rf {} +
  find "$m" \( -name 'arizona-haptics*' -o -name 'arizona-micsupp*' -o -name 'gb-audio*' -o -name 'most_snd*' \
      -o -name 'soundwire-*' -o -name 'tda1997x*' -o -name 'u_audio*' -o -name 'usb_f_midi*' -o -name 'usb_f_uac*' \) -delete
  # no Wi-Fi; Hardix networks over wired (or virtual wired) adapters
  rm -rf "$m"/kernel/drivers/net/wireless "$m"/kernel/net/{wireless,mac80211}
  find "$m" \( -name 'cs42l43-sdw*' -o -name 'regmap-sdw*' \) -delete
  # no Bluetooth
  rm -rf "$m"/kernel/drivers/bluetooth "$m"/kernel/net/bluetooth
  find "$m" \( -name 'r8723bs*' -o -name 'virtio_bt*' -o -name 'hid-nintendo*' \) -delete
  chroot "$R" depmod "${m##*/}"
  chroot "$R" update-initramfs -u -k "${m##*/}"
done
# build leftovers. Copyright files are kept, as the licenses require.
find "$R/usr/share/doc" -type f ! -name 'copyright*' -delete
find "$R" -xdev -type d -name __pycache__ -prune -exec rm -rf {} +
find "$R/var/log" -type f -delete
rm -f "$R"/var/cache/debconf/*-old "$R"/var/lib/dpkg/*-old
fi
rm -rf "$R"/var/lib/apt/lists/* "$R"/var/cache/apt/*.bin
install -d "$R/var/lib/apt/lists/partial"
cleanup

# Installer ISO: the system as a squashfs, booted live to run Setup
I=$OUT/iso; mkdir -p "$I/live" "$I/boot/grub"
cp -L "$R/boot/vmlinuz" "$I/live/vmlinuz"
cp -L "$R/boot/initrd.img" "$I/live/initrd.img"
mksquashfs "$R" "$I/live/filesystem.squashfs" -comp xz -b 1M -Xbcj x86 -noappend -quiet -no-progress -wildcards -e "boot/initrd.img-*"
cat > "$I/boot/grub/grub.cfg" <<L
serial --unit=0 --speed=115200
terminal_input serial console
terminal_output serial console
set timeout=10
menuentry "Hardix Server Setup ($LABEL)" {
  linux /live/vmlinuz boot=live components quiet console=tty0 console=ttyS0,115200
  initrd /live/initrd.img
}
menuentry "Hardix Server Setup (safe graphics: use if the screen stays black)" {
  linux /live/vmlinuz boot=live components nomodeset console=ttyS0,115200 console=tty0
  initrd /live/initrd.img
}
L
# Secure Boot chain: shim (signed by Microsoft) -> GRUB (signed by Canonical) -> signed Ubuntu kernel.
# The signed CD build of GRUB finds the disc by its /.disk/info file.
mkdir -p "$I/.disk" "$I/EFI/BOOT"
echo "Hardix Server ($LABEL)" > "$I/.disk/info"
cp -L "$R/usr/lib/shim/shimx64.efi.signed.latest" "$I/EFI/BOOT/BOOTX64.EFI"
cp "$R/usr/lib/grub/x86_64-efi-signed/gcdx64.efi.signed" "$I/EFI/BOOT/grubx64.efi"
cp "$R/usr/lib/shim/mmx64.efi" "$I/EFI/BOOT/mmx64.efi"
ESP=$OUT/efi.img
mkfs.vfat -C "$ESP" 10240 >/dev/null
mmd -i "$ESP" ::/EFI ::/EFI/BOOT
mcopy -i "$ESP" "$I"/EFI/BOOT/* ::/EFI/BOOT/
xorriso -as mkisofs -r -J -volid "$VOLID" -o "$OUT/$ISO" \
  -append_partition 2 0xef "$ESP" -appended_part_as_gpt \
  -e --interval:appended_partition_2:all:: -no-emul-boot "$I"
rm -f "$ESP"
rm -rf "$I"
echo "Built $OUT/$ISO"
