"""
Google TTS (gTTS) adapter for VoiceLab.
Online, high-quality. Enhanced with accent TLDs and audio post-processing.
"""

from __future__ import annotations
import os, tempfile
from typing import Dict, List, Any

try:
    from gtts import gTTS
    GTTS_AVAILABLE = True
except ImportError:
    GTTS_AVAILABLE = False

# Optional audio processing
try:
    from pydub import AudioSegment
    from pydub.effects import normalize, low_pass_filter, high_pass_filter
    PYDUB_AVAILABLE = True
except ImportError:
    PYDUB_AVAILABLE = False

try:
    import pygame
    pygame.mixer.init()
    PYGAME_AVAILABLE = True
except Exception:
    PYGAME_AVAILABLE = False

from .base import TTSEngine, VoiceInfo, EngineParam


_GTTS_LANGS = {
    "en": "English",
    "en-au": "English (AU)",
    "en-uk": "English (UK)",
    "en-us": "English (US)",
    "en-in": "English (India)",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "it": "Italian",
    "pt": "Portuguese",
    "pt-br": "Portuguese (Brazil)",
    "ja": "Japanese",
    "ko": "Korean",
    "zh-CN": "Chinese (Simplified)",
    "zh-TW": "Chinese (Traditional)",
    "ru": "Russian",
    "ar": "Arabic",
    "hi": "Hindi",
    "nl": "Dutch",
    "pl": "Polish",
    "sv": "Swedish",
    "tr": "Turkish",
}

# TLD affects accent for English
_TLDS = [
    ("com", "US accent"),
    ("co.uk", "UK accent"),
    ("com.au", "Australian accent"),
    ("co.in", "Indian accent"),
    ("ca", "Canadian accent"),
    ("co.za", "South African accent"),
    ("ie", "Irish accent"),
    ("co.nz", "New Zealand accent"),
]


def _apply_effects(audio: "AudioSegment", params: Dict[str, Any]) -> "AudioSegment":
    """Apply post-processing effects to audio."""
    # Speed/tempo change
    speed = float(params.get("speed", 1.0))
    if speed != 1.0 and 0.5 <= speed <= 2.0:
        new_rate = int(audio.frame_rate * speed)
        audio = audio._spawn(audio.raw_data, overrides={"frame_rate": new_rate})
        audio = audio.set_frame_rate(44100)

    # Pitch shift (semitones)
    pitch_shift = int(params.get("pitch_shift", 0))
    if pitch_shift != 0:
        factor = 2 ** (pitch_shift / 12.0)
        new_rate = int(audio.frame_rate * factor)
        audio = audio._spawn(audio.raw_data, overrides={"frame_rate": new_rate})
        audio = audio.set_frame_rate(44100)
        
        # Auto-compensate for volume loss from pitch shifting
        # Shifting up loses ~1.5 dB per semitone, shifting down gains volume
        pitch_compensation_db = pitch_shift * 1.5
        audio = audio + pitch_compensation_db

    # Gain (boost/cut dB) - user's explicit gain adjustment
    gain = float(params.get("gain_db", 0))
    if gain != 0:
        audio = audio + gain

    # Low-pass filter
    lowpass = int(params.get("lowpass_hz", 0))
    if lowpass > 0:
        audio = low_pass_filter(audio, lowpass)

    # High-pass filter
    highpass = int(params.get("highpass_hz", 0))
    if highpass > 0:
        audio = high_pass_filter(audio, highpass)

    # Normalize - always apply final normalization to level output
    if params.get("normalize", False):
        audio = normalize(audio)

    # Reverb simulation (simple echo)
    reverb = float(params.get("reverb", 0))
    if reverb > 0:
        delay_ms = int(80 * reverb)
        decay = 0.3 * reverb
        echo = audio - (20 * (1 - decay))
        padded = AudioSegment.silent(duration=delay_ms) + echo
        if len(padded) > len(audio):
            padded = padded[:len(audio)]
        else:
            padded = padded + AudioSegment.silent(duration=len(audio) - len(padded))
        audio = audio.overlay(padded)

    return audio


def _play_audio_segment(audio: "AudioSegment"):
    """Play an AudioSegment using pygame."""
    if not PYGAME_AVAILABLE:
        raise RuntimeError("pygame not available for playback")
    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp.close()
    audio.export(tmp.name, format="wav")
    try:
        pygame.mixer.music.load(tmp.name)
        pygame.mixer.music.play()
        while pygame.mixer.music.get_busy():
            pygame.time.wait(50)
    finally:
        pygame.mixer.music.unload()
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


class GTTSEngine(TTSEngine):
    name = "gTTS (Google)"

    def get_voices(self) -> List[VoiceInfo]:
        if not GTTS_AVAILABLE:
            return []
        return [
            VoiceInfo(id=code, name=label, language=code)
            for code, label in _GTTS_LANGS.items()
        ]

    def get_params(self) -> List[EngineParam]:
        params = [
            # === gTTS native params ===
            EngineParam(key="slow", label="Slow mode", kind="bool", default=False),
            EngineParam(
                key="tld", label="Accent (TLD)", kind="choice", default="com",
                choices=[t[0] for t in _TLDS]
            ),
        ]

        # === Post-processing (requires pydub) ===
        if PYDUB_AVAILABLE:
            params.extend([
                EngineParam(key="speed",       label="Speed ×",       kind="float", default=1.0,  min_val=0.9, max_val=2.0,  step=0.05),
                EngineParam(key="pitch_shift", label="Pitch (semi)",  kind="int",   default=0,    min_val=-12, max_val=12,   step=1),
                EngineParam(key="gain_db",     label="Gain (dB)",     kind="float", default=0.0,  min_val=-20, max_val=20,   step=1),
                EngineParam(key="lowpass_hz",  label="Low-pass Hz",   kind="int",   default=0,    min_val=0,   max_val=8000, step=100),
                EngineParam(key="highpass_hz", label="High-pass Hz",  kind="int",   default=0,    min_val=0,   max_val=2000, step=50),
                EngineParam(key="reverb",      label="Reverb",        kind="float", default=0.0,  min_val=0.0, max_val=1.0,  step=0.1),
                EngineParam(key="normalize",   label="Normalize",     kind="bool",  default=False),
            ])

        return params

    def _needs_post_processing(self, params: Dict[str, Any]) -> bool:
        return PYDUB_AVAILABLE and any([
            params.get("speed", 1.0) != 1.0,
            params.get("pitch_shift", 0) != 0,
            params.get("gain_db", 0) != 0,
            params.get("lowpass_hz", 0) > 0,
            params.get("highpass_hz", 0) > 0,
            params.get("reverb", 0) > 0,
            params.get("normalize", False),
        ])

    def speak(self, text: str, voice: VoiceInfo, params: Dict[str, Any]) -> None:
        if not GTTS_AVAILABLE:
            raise RuntimeError("gTTS is not installed.")

        slow = bool(params.get("slow", False))
        tld = str(params.get("tld", "com"))

        # Generate MP3
        tts = gTTS(text=text, lang=voice.id, slow=slow, tld=tld)
        tmp = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
        tmp.close()
        tts.save(tmp.name)

        try:
            if self._needs_post_processing(params) and PYGAME_AVAILABLE:
                # Process with pydub
                audio = AudioSegment.from_mp3(tmp.name)
                audio = _apply_effects(audio, params)
                _play_audio_segment(audio)
            elif PYGAME_AVAILABLE:
                # Direct pygame playback
                pygame.mixer.music.load(tmp.name)
                pygame.mixer.music.play()
                while pygame.mixer.music.get_busy():
                    pygame.time.wait(50)
                pygame.mixer.music.unload()
            else:
                # Fallback to playsound
                try:
                    from playsound import playsound
                    playsound(tmp.name)
                except ImportError:
                    raise RuntimeError("No audio playback available (install pygame or playsound)")
        finally:
            try:
                os.unlink(tmp.name)
            except OSError:
                pass

    def speak_to_file(self, text: str, voice: VoiceInfo, params: Dict[str, Any], path: str) -> None:
        if not GTTS_AVAILABLE:
            raise RuntimeError("gTTS is not installed.")

        slow = bool(params.get("slow", False))
        tld = str(params.get("tld", "com"))

        if self._needs_post_processing(params):
            # Generate to temp, process, export
            tmp = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
            tmp.close()
            tts = gTTS(text=text, lang=voice.id, slow=slow, tld=tld)
            tts.save(tmp.name)
            try:
                audio = AudioSegment.from_mp3(tmp.name)
                audio = _apply_effects(audio, params)
                # Determine output format from extension
                ext = os.path.splitext(path)[1].lower().lstrip(".")
                fmt = ext if ext in ("mp3", "wav", "ogg", "flac") else "mp3"
                audio.export(path, format=fmt)
            finally:
                try:
                    os.unlink(tmp.name)
                except OSError:
                    pass
        else:
            tts = gTTS(text=text, lang=voice.id, slow=slow, tld=tld)
            tts.save(path)
