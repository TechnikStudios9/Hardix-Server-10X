#!/usr/bin/python3
"""Hardix Secure Data: Ping -> Respond -> Read SD packet -> Connection is done.

  sd.py serve --dir DATA --cert cert.pem --key key.pem [--port 7410] [--peer HOST:PORT ...]
  sd.py send  --cert cert.pem HOST:PORT FILE

Both sides read the shared password from the SD_PASSWORD environment variable.
"""
import argparse, base64, hashlib, hmac, json, os, re, socket, socketserver, ssl, sys, time

PIECE = 64 * 1024
MAX_SIZE = 20 * 1024 * 1024
TRIES = 3
PROGRAM_STARTS = (b'\x7fELF', b'MZ', b'#!')   # Linux program, Windows program, script


def digest(data):
    return hashlib.sha256(data).hexdigest()


def put(f, **msg):
    f.write(json.dumps(msg).encode() + b'\n')
    f.flush()


def get(f):
    line = f.readline(PIECE * 2)
    if not line.endswith(b'\n'):
        raise ConnectionError('connection lost')
    return json.loads(line)


def connect(address, cert):
    host, port = address.rsplit(':', 1)
    ctx = ssl.create_default_context(cafile=cert)   # only this certificate is trusted
    ctx.check_hostname = False
    sock = ctx.wrap_socket(socket.create_connection((host, int(port)), timeout=20))
    return sock, sock.makefile('rwb')


def save(folder, name, data):
    os.makedirs(folder, mode=0o700, exist_ok=True)
    fd = os.open(os.path.join(folder, name), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'wb') as out:
        out.write(data)


class Handler(socketserver.StreamRequestHandler):
    def setup(self):
        self.request.settimeout(20)
        self.request = self.server.tls.wrap_socket(self.request, server_side=True)
        super().setup()

    def handle(self):
        try:
            self.converse()
        except (OSError, ValueError, KeyError, TypeError) as e:
            print('dropped connection:', e, file=sys.stderr, flush=True)

    def reply(self, **msg):
        put(self.wfile, **msg)

    def quarantine(self, reason, data=b''):
        folder = os.path.join(self.server.dir, 'quarantine')
        name = '%d-%s.quarantined' % (time.time_ns(), digest(data)[:12])
        if not os.path.isdir(folder) or len(os.listdir(folder)) < 200:   # cannot fill the disk forever
            save(folder, name, data)
            save(folder, name + '.reason', ('%s from %s\n' % (reason, self.client_address[0])).encode())
        self.reply(status='rejected', reason=reason)

    def allowed(self, msg):
        return hmac.compare_digest(str(msg.get('password', '')).encode(), self.server.password)

    def converse(self):
        if get(self.rfile).get('type') != 'ping':
            return
        self.reply(status='respond', name=socket.gethostname())
        msg = get(self.rfile)
        if not self.allowed(msg):
            return self.quarantine('wrong password')
        if msg['type'] == 'want':       # another Hardix computer is looking for a piece
            h = msg['hash']
            path = os.path.join(self.server.dir, 'pieces', h)
            if re.fullmatch('[0-9a-f]{64}', h) and os.path.exists(path):
                with open(path, 'rb') as f:
                    return self.reply(status='have', data=base64.b64encode(f.read()).decode())
            return self.reply(status='missing')
        self.receive(msg)

    def receive(self, m):
        name, size, hashes = m['name'], m['size'], m['pieces']
        if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9._ -]{0,99}', name):
            return self.quarantine('unsafe file name')
        if not 0 <= size <= MAX_SIZE or len(hashes) != (size + PIECE - 1) // PIECE \
                or not all(re.fullmatch('[0-9a-f]{64}', h) for h in hashes):
            return self.quarantine('bad packet description')
        store = os.path.join(self.server.dir, 'pieces')
        parts = []
        for i, h in enumerate(hashes):
            data = self.find_piece(store, i, h)
            if data is None:
                return self.reply(status='failed', reason='piece %d is lost everywhere' % i)
            parts.append(data)
        data = b''.join(parts)
        if len(data) != size or digest(data) != m['sha256']:
            return self.quarantine('contents do not match the description', data)
        if data.startswith(PROGRAM_STARTS):
            return self.quarantine('contains a program or script', data)
        for h, part in zip(hashes, parts):   # only accepted data is kept and shared
            save(store, h, part)
        save(os.path.join(self.server.dir, 'inbox'), name, data)
        self.reply(status='done')

    def find_piece(self, store, i, h):
        """Look here first, then ask the sender (with retries), then nearby computers."""
        path = os.path.join(store, h)
        if os.path.exists(path):
            with open(path, 'rb') as f:
                data = f.read()
            if digest(data) == h:
                return data
        for _ in range(TRIES):
            self.reply(status='send', piece=i)
            text = get(self.rfile).get('data')
            if text is None:
                break
            data = base64.b64decode(text)
            if digest(data) == h:
                return data
        for peer in self.server.peers:
            try:
                sock, f = connect(peer, self.server.cert)
                with sock:
                    put(f, type='ping')
                    get(f)
                    put(f, type='want', hash=h, password=self.server.password.decode())
                    text = get(f).get('data')
                if text is not None and digest(base64.b64decode(text)) == h:
                    return base64.b64decode(text)
            except (OSError, ValueError) as e:
                print('peer', peer, 'unavailable:', e, file=sys.stderr)
        return None


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


def send(address, cert, path, password):
    with open(path, 'rb') as f:
        data = f.read()
    parts = [data[i:i + PIECE] for i in range(0, len(data), PIECE)]
    sock, f = connect(address, cert)
    with sock:
        put(f, type='ping')
        print('ping ->', get(f)['name'], 'responded')
        put(f, type='packet', password=password, name=os.path.basename(path), size=len(data),
            sha256=digest(data), pieces=[digest(p) for p in parts])
        while True:
            r = get(f)
            if r['status'] != 'send':
                return r
            put(f, data=base64.b64encode(parts[r['piece']]).decode())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['serve', 'send'])
    ap.add_argument('args', nargs='*')
    ap.add_argument('--cert', required=True)
    ap.add_argument('--key')
    ap.add_argument('--dir', default='sd-data')
    ap.add_argument('--port', type=int, default=7410)
    ap.add_argument('--peer', action='append', default=[])
    a = ap.parse_args()
    password = os.environ.get('SD_PASSWORD', '')
    if len(password) < 8:
        sys.exit('Set SD_PASSWORD to at least 8 characters.')
    if a.mode == 'send':
        r = send(a.args[0], a.cert, a.args[1], password)
        print('connection is done' if r['status'] == 'done' else '%(status)s: %(reason)s' % r)
        sys.exit(r['status'] != 'done')
    server = Server(('', a.port), Handler)
    server.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.tls.load_cert_chain(a.cert, a.key)
    server.dir, server.peers, server.cert, server.password = a.dir, a.peer, a.cert, password.encode()
    server.serve_forever()


if __name__ == '__main__':
    main()
