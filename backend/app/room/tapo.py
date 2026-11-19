"""The Tapo C200 on the local network: finding it, its stream address, and keeping credentials out of logs."""
from __future__ import annotations

import ipaddress
import re
import socket
import ssl
from typing import Callable, Iterable
from urllib.parse import quote

TAPO_CERT = "TPRI-DEVICE"
STREAMS = {"low": "stream2", "high": "stream1"}  # stream2 is 640x360: plenty for detectors, light on the CPU


def check_host(host: str) -> str:
    """The camera must be on the local network: a private IPv4 address, nothing else."""
    try:
        address = ipaddress.IPv4Address((host or "").strip())
    except ValueError as exc:
        raise ValueError("Give the camera's local IP address, such as 192.168.1.13.") from exc
    if not (address.is_private or address.is_loopback):
        raise ValueError("That address is not on your local network. JARVIS only talks to the camera locally.")
    return str(address)


def stream_url(host: str, username: str, password: str, quality: str = "low") -> str:
    return f"rtsp://{quote(username, safe='')}:{quote(password, safe='')}@{check_host(host)}:554/{STREAMS.get(quality, 'stream2')}"


def redact(text: str) -> str:
    """Hide credentials inside any rtsp:// address before it reaches a log or an error message."""
    return re.sub(r"(rtsp://)[^@/\s]+@", r"\1***@", str(text))


def password_warning(password: str) -> str | None:
    if re.fullmatch(r"[A-Za-z0-9]+", password or ""):
        return None
    return "Tapo cameras are known to reject some symbols in Camera Account passwords. If it fails, use only letters and numbers."


def _certificate_name(host: str) -> str | None:
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    try:
        with socket.create_connection((host, 443), timeout=1.0) as raw, context.wrap_socket(raw) as tls:
            der = tls.getpeercert(binary_form=True)
    except OSError:
        return None
    from cryptography import x509

    return x509.load_der_x509_certificate(der).subject.rfc4514_string()


def _open_ports(host: str) -> set[int]:
    found = set()
    for port in (554, 2020):
        with socket.socket() as probe:
            probe.settimeout(0.8)
            if probe.connect_ex((host, port)) == 0:
                found.add(port)
    return found


def find_cameras(hosts: Iterable[str], probe: Callable[[str], str | None] = _certificate_name,
                 ports: Callable[[str], set[int]] = _open_ports) -> list[dict]:
    """Tapo devices among `hosts`, and whether their video and control ports are open yet."""
    found = []
    for host in hosts:
        name = probe(host)
        if name and TAPO_CERT in name:
            found.append({"host": host, "ready": {554, 2020} <= ports(host)})
    return found


def local_hosts() -> list[str]:
    """Every address on this PC's /24, for a local search."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        try:
            udp.connect(("192.168.0.1", 9))  # no packet is sent; this only picks the local interface
            own = udp.getsockname()[0]
        except OSError:
            return []
    address = ipaddress.IPv4Address(own)
    if not address.is_private:
        return []
    network = ipaddress.IPv4Network(own + "/24", strict=False)
    return [str(host) for host in network.hosts() if str(host) != own]


def search(hosts: list[str] | None = None) -> list[dict]:
    """Look for Tapo cameras on the local network, quickly and in parallel."""
    from concurrent.futures import ThreadPoolExecutor

    candidates = hosts if hosts is not None else local_hosts()

    def one(host: str) -> list[dict]:
        with socket.socket() as probe:
            probe.settimeout(0.5)
            if probe.connect_ex((host, 443)) != 0:
                return []
        return find_cameras([host])

    with ThreadPoolExecutor(48) as pool:
        return [camera for result in pool.map(one, candidates) for camera in result]
