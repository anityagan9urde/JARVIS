"""A small ONVIF client for pan and tilt: just the calls the Tapo head needs.

Authentication is WS-UsernameToken with a password digest, so the password itself never crosses the network.
Every request goes through the outbound gateway, and only to the camera's local address.

A camera is locked unless it is made with locked=False. A locked camera refuses every command that
could turn it before anything is sent, so a fixed camera, such as one watching the front door, never moves.
"""
from __future__ import annotations

import base64
import hashlib
import os
import re
import time
from datetime import datetime, timezone
from xml.etree import ElementTree

import httpx

from .. import egress

PTZ = "http://www.onvif.org/ver20/ptz/wsdl"
MEDIA = "http://www.onvif.org/ver10/media/wsdl"
SCHEMA = "http://www.onvif.org/ver10/schema"
# Measured on the owner's C200: a relative move under this on any axis, or no move at all, is refused
# with InvalidArgVal. 0.010 was refused and 0.012 accepted.
MIN_STEP = 0.012


class CameraError(Exception):
    pass


class CameraLocked(CameraError):
    """A move was asked of a camera that is fixed in place. Nothing was sent to it."""

    def __init__(self):
        super().__init__("This camera is locked in place, so JARVIS will not move it.")


def _clamp(value: float) -> float:
    return round(max(-1.0, min(1.0, float(value))), 3)


class Camera:
    def __init__(self, host: str, username: str, password: str, port: int = 2020, timeout: float = 6.0, locked: bool = True):
        self.host, self.username, self.password, self.port, self.timeout = host, username, password, port, timeout
        self.locked = bool(locked)
        self._profile: str | None = None
        egress.allow(host)

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}/onvif/service"

    def _security(self) -> str:
        nonce = os.urandom(16)
        created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        digest = base64.b64encode(hashlib.sha1(nonce + created.encode() + self.password.encode()).digest()).decode()
        return (
            '<Security s:mustUnderstand="1" xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd">'
            f"<UsernameToken><Username>{self.username}</Username>"
            '<Password Type="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest">'
            f"{digest}</Password>"
            '<Nonce EncodingType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-soap-message-security-1.0#Base64Binary">'
            f"{base64.b64encode(nonce).decode()}</Nonce>"
            f'<Created xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd">{created}</Created>'
            "</UsernameToken></Security>"
        )

    def call(self, body: str) -> ElementTree.Element:
        envelope = ('<?xml version="1.0" encoding="UTF-8"?><s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope">'
                    f"<s:Header>{self._security()}</s:Header><s:Body>{body}</s:Body></s:Envelope>")
        try:
            with egress.sync_client(timeout=self.timeout) as client:
                response = client.post(self.url, content=envelope.encode(), headers={"Content-Type": "application/soap+xml; charset=utf-8"})
        except egress.EgressBlocked:
            raise
        except httpx.HTTPError as exc:
            raise CameraError(f"The camera at {self.host} did not answer on port {self.port}. Is the Camera Account set up?") from exc
        text = response.text
        if response.status_code >= 400:
            reason = " ".join(re.findall(r"<[^>]*Text[^>]*>([^<]+)<", text))
            codes = " ".join(re.findall(r"<[^>]*Value[^>]*>([^<]+)<", text))
            if response.status_code == 401 or "authori" in (reason + codes).lower():
                raise CameraError("The camera refused the Camera Account name or password.")
            if "InvalidArgVal" in codes:
                raise CameraError("The camera rejected the request as an invalid argument.")
            raise CameraError("The camera said: " + (reason or codes or f"HTTP {response.status_code}"))
        try:
            return ElementTree.fromstring(text)
        except ElementTree.ParseError as exc:
            raise CameraError("The camera sent an answer that is not ONVIF.") from exc

    def profile(self) -> str:
        if self._profile is None:
            root = self.call(f'<GetProfiles xmlns="{MEDIA}"/>')
            profiles = root.findall(".//{*}Profiles")
            if not profiles or not profiles[0].get("token"):
                raise CameraError("The camera has no video profile to steer.")
            self._profile = profiles[0].get("token")
        return self._profile

    def move(self, pan: float, tilt: float, seconds: float) -> None:
        """Turn at a speed from -1 to 1 for a short time, then stop. The stop is always sent."""
        self._refuse_if_locked()
        token = self.profile()
        self.call(f'<ContinuousMove xmlns="{PTZ}"><ProfileToken>{token}</ProfileToken><Velocity>'
                  f'<PanTilt x="{_clamp(pan)}" y="{_clamp(tilt)}" xmlns="{SCHEMA}"/></Velocity></ContinuousMove>')
        try:
            time.sleep(max(0.0, min(float(seconds), 3.0)))
        finally:
            self.stop()

    def _refuse_if_locked(self) -> None:
        if self.locked:
            raise CameraLocked()

    def stop(self) -> None:
        self._refuse_if_locked()
        self.call(f'<Stop xmlns="{PTZ}"><ProfileToken>{self.profile()}</ProfileToken><PanTilt>true</PanTilt><Zoom>false</Zoom></Stop>')

    def relative(self, pan: float, tilt: float) -> None:
        """Move by an amount. Axes smaller than the camera's step are dropped; nothing is sent if nothing is left."""
        self._refuse_if_locked()
        pan = 0.0 if abs(pan) < MIN_STEP else pan
        tilt = 0.0 if abs(tilt) < MIN_STEP else tilt
        if not pan and not tilt:
            return
        self.call(f'<RelativeMove xmlns="{PTZ}"><ProfileToken>{self.profile()}</ProfileToken><Translation>'
                  f'<PanTilt x="{_clamp(pan)}" y="{_clamp(tilt)}" xmlns="{SCHEMA}"/></Translation></RelativeMove>')

    def position(self) -> tuple[float, float] | None:
        """Where the head points, from -1 to 1 on each axis, or None if the camera does not say."""
        try:
            root = self.call(f'<GetStatus xmlns="{PTZ}"><ProfileToken>{self.profile()}</ProfileToken></GetStatus>')
        except CameraError:
            return None
        pan_tilt = root.find(".//{*}Position/{*}PanTilt")
        if pan_tilt is None:
            return None
        return float(pan_tilt.get("x", 0.0)), float(pan_tilt.get("y", 0.0))

    def go_to(self, target: tuple[float, float]) -> None:
        self._refuse_if_locked()
        here = self.position()
        if here is None:
            raise CameraError("The camera does not report where it points, so saved views cannot be used.")
        self.relative(target[0] - here[0], target[1] - here[1])
