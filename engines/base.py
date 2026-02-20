"""
TTS Engine base class and registry.
Each engine adapter exposes a uniform interface so the VoiceLab GUI
can swap between them seamlessly.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any


@dataclass
class VoiceInfo:
    """Metadata for a single voice offered by an engine."""
    id: str
    name: str
    language: str = "en"
    gender: str = "unknown"   # "male" | "female" | "unknown"
    extra: Dict[str, Any] = field(default_factory=dict)


@dataclass
class EngineParam:
    """Describes one tweakable parameter an engine exposes."""
    key: str             # internal key
    label: str           # human-readable label
    kind: str            # "int" | "float" | "bool" | "choice"
    default: Any = None
    min_val: Any = None
    max_val: Any = None
    step: Any = None
    choices: List[str] = field(default_factory=list)


class TTSEngine(ABC):
    """Abstract base for every TTS back-end."""

    name: str = "base"

    # ------------------------------------------------------------------
    @abstractmethod
    def get_voices(self) -> List[VoiceInfo]:
        """Return available voices."""

    @abstractmethod
    def get_params(self) -> List[EngineParam]:
        """Return the list of tweakable parameters."""

    @abstractmethod
    def speak(self, text: str, voice: VoiceInfo, params: Dict[str, Any]) -> None:
        """Speak *text* with the given voice and parameter values."""

    @abstractmethod
    def speak_to_file(self, text: str, voice: VoiceInfo, params: Dict[str, Any], path: str) -> None:
        """Render speech to a WAV/MP3 file."""

    # convenience -------------------------------------------------------
    def default_params(self) -> Dict[str, Any]:
        return {p.key: p.default for p in self.get_params()}
