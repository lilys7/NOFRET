"""test setup: no api keys and no outbound network.

every test runs with api keys removed from the environment and with socket connections to
anything other than localhost blocked. a test that tries to reach a cloud api fails loudly.
"""

import os
import shutil
import socket
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile as sf

from app.core.config import Settings

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_real_connect = socket.socket.connect
_real_create_connection = socket.create_connection


class ExternalNetworkBlocked(RuntimeError):
    pass


def _host(address: Any) -> str | None:
    if isinstance(address, tuple) and address:
        return str(address[0])
    return None  # unix sockets


def _guarded_connect(self: socket.socket, address: Any) -> Any:
    host = _host(address)
    if host is not None and host not in _LOCAL_HOSTS:
        raise ExternalNetworkBlocked(f"test attempted external connection to {address}")
    return _real_connect(self, address)


def _guarded_create_connection(address: Any, *args: Any, **kwargs: Any) -> socket.socket:
    host = _host(address)
    if host is not None and host not in _LOCAL_HOSTS:
        raise ExternalNetworkBlocked(f"test attempted external connection to {address}")
    return _real_create_connection(address, *args, **kwargs)


@pytest.fixture(autouse=True)
def no_keys_no_network(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    if request.node.get_closest_marker("live"):
        yield
        return
    for key in list(os.environ):
        if key.endswith("_API_KEY") or key.startswith("OPENAI"):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setattr(socket.socket, "connect", _guarded_connect)
    monkeypatch.setattr(socket, "create_connection", _guarded_create_connection)
    yield


def make_settings(**overrides: Any) -> Settings:
    """settings that ignore the developer's .env file."""
    base: dict[str, Any] = {"_env_file": None, "app_env": "test"}
    base.update(overrides)
    return Settings(**base)


@pytest.fixture
def settings() -> Settings:
    return make_settings()


def guitar_tone(freq: float, seconds: float, sr: int) -> np.ndarray:
    """plucked-string-like tone: harmonics with exponential decay."""
    t = np.arange(int(seconds * sr)) / sr
    tone = sum((0.6**k) * np.sin(2 * np.pi * freq * (k + 1) * t) for k in range(5))
    return (tone * np.exp(-3.0 * t)).astype(np.float32)


def midi_hz(midi: int) -> float:
    return float(440.0 * 2 ** ((midi - 69) / 12))


@pytest.fixture
def tone_wav(tmp_path: Path) -> tuple[Path, list[int]]:
    """a short wav with known single notes: a2, d3, g3, b3 (open strings 5..2), 0.6s each."""
    sr = 22050
    pitches = [45, 50, 55, 59]
    audio = np.concatenate([guitar_tone(midi_hz(p), 0.6, sr) for p in pitches])
    audio = np.concatenate([np.zeros(sr // 4, dtype=np.float32), audio * 0.5])
    path = tmp_path / "tones.wav"
    sf.write(path, audio, sr)
    return path, pitches


def has_say() -> bool:
    return shutil.which("say") is not None and shutil.which("ffmpeg") is not None


def synth_speech(text: str, dst_wav: Path, sr: int = 22050) -> Path:
    """macos text-to-speech, converted to wav. used to create real spoken fixtures locally."""
    aiff = dst_wav.with_suffix(".aiff")
    subprocess.run(["say", "-o", str(aiff), text], check=True)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(aiff), "-ac", "1", "-ar", str(sr), str(dst_wav)],
        check=True,
    )
    return dst_wav
