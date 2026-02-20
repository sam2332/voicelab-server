"""
pyttsx3 (SAPI5 / espeak / nsss) adapter for VoiceLab.
Enhanced with audio post-processing for more control.
"""

from __future__ import annotations
import os
import tempfile
import pyttsx3
from typing import Dict, List, Any

from .base import TTSEngine, VoiceInfo, EngineParam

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


def _apply_effects(audio: "AudioSegment", params: Dict[str, Any]) -> "AudioSegment":
    """Apply post-processing effects to audio."""
    # Speed/tempo change (without pitch change would need rubberband, so we do simple speedup)
    speed = float(params.get("speed", 1.0))
    if speed != 1.0 and 0.5 <= speed <= 2.0:
        # Change speed by altering frame rate then converting back
        new_rate = int(audio.frame_rate * speed)
        audio = audio._spawn(audio.raw_data, overrides={"frame_rate": new_rate})
        audio = audio.set_frame_rate(44100)

    # Pitch shift (semitones) - achieved by changing sample rate
    pitch_shift = int(params.get("pitch_shift", 0))
    if pitch_shift != 0:
        # Each semitone is a factor of 2^(1/12)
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

    # Low-pass filter (simulate muffled/phone sound)
    lowpass = int(params.get("lowpass_hz", 0))
    if lowpass > 0:
        audio = low_pass_filter(audio, lowpass)

    # High-pass filter (remove bass rumble)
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
        echo = audio - (20 * (1 - decay))  # quieter copy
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


class Pyttsx3Engine(TTSEngine):
    name = "pyttsx3 (SAPI5)"

    def __init__(self):
        self._voices_cache = None

    def _get_engine(self):
        """Create a fresh engine instance each time (pyttsx3 COM hangs after runAndWait)."""
        import gc
        gc.collect()  # Clean up any old COM references
        return pyttsx3.init("sapi5")

    # ---- voices -------------------------------------------------------
    def get_voices(self) -> List[VoiceInfo]:
        if self._voices_cache is not None:
            return self._voices_cache
        e = pyttsx3.init("sapi5")
        voices: list = e.getProperty("voices")
        result = []
        for v in voices:
            gender = "female" if "female" in (v.name or "").lower() else "male"
            result.append(VoiceInfo(
                id=v.id,
                name=v.name or v.id,
                language=getattr(v, "language", "en") or "en",
                gender=gender,
            ))
        self._voices_cache = result
        return result

    # ---- tweakable params ---------------------------------------------
    def get_params(self) -> List[EngineParam]:
        params = [
            # === SAPI5 native params ===
            EngineParam(key="rate",   label="Rate (wpm)",    kind="int",   default=160, min_val=115,  max_val=400, step=5),
            EngineParam(key="volume", label="Volume",        kind="float", default=0.85, min_val=0.0, max_val=1.0, step=0.05),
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

    # ---- speak --------------------------------------------------------
    def speak(self, text: str, voice: VoiceInfo, params: Dict[str, Any]) -> None:
        import gc
        e = self._get_engine()  # Fresh engine each time to avoid pyttsx3 hang
        e.setProperty("voice", voice.id)
        e.setProperty("rate",   int(params.get("rate", 160)))
        e.setProperty("volume", float(params.get("volume", 0.85)))

        # Check if any post-processing is needed
        needs_post = PYDUB_AVAILABLE and any([
            params.get("speed", 1.0) != 1.0,
            params.get("pitch_shift", 0) != 0,
            params.get("gain_db", 0) != 0,
            params.get("lowpass_hz", 0) > 0,
            params.get("highpass_hz", 0) > 0,
            params.get("reverb", 0) > 0,
            params.get("normalize", False),
        ])

        try:
            if needs_post and PYGAME_AVAILABLE:
                # Render to file, process, play
                tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
                tmp.close()
                e.save_to_file(text, tmp.name)
                e.runAndWait()
                try:
                    audio = AudioSegment.from_wav(tmp.name)
                    audio = _apply_effects(audio, params)
                    _play_audio_segment(audio)
                finally:
                    try:
                        os.unlink(tmp.name)
                    except OSError:
                        pass
            else:
                # Direct playback
                e.say(text)
                e.runAndWait()
        finally:
            # Critical: Clean up COM objects to prevent hangs on next call
            try:
                e.stop()
            except Exception:
                pass
            del e
            gc.collect()

    def speak_to_file(self, text: str, voice: VoiceInfo, params: Dict[str, Any], path: str) -> None:
        import gc
        e = self._get_engine()  # Fresh engine each time
        e.setProperty("voice", voice.id)
        e.setProperty("rate",   int(params.get("rate", 160)))
        e.setProperty("volume", float(params.get("volume", 0.85)))

        needs_post = PYDUB_AVAILABLE and any([
            params.get("speed", 1.0) != 1.0,
            params.get("pitch_shift", 0) != 0,
            params.get("gain_db", 0) != 0,
            params.get("lowpass_hz", 0) > 0,
            params.get("highpass_hz", 0) > 0,
            params.get("reverb", 0) > 0,
            params.get("normalize", False),
        ])

        try:
            if needs_post:
                tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
                tmp.close()
                e.save_to_file(text, tmp.name)
                e.runAndWait()
                try:
                    audio = AudioSegment.from_wav(tmp.name)
                    audio = _apply_effects(audio, params)
                    audio.export(path, format="wav")
                finally:
                    try:
                        os.unlink(tmp.name)
                    except OSError:
                        pass
            else:
                e.save_to_file(text, path)
                e.runAndWait()
        finally:
            # Critical: Clean up COM objects
            try:
                e.stop()
            except Exception:
                pass
            del e
            gc.collect()
