"""Refuse addresses that point at this machine or the private network.

Used for anything the owner adds by URL, such as a public camera, so a link
cannot be turned into a way to reach the router, Ollama, or JARVIS itself.
"""
from __future__ import annotations

import ipaddress
import socket


class Refused(Exception):
    pass


def _resolve(host: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError) as exc:
        raise Refused(f"{host} does not resolve") from exc
    return sorted({info[4][0] for info in infos})


def _public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def public_only(host: str, resolver=_resolve) -> list[str]:
    """Return the host's addresses if every one of them is public. Otherwise raise Refused."""
    name = host.strip().strip("[]").lower()
    if not name or name == "localhost" or name.endswith(".localhost") or name.endswith(".local"):
        raise Refused(f"{host} is not a public address")
    try:
        addresses = [str(ipaddress.ip_address(name))]
    except ValueError:
        addresses = resolver(name)
    if not addresses:
        raise Refused(f"{host} does not resolve")
    for address in addresses:
        if not _public(address):
            raise Refused(f"{host} points at a private or local address")
    return addresses
