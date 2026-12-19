"""First-use provisioning over a physically trusted USB cable."""

import argparse
import datetime as dt
import ipaddress
import json
import os
import secrets
import subprocess
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

STATE = Path(__file__).resolve().parents[1] / ".state"


def cert(path, name, ips):
    key = ec.generate_private_key(ec.SECP256R1())
    path.mkdir(exist_ok=True, parents=True, mode=0o700)
    identity = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, name)])
    today = dt.datetime.now(dt.UTC)
    builder = (
        x509.CertificateBuilder()
        .subject_name(identity)
        .issuer_name(identity)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(today - dt.timedelta(days=1))
        .not_valid_after(today + dt.timedelta(days=365))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(i)) for i in ips]),
            False,
        )
    )
    signed = builder.sign(key, hashes.SHA256())
    (path / "private.pem").write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    (path / "cert.pem").write_bytes(signed.public_bytes(serialization.Encoding.PEM))
    return signed.fingerprint(hashes.SHA256()).hex()


def adb(serial, *args, quiet=False):
    return subprocess.check_output(
        ["adb", "-s", serial, *args], stderr=subprocess.DEVNULL if quiet else None
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--serial", required=True)
    parser.add_argument("--lan", help="IPv4 address of the PC")
    parser.add_argument("--board-ip", help="Use Ethernet/WLAN instead of USB after pairing")
    parser.add_argument("--replace", action="store_true", help="Rotate existing device credentials")
    options = parser.parse_args()
    os.umask(0o077)
    serial = options.serial
    model = adb(serial, "shell", "cat /proc/device-tree/model")
    if b"DongshanPi K230 LPDDR4" not in model:
        raise SystemExit("Unexpected board")
    if b"doorbell-ready" not in adb(
        serial, "shell", "test -x /etc/init.d/S41doorbell-usb && echo doorbell-ready"
    ):
        raise SystemExit("Install the doorbell image before pairing.")
    if (
        b"present"
        in adb(serial, "shell", "if test -f /etc/doorbell/config.json; then echo present; fi")
        and not options.replace
    ):
        raise SystemExit("Already paired. Use --replace to rotate.")
    ips = ["127.0.0.1"]
    if options.lan:
        ips.append(str(ipaddress.IPv4Address(options.lan)))
    board = str(ipaddress.IPv4Address(options.board_ip or "192.168.230.1"))
    edge = STATE / "edge"
    pin = cert(edge, "K230", [board])
    password = secrets.token_urlsafe(32)
    (edge / "config.json").write_text(
        json.dumps({"bind": "0.0.0.0" if options.board_ip else board, "secret": password})
    )
    print("Web certificate SHA-256", cert(STATE, "Doorbell", ips))
    if not (STATE / "admin.txt").exists():
        (STATE / "admin.txt").write_text(secrets.token_urlsafe(18))
    adb(serial, "shell", "mkdir -p /etc/doorbell && chmod 700 /etc/doorbell")
    for name in ["private.pem", "cert.pem", "config.json"]:
        adb(serial, "push", str(edge / name), "/etc/doorbell/" + name, quiet=True)
    result = adb(
        serial,
        "shell",
        "test -x /etc/init.d/S41doorbell-usb && chmod 600 /etc/doorbell/* && "
        "rm -f /etc/doorbell/debug && sync && echo paired",
    )
    if b"paired" not in result:
        raise SystemExit("Doorbell firmware missing or configuration not written")
    cfg = {
        "host": ips,
        "endpoint": "https://" + board + ":18785",
        "fingerprint": pin,
        "secret": password,
    }
    (STATE / "gateway.json").write_text(json.dumps(cfg, indent=2))
    print("Admin password file:", STATE / "admin.txt")
    for ip in ips:
        print("https://" + ip + ":8443")
    print("Rebooting into USB Ethernet. ADB will disconnect.")
    subprocess.run(["adb", "-s", serial, "shell", "reboot"], timeout=30, check=False)


if __name__ == "__main__":
    main()
