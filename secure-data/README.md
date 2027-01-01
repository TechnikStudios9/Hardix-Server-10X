# Hardix Secure Data (first version, not yet part of the ISO)

Ping, respond, read the SD packet, connection done. Everything travels over TLS with a shared password.

- **Rejected and quarantined:** wrong password, unsafe file name, contents that don't match their description,
  and programs or scripts. Quarantined data is never run. This is not a virus scanner.
- **Damaged or lost pieces:** asked for again, then fetched from nearby computers listed with `--peer`.
  Every piece is checked against its fingerprint, so a bad copy can't be slipped in. Nearby computers must use
  the same password and certificate.

```
openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj /CN=hardix -keyout key.pem -out cert.pem
export SD_PASSWORD='choose-a-long-password'
python3 sd.py serve --cert cert.pem --key key.pem              # on the server
python3 sd.py send --cert cert.pem SERVER:7410 notes.txt       # on the other computer (copy cert.pem to it)
```

The server firewall must allow TCP port 7410. Test with `python3 test_sd.py`.
