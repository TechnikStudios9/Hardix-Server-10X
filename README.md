<p align="center">
  <img src="overlay/usr/share/backgrounds/hardix/wallpaper.svg" alt="Hardix Server 10X" width="100%">
</p>

<p align="center"><strong>A server system with a desktop, a guided setup and a Server Manager. Free, with no product key.</strong></p>

<p align="center">
  <a href="https://github.com/TechnikStudios9/Hardix-Server-10X/releases/latest/download/hardix-server-10x-english.iso"><strong>⬇ English ISO (smaller)</strong></a> ·
  <a href="https://github.com/TechnikStudios9/Hardix-Server-10X/releases/latest/download/hardix-server-10x-full.iso"><strong>⬇ Full ISO</strong></a> ·
  <a href="https://technikstudios9.github.io/Hardix-Server-10X/">Website</a> ·
  <a href="https://github.com/TechnikStudios9/Hardix-Server-10X/releases">All releases</a>
</p>

## Which download?
| | English ISO | Full ISO |
|---|---|---|
| Sound, TV tuner, webcam, Wi-Fi and Bluetooth drivers | Removed | Included |
| Other translations and manual pages | Removed | Included |
| Size | Smaller | Larger |

Setup's own screens are in English on both. The full ISO has the Wi-Fi and Bluetooth **drivers** only, not the
software or device firmware needed to connect, so use a wired (or virtual wired) network.

## Editions
All free, on both ISOs. Setup asks which one you want.

| Server role | 10 | 10S | 10X |
|---|:-:|:-:|:-:|
| File server | ✅ | ✅ | ✅ |
| Web server | ✅ | ✅ | ✅ |
| Print server | ✅ | ✅ | ✅ |
| DNS server | | ✅ | ✅ |
| DHCP server | | ✅ | ✅ |
| Remote desktop | | ✅ | ✅ |
| Web management | | ✅ | ✅ |
| Update cache | | ✅ | ✅ |
| Active Directory domain controller | | | ✅ |
| Virtual machines | | | ✅ |

## Screenshots
![Hardix Setup screens](docs/setup.png)

## Install
1. Boot `hardix-server-10x-english.iso` (virtual machine: attach it as a CD, enable UEFI/EFI, 2 GB RAM or more, disk 8 GB or more).
2. Follow Setup: language, time zone, keyboard, license, disk, account. No product key.
3. Restart and remove the ISO.

**Setup erases the whole disk you choose.** It cannot keep other operating systems or partitions.

## Build the ISO yourself (as root, on Ubuntu or Debian)
    apt install debootstrap ubuntu-keyring squashfs-tools xorriso mtools grub-efi-amd64-bin grub-common
    ./build.sh                    # writes out/hardix-server-10x-english.iso
    KERNEL=generic ./build.sh     # more hardware drivers, for physical computers (untested; same removals apply)

## Test
    apt install qemu-system-x86 qemu-utils ovmf openssh-client
    ./test.py                     # installs to a blank virtual disk and checks the result

## Installed system
- Your account has `sudo`; root is locked.
- SSH accepts keys only. Paste a public key during Setup, or add one later.
- Firewall drops inbound traffic except SSH and ICMP. Automatic security updates. DHCP on wired networks.
- No web browser.

## Server roles
Open **Server Manager** on the desktop, or use `sudo hardix-role add ROLE`. Adding a role downloads it, so the server needs internet access.

| Role | ROLE | What you get |
|---|---|---|
| File Server | files | Windows file sharing (SMB) for members of the `fileshare` group |
| Web Server | web | nginx, pages in /var/www/html (no HTTPS certificate set up) |
| DNS Server | dns | BIND with your own zone; add records in /etc/bind/db.<domain>, then raise its serial number |
| DHCP Server | dhcp | Kea. The chosen interface needs a fixed address first |
| Domain Controller | domain | Samba Active Directory, functional level 2008 R2. Give the server a fixed address first |
| Virtual Machines | vm | KVM/libvirt with virt-manager, NAT network |
| Remote Desktop | rdp | Connect with any RDP client; don't be logged in at the console as the same user |
| Print Server | print | CUPS on port 631 (add printers there) |
| Web Management | webadmin | Cockpit at https://SERVER:9090 |
| Update Cache | updates | apt-cacher-ng on port 3142, for Linux machines only |

Some roles can't share a server: domain with files or dns, and dhcp with vm. A domain controller can't be removed.
DNS forwarding does not validate DNSSEC, so it works behind routers that strip it.
Not provided: Group Policy editing on the server, Exchange, SharePoint, failover clustering, Windows software.

## Limits
- English only. UEFI with Secure Boot on or off; legacy BIOS is not supported.
- A manual opens at first login and covers connecting Windows XP to 11 and Mac OS X 10.1 or later.
- File sharing for Windows XP and old Macs is off unless you allow it when adding File Server (it uses the weak SMB1 protocol).
- Hardix Server 10 is command line only, 10S always runs the desktop, and 10X can detach it
  (`sudo hardix-gui off`) and attach it again (`sudo hardix-gui on`).
- Protection: firewall (incoming blocked except SSH and ping), key-only SSH with no root login, automatic security
  updates, AppArmor, fail2ban (blocks repeated failed SSH logins), an audit log and hardened kernel settings.
- The English ISO has no Wi-Fi, Bluetooth, sound, TV tuner or webcam drivers. Networking is wired (or a virtual wired adapter).
- The downloaded ISO uses the Ubuntu `virtual` kernel, meant for virtual machines.
- Tested in QEMU only.
