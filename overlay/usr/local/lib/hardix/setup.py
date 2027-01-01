#!/usr/bin/python3
"""Hardix Setup: the graphical installer shown when booting the ISO."""
import grp, json, os, pwd, re, subprocess, tempfile, threading
import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk, Gdk, GLib

HERE = '/usr/local/lib/hardix'
KEYBOARDS = [('us', 'US'), ('gb', 'United Kingdom'), ('de', 'German'), ('fr', 'French'),
             ('es', 'Spanish'), ('latam', 'Latin American'), ('it', 'Italian'),
             ('pt', 'Portuguese'), ('br', 'Brazilian'), ('se', 'Swedish')]
EDITIONS = [('10', 'Hardix Server 10', 'Command line only. File, web and print server.'),
            ('10S', 'Hardix Server 10S', 'Desktop, always on. Everything in 10, plus DNS, DHCP,\nremote desktop, web management and update cache.'),
            ('10X', 'Hardix Server 10X', 'Desktop you can detach. Everything in 10S, plus\nActive Directory and virtual machines.')]
LICENSE = """Hardix Server is assembled from free and open-source software, most of it from
Ubuntu 26.04 LTS. Each component is covered by its own license, such as the GNU GPL,
LGPL, MIT, BSD or Apache license. After installation, the full text for every package is
in /usr/share/doc/<package>/copyright.

No product key or activation is needed.

Hardix Server is provided as is, without warranty of any kind, to the extent the
law allows. It is an independent project and is not endorsed or supported by Canonical.

Back up anything important before you continue. Installing erases the whole disk
that you choose."""
CSS = b"""
window { background: linear-gradient(135deg, #0b1026, #1b4b72); }
.card { background: #f7f8fa; border-radius: 6px; color: #15202b; }
.card label { color: #15202b; }
.title { font-size: 22px; color: #1b4b72; }
.brand { font-size: 30px; font-weight: bold; color: #1b4b72; }
.error, .card label.error { color: #b3261e; }
button.primary { background: #1b4b72; border-color: #1b4b72; }
button.primary label { color: white; }
button.big { padding: 14px 48px; font-size: 18px; }
"""


def log(msg):
    """Page changes go to the serial console so test.py can follow along."""
    try:
        with open('/dev/ttyS0', 'w') as f:
            f.write('HARDIX-SETUP %s\r\n' % msg)
    except OSError:
        pass


def lsblk():
    out = subprocess.check_output(['lsblk', '-J', '-b', '-o', 'PATH,TYPE,SIZE,MODEL,RO'])
    return json.loads(out)['blockdevices']


def candidate_disks():
    """Writable disks of at least 8 GB, never the one Setup was started from."""
    live = subprocess.run(['findmnt', '-no', 'SOURCE', '/run/live/medium'],
                          capture_output=True, text=True).stdout.strip()
    skip = {live}
    if live:
        parent = subprocess.run(['lsblk', '-no', 'PKNAME', live],
                                capture_output=True, text=True).stdout.split()
        skip.update('/dev/' + p for p in parent)
    return [d for d in lsblk() if d['type'] == 'disk' and not d['ro']
            and d['size'] >= 8 * 10**9 and d['path'] not in skip]


def label(text, css=None, wrap=True):
    w = Gtk.Label(label=text, xalign=0)
    w.set_line_wrap(wrap)
    w.set_max_width_chars(70)
    if css:
        w.get_style_context().add_class(css)
    return w


class Setup(Gtk.Window):
    def __init__(self):
        super().__init__(title='Hardix Setup')
        self.answers = {}
        css = Gtk.CssProvider()
        css.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, 600)
        self.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.card.get_style_context().add_class('card')
        self.card.set_size_request(720, 500)
        self.card.set_halign(Gtk.Align.CENTER)
        self.card.set_valign(Gtk.Align.CENTER)
        self.add(self.card)
        self.connect('delete-event', lambda *a: True)
        self.fullscreen()
        self.page_language()
        GLib.timeout_add_seconds(1, self.take_focus)

    def take_focus(self):
        # Setup may appear before the window manager is ready, leaving the keyboard unfocused.
        if not self.is_active() and self.get_window():
            self.present()
            self.get_window().focus(Gdk.CURRENT_TIME)
        return True
    # ---- layout helpers
    def page(self, name, title, widgets, buttons=()):
        for child in self.card.get_children():
            self.card.remove(child)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=28)
        if title:
            body.pack_start(label(title, 'title'), False, False, 0)
        for w in widgets:
            body.pack_start(w, False, False, 0)
        self.error = label('', 'error')
        body.pack_start(self.error, False, False, 0)
        row = Gtk.Box(spacing=8)
        for text, action, primary in reversed(buttons):
            b = Gtk.Button.new_with_mnemonic(text)
            b.connect('clicked', lambda _b, a=action: a())
            if primary:
                b.get_style_context().add_class('primary')
            row.pack_end(b, False, False, 0)
        body.pack_end(row, False, False, 0)
        self.card.pack_start(body, True, True, 0)
        self.show_all()
        log(name)

    def combo(self, items, active):
        c = Gtk.ComboBoxText()
        for key, text in items:
            c.append(key, text)
        c.set_active_id(active)
        return c

    def form(self, rows):
        g = Gtk.Grid(row_spacing=10, column_spacing=16)
        for i, (text, widget) in enumerate(rows):
            m = Gtk.Label.new_with_mnemonic(text)
            m.set_xalign(0)
            m.set_mnemonic_widget(widget)
            widget.set_hexpand(True)
            g.attach(m, 0, i, 1, 1)
            g.attach(widget, 1, i, 1, 1)
        return g

    # ---- pages, in order
    def page_language(self):
        zones = ['UTC']
        with open('/usr/share/zoneinfo/zone1970.tab') as f:
            zones += sorted(l.split('\t')[2].strip() for l in f if not l.startswith('#'))
        lang = self.combo([('en', 'English')], 'en')
        zone = self.combo([(z, z) for z in zones], self.answers.get('timezone', 'UTC'))
        kb = self.combo(KEYBOARDS, self.answers.get('keyboard', 'us'))

        def next_():
            self.answers.update(timezone=zone.get_active_id(), keyboard=kb.get_active_id())
            subprocess.run(['setxkbmap', self.answers['keyboard']])
            self.page_install_now()
        self.page('language', 'Hardix Setup', [
            label('Hardix Server', 'brand'),
            self.form([('_Language:', lang), ('_Time zone:', zone), ('_Keyboard layout:', kb)]),
        ], [('_Next', next_, True)])
        zone.grab_focus()

    def page_install_now(self):
        b = Gtk.Button.new_with_mnemonic('_Install now')
        b.set_halign(Gtk.Align.CENTER)
        b.set_margin_top(100)
        for c in ('primary', 'big'):
            b.get_style_context().add_class(c)
        b.connect('clicked', lambda *_: self.page_edition())
        brand = label('Hardix Server', 'brand')
        brand.set_halign(Gtk.Align.CENTER)
        brand.set_margin_top(60)
        self.page('install-now', None, [brand, b], [('_Back', self.page_language, False)])
        b.grab_focus()

    def page_edition(self):
        store = Gtk.ListBox()
        for _, name, what in EDITIONS:
            row = label('%s  (free)\n%s' % (name, what))
            for side in ('top', 'bottom', 'start'):
                getattr(row, 'set_margin_' + side)(10)
            store.add(row)
        keys = [e[0] for e in EDITIONS]
        chosen = store.get_row_at_index(keys.index(self.answers.get('edition', '10X')))
        store.select_row(chosen)

        def next_():
            row = store.get_selected_row()
            if not row:
                self.error.set_text('Choose an edition to continue.')
                return
            self.answers['edition'] = keys[row.get_index()]
            self.page_license()
        self.page('edition', 'Which edition do you want to install?', [store],
                  [('_Back', self.page_install_now, False), ('_Next', next_, True)])
        chosen.grab_focus()

    def page_license(self):
        view = Gtk.ScrolledWindow()
        view.set_size_request(-1, 280)
        view.add(label(LICENSE, wrap=True))
        agree = Gtk.CheckButton.new_with_mnemonic('I _accept the license terms')

        def next_():
            if not agree.get_active():
                self.error.set_text('You need to accept the license terms to continue.')
                return
            self.page_disk()
        self.page('license', 'License terms', [view, agree],
                  [('_Back', self.page_edition, False), ('_Next', next_, True)])
        agree.grab_focus()

    def page_disk(self):
        disks = candidate_disks()
        store = Gtk.ListBox()
        for d in disks:
            text = '%s    %.1f GB    %s' % (d['path'], d['size'] / 1e9, d['model'] or 'Disk')
            row = label(text)
            row.set_margin_top(10)
            row.set_margin_bottom(10)
            row.set_margin_start(10)
            store.add(row)
        if disks:
            store.select_row(store.get_row_at_index(0))

        def next_():
            row = store.get_selected_row()
            if not row:
                self.error.set_text('Choose a disk to continue.')
                return
            self.answers['disk'] = disks[row.get_index()]['path']
            self.page_account()
        note = label('Setup uses the whole disk. Everything on it will be permanently erased.'
                     if disks else 'No suitable disk was found. You need one of at least 8 GB.')
        self.page('disk', 'Where do you want to install Hardix?', [note, store], [
            ('_Back', self.page_license, False), ('_Refresh', self.page_disk, False),
            ('_Next', next_, True)])
        if disks:
            store.get_selected_row().grab_focus()

    def page_account(self):
        host = Gtk.Entry(text=self.answers.get('hostname', 'hardix'))
        user = Gtk.Entry(text=self.answers.get('username', 'admin'))
        pw1 = Gtk.Entry(visibility=False)
        pw2 = Gtk.Entry(visibility=False)
        key = Gtk.Entry(text=self.answers.get('sshkey', ''), placeholder_text='ssh-ed25519 AAAA... (optional)')

        def next_():
            h, u, p, k = computer_name(host.get_text()), user_name(user.get_text()), pw1.get_text(), key.get_text().strip()
            taken = {x.pw_name for x in pwd.getpwall()} | {x.gr_name for x in grp.getgrall()}
            error = None
            if u in taken:
                error = 'That user name is reserved. Choose another.'
            elif len(p) < 8:
                error = 'The password needs at least 8 characters.'
            elif p != pw2.get_text():
                error = 'The passwords do not match.'
            elif k and not valid_key(k):
                error = 'That is not a valid SSH public key.'
            if error:
                self.error.set_text(error)
                return
            self.answers.update(hostname=h, username=u, password=p, sshkey=k)
            self.page_confirm()
        for e in (host, user, pw1, pw2, key):
            e.connect('activate', lambda *_: next_())
        self.page('account', 'Set up your account', [
            self.form([('_Computer name:', host), ('_User name:', user), ('_Password:', pw1),
                       ('Con_firm password:', pw2), ('_SSH public key:', key)]),
            label('Remote login over SSH only works with a key. Without one, sign in at this computer.'),
        ], [('_Back', self.page_disk, False), ('_Next', next_, True)])
        user.grab_focus()

    def page_confirm(self):
        back = self.page_account
        self.page('confirm', 'Ready to install', [
            label('All data on %s will be permanently erased.' % self.answers['disk'], 'error'),
            label('Edition: Hardix Server %(edition)s\nComputer name: %(hostname)s\nUser name: %(username)s\n'
                  'Time zone: %(timezone)s\nKeyboard: %(keyboard)s' % self.answers),
        ], [('_Back', back, False), ('_Erase disk and install', self.page_progress, True)])

    def page_progress(self):
        bar = Gtk.ProgressBar(show_text=True)
        status = label('Starting...')
        self.page('installing', 'Installing Hardix', [
            label('Your computer will need to restart when this finishes. Do not turn it off.'),
            status, bar])

        def work():
            with tempfile.TemporaryFile('w+') as errors:
                p = subprocess.Popen([HERE + '/install.py'], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=errors, text=True)
                p.stdin.write(json.dumps(self.answers))
                p.stdin.close()
                for line in p.stdout:
                    pct, _, msg = line.strip().partition(' ')
                    GLib.idle_add(bar.set_fraction, int(pct) / 100)
                    GLib.idle_add(status.set_text, msg)
                if p.wait():
                    errors.seek(0)
                    GLib.idle_add(self.page_failed, errors.read()[-900:])
                else:
                    GLib.idle_add(self.page_done)
        threading.Thread(target=work, daemon=True).start()

    def page_failed(self, detail):
        log('failed ' + detail.replace('\n', ' | '))
        self.page('failed-page', 'Installation failed', [
            label('The disk may be partly written. Details:'), label(detail)],
            [('_Start over', self.page_language, True)])

    def page_done(self):
        def restart():
            subprocess.run(['systemctl', 'reboot'])
        self.page('done', 'Hardix Server %s is installed' % self.answers['edition'], [
            label('Remove the installation media, then restart.')],
            [('_Restart now', restart, True)])


def computer_name(text):
    """Turn whatever was typed into a valid host name: 'My Server_1!' becomes 'my-server-1'."""
    name = re.sub(r'[^a-z0-9]+', '-', text.lower().replace("'", '')).strip('-')
    return name[:63].rstrip('-') or 'hardix'


def user_name(text):
    """Make what was typed into a valid login: 'Jane Doe' becomes 'janedoe'."""
    name = re.sub(r'[^a-z0-9_-]', '', text.lower())
    return re.sub(r'^[^a-z]+', '', name)[:32] or 'admin'


def valid_key(key):
    if not re.match(r'(ssh-|ecdsa-|sk-)', key):
        return False
    return subprocess.run(['ssh-keygen', '-l', '-f', '-'], input=key, text=True,
                          capture_output=True).returncode == 0


Setup()
Gtk.main()
