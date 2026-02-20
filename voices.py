"""
VoiceLab API – Speak using bookmarked voice presets.

Available Voices
----------------
SAPI5 (Offline, Windows):
    - "Narrator (Calm)"      : Clear storytelling, slight reverb
    - "Old Wizard"           : Deep, slow, mystical reverb
    - "News Anchor"          : Professional, crisp, fast
    - "Friendly Assistant"   : Warm female, slightly higher pitch
    - "Robot"                : Filtered, mechanical sound
    - "Spooky Ghost"         : Low pitch, heavy reverb, eerie
    - "Excited Child"        : Fast, high pitch, energetic
    - "Documentary Voice"    : Deep, authoritative, cinematic
    - "Phone Call"           : Telephone bandpass filter effect
    - "Meditation Guide"     : Very slow, soft, calming
    - "Young Girl"           : High pitch, fast, youthful
    - "Old Woman"            : Low pitch, slow, elderly

Google TTS (Online, high quality):
    - "British Narrator"     : UK accent
    - "Australian Mate"      : Australian accent
    - "Indian Tech Support"  : Indian accent + phone filter
    - "Slow Teacher"         : Slow mode for learning
    - "Deep Villain"         : Low pitch, reverb, menacing

Usage
-----
    from voices import speak, list_voices, get_voice, get_voices

    # List available voice names
    print(list_voices())
    # ['Narrator (Calm)', 'Old Wizard', 'Young Girl', ...]

    # Get detailed voice info
    for v in get_voices():
        print(f"{v['name']}: {v['engine']}")

    # Speak with a named voice
    speak("Old Wizard", "You shall not pass!")

    # Get a reusable voice function
    narrator = get_voice("Narrator (Calm)")
    narrator("Once upon a time...")
    narrator("The end.")

    # Speak async in background thread
    speak("Young Girl", "Hello world!", blocking=False)

    # Save to file
    from voices import speak_to_file
    speak_to_file("Old Woman", "Hello dear.", "greeting.wav")

    # Edit and save a bookmark
    from voices import get_bookmark, save_bookmark
    bm = get_bookmark("Young Girl")
    bm.params["rate"] = 130  # slow down
    save_bookmark(bm)
"""

from __future__ import annotations

import os
import threading
import tempfile
from typing import Callable, Dict, List, Optional, Any

# ── Load engines ──────────────────────────────────────────────────
from engines.engine_pyttsx3 import Pyttsx3Engine, PYDUB_AVAILABLE, PYGAME_AVAILABLE

try:
    from engines.engine_gtts import GTTSEngine, GTTS_AVAILABLE
except ImportError:
    GTTS_AVAILABLE = False
    GTTSEngine = None

from bookmarks import load_bookmarks, Bookmark, update_bookmark as _update_bookmark


# ── Engine registry ───────────────────────────────────────────────

_ENGINES: Dict[str, Any] = {}


def _get_engine(name: str):
    """Lazily create engine instances."""
    if name not in _ENGINES:
        if "pyttsx3" in name:
            _ENGINES[name] = Pyttsx3Engine()
        elif "gtts" in name.lower() and GTTS_AVAILABLE:
            _ENGINES[name] = GTTSEngine()
        else:
            raise ValueError(f"Unknown engine: {name}")
    return _ENGINES[name]


# ── Public API ────────────────────────────────────────────────────

def list_voices() -> List[str]:
    """
    Return a list of all bookmarked voice names.

    Returns:
        List of voice name strings.

    Example:
        >>> list_voices()
        ['Narrator (Calm)', 'Old Wizard', 'Young Girl', 'Old Woman', ...]
    """
    return [bm.label for bm in load_bookmarks()]


def get_voices() -> List[Dict[str, Any]]:
    """
    Get detailed information for all bookmarked voices.

    Returns:
        List of dicts with keys: name, engine, voice, params, description

    Example:
        >>> for v in get_voices():
        ...     print(f"{v['name']}: {v['engine']}")
        Narrator (Calm): pyttsx3 (SAPI5)
        Old Wizard: pyttsx3 (SAPI5)
        ...

    Available voices:
        SAPI5 (Offline):
            - Narrator (Calm)      - Clear storytelling, slight reverb
            - Old Wizard           - Deep, slow, mystical reverb
            - News Anchor          - Professional, crisp, fast
            - Friendly Assistant   - Warm female, slightly higher pitch
            - Robot                - Filtered, mechanical sound
            - Spooky Ghost         - Low pitch, heavy reverb, eerie
            - Excited Child        - Fast, high pitch, energetic
            - Documentary Voice    - Deep, authoritative, cinematic
            - Phone Call           - Telephone bandpass filter
            - Meditation Guide     - Very slow, soft, calming
            - Young Girl           - High pitch, fast, youthful
            - Old Woman            - Low pitch, slow, elderly

        Google TTS (Online):
            - British Narrator     - UK accent
            - Australian Mate      - Australian accent
            - Indian Tech Support  - Indian accent + phone filter
            - Slow Teacher         - Slow mode for learning
            - Deep Villain         - Low pitch, reverb, menacing
    """
    voices = []
    for bm in load_bookmarks():
        voices.append({
            "name": bm.label,
            "engine": bm.engine_name,
            "voice": bm.voice_name,
            "params": bm.params,
        })
    return voices


def get_bookmark(name: str) -> Optional[Bookmark]:
    """Get a bookmark by name (case-insensitive)."""
    name_lower = name.lower()
    for bm in load_bookmarks():
        if bm.label.lower() == name_lower:
            return bm
    return None


def save_bookmark(bookmark: Bookmark) -> None:
    """
    Save or update a bookmark.

    If a bookmark with the same label exists, it is updated.
    Otherwise, a new bookmark is created.

    Args:
        bookmark: The Bookmark object to save.

    Example:
        >>> bm = get_bookmark("Young Girl")
        >>> bm.params["rate"] = 130
        >>> save_bookmark(bm)
    """
    _update_bookmark(bookmark)


def speak(
    voice_name: str,
    text: str,
    *,
    blocking: bool = True,
    param_overrides: Optional[Dict[str, Any]] = None,
) -> Optional[threading.Thread]:
    """
    Speak text using a bookmarked voice preset.

    Args:
        voice_name: Name of the bookmarked voice (case-insensitive)
        text: The text to speak
        blocking: If False, runs in background thread and returns the Thread
        param_overrides: Optional dict to override bookmark params (e.g. rate, volume, pitch_shift)

    Returns:
        None if blocking, otherwise the background Thread

    Raises:
        ValueError: If voice_name not found in bookmarks
    """
    bm = get_bookmark(voice_name)
    if bm is None:
        available = list_voices()
        raise ValueError(f"Voice '{voice_name}' not found. Available: {available}")

    engine = _get_engine(bm.engine_name)

    # Build VoiceInfo
    voices = engine.get_voices()
    voice = next((v for v in voices if v.id == bm.voice_id), None)
    if voice is None:
        # Fallback to first voice
        voice = voices[0] if voices else None
    if voice is None:
        raise RuntimeError(f"No voices available for engine {bm.engine_name}")

    # Merge params with overrides
    params = dict(bm.params)
    if param_overrides:
        params.update(param_overrides)

    def _do_speak():
        engine.speak(text, voice, params)

    if blocking:
        _do_speak()
        return None
    else:
        t = threading.Thread(target=_do_speak, daemon=True)
        t.start()
        return t


def speak_to_file(
    voice_name: str,
    text: str,
    path: str,
    param_overrides: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Render speech to an audio file using a bookmarked voice preset.

    Args:
        voice_name: Name of the bookmarked voice (case-insensitive)
        text: The text to speak
        path: Output file path (.wav or .mp3)
        param_overrides: Optional dict to override bookmark params (e.g. rate, volume, pitch_shift)

    Returns:
        The absolute path to the saved file

    Raises:
        ValueError: If voice_name not found in bookmarks
    """
    bm = get_bookmark(voice_name)
    if bm is None:
        available = list_voices()
        raise ValueError(f"Voice '{voice_name}' not found. Available: {available}")

    engine = _get_engine(bm.engine_name)

    voices = engine.get_voices()
    voice = next((v for v in voices if v.id == bm.voice_id), None)
    if voice is None:
        voice = voices[0] if voices else None
    if voice is None:
        raise RuntimeError(f"No voices available for engine {bm.engine_name}")

    # Merge params with overrides
    params = dict(bm.params)
    if param_overrides:
        params.update(param_overrides)

    engine.speak_to_file(text, voice, params, path)
    return os.path.abspath(path)


def get_voice(voice_name: str) -> Callable[[str], None]:
    """
    Get a callable for a bookmarked voice.

    Args:
        voice_name: Name of the bookmarked voice

    Returns:
        A function that takes text and speaks it with that voice

    Example:
        wizard = get_voice("Old Wizard")
        wizard("Behold!")
    """
    # Validate voice exists
    bm = get_bookmark(voice_name)
    if bm is None:
        available = list_voices()
        raise ValueError(f"Voice '{voice_name}' not found. Available: {available}")

    def _speak(text: str) -> None:
        speak(voice_name, text, blocking=True)

    _speak.__doc__ = f"Speak using the '{voice_name}' voice preset."
    return _speak


# ── Quick test ────────────────────────────────────────────────────

if __name__ == "__main__":
    print("Available voices:")
    for v in list_voices():
        print(f"  - {v}")

    print("\nTesting 'Narrator (Calm)'...")
    speak("Narrator (Calm)", "Hello! This is a test of the VoiceLab API.")
