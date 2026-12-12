"""Abstract interfaces for AMICOR voice providers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class TTSProvider(ABC):
    provider_id: str

    @abstractmethod
    def status(self) -> dict[str, Any]:
        ...

    @abstractmethod
    def synthesize(self, *, text: str, **kwargs: Any) -> dict[str, Any]:
        """Return audio bytes/path metadata. Must not spend when gated off."""
        ...


class STTProvider(ABC):
    provider_id: str

    @abstractmethod
    def status(self) -> dict[str, Any]:
        ...

    @abstractmethod
    def transcribe(self, *, audio_path: str, **kwargs: Any) -> dict[str, Any]:
        ...


class STSSessionFactory(ABC):
    provider_id: str

    @abstractmethod
    def status(self) -> dict[str, Any]:
        ...

    @abstractmethod
    def create_ephemeral_client_secret(self) -> dict[str, Any]:
        """Short-lived browser credential. Server holds long-lived key."""
        ...
