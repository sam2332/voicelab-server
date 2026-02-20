"""
Bookmark model – stores named voice presets and can export them as
ready-to-use Python code.
"""

from __future__ import annotations
import json, os, textwrap
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Any, Optional


BOOKMARKS_FILE = os.path.join(os.path.dirname(__file__), "bookmarks.json")


@dataclass
class Bookmark:
    label: str                # human-friendly name, e.g. "Old Wizard"
    engine_name: str          # e.g. "pyttsx3 (SAPI5)"
    voice_id: str             # engine-specific voice id
    voice_name: str           # display name
    params: Dict[str, Any] = field(default_factory=dict)


def _load_raw() -> List[dict]:
    if not os.path.exists(BOOKMARKS_FILE):
        return []
    with open(BOOKMARKS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_raw(data: List[dict]) -> None:
    with open(BOOKMARKS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def load_bookmarks() -> List[Bookmark]:
    return [Bookmark(**d) for d in _load_raw()]


def save_bookmarks(bookmarks: List[Bookmark]) -> None:
    _save_raw([asdict(b) for b in bookmarks])


def add_bookmark(bm: Bookmark) -> List[Bookmark]:
    bms = load_bookmarks()
    bms.append(bm)
    save_bookmarks(bms)
    return bms


def delete_bookmark(label: str) -> List[Bookmark]:
    bms = [b for b in load_bookmarks() if b.label != label]
    save_bookmarks(bms)
    return bms


def update_bookmark(bm: Bookmark) -> List[Bookmark]:
    """Update an existing bookmark by label. If not found, adds it."""
    bms = load_bookmarks()
    for i, existing in enumerate(bms):
        if existing.label == bm.label:
            bms[i] = bm
            save_bookmarks(bms)
            return bms
    # Not found, add as new
    bms.append(bm)
    save_bookmarks(bms)
    return bms


def get_bookmark(label: str) -> Optional[Bookmark]:
    """Get a bookmark by label, or None if not found."""
    for bm in load_bookmarks():
        if bm.label == label:
            return bm
    return None


# ── Code generation ───────────────────────────────────────────────

def _safe_identifier(s: str) -> str:
    """Turn a bookmark label into a valid Python identifier."""
    out = ""
    for ch in s:
        if ch.isalnum() or ch == "_":
            out += ch
        elif ch == " ":
            out += "_"
    return out.lower() or "voice"


def export_code(bookmarks: Optional[List[Bookmark]] = None) -> str:
    """Generate a self-contained Python module with a function per bookmark."""
    if bookmarks is None:
        bookmarks = load_bookmarks()

    # Check if any bookmark uses audio post-processing
    def _needs_post(bm: Bookmark) -> bool:
        p = bm.params
        return any([
            p.get("speed", 1.0) != 1.0,
            p.get("pitch_shift", 0) != 0,
            p.get("gain_db", 0) != 0,
            p.get("lowpass_hz", 0) > 0,
            p.get("highpass_hz", 0) > 0,
            p.get("reverb", 0) > 0,
            p.get("normalize", False),
        ])

    any_post = any(_needs_post(bm) for bm in bookmarks)

    # Group by engine
    engines_used: Dict[str, List[Bookmark]] = {}
    for bm in bookmarks:
        engines_used.setdefault(bm.engine_name, []).append(bm)

    lines: List[str] = [
        '"""',
        "Auto-generated TTS voice presets from VoiceLab.",
        '"""',
        "",
    ]

    # Imports for engines used
    if any("pyttsx3" in e for e in engines_used):
        lines.append("import pyttsx3")
    if any("gTTS" in e or "gtts" in e.lower() for e in engines_used):
        lines.append("from gtts import gTTS")

    lines.append("import tempfile, os")

    # Audio post-processing imports if needed
    if any_post:
        lines.append("")
        lines.append("# Audio post-processing")
        lines.append("from pydub import AudioSegment")
        lines.append("from pydub.effects import normalize, low_pass_filter, high_pass_filter")
        lines.append("import pygame")
        lines.append("pygame.mixer.init()")
        lines.append("")
        lines.append("")
        lines.append("def _apply_effects(audio, params):")
        lines.append('    """Apply post-processing effects to audio."""')
        lines.append("    speed = float(params.get('speed', 1.0))")
        lines.append("    if speed != 1.0 and 0.5 <= speed <= 2.0:")
        lines.append("        new_rate = int(audio.frame_rate * speed)")
        lines.append("        audio = audio._spawn(audio.raw_data, overrides={'frame_rate': new_rate})")
        lines.append("        audio = audio.set_frame_rate(44100)")
        lines.append("")
        lines.append("    pitch_shift = int(params.get('pitch_shift', 0))")
        lines.append("    if pitch_shift != 0:")
        lines.append("        factor = 2 ** (pitch_shift / 12.0)")
        lines.append("        new_rate = int(audio.frame_rate * factor)")
        lines.append("        audio = audio._spawn(audio.raw_data, overrides={'frame_rate': new_rate})")
        lines.append("        audio = audio.set_frame_rate(44100)")
        lines.append("")
        lines.append("    gain = float(params.get('gain_db', 0))")
        lines.append("    if gain != 0:")
        lines.append("        audio = audio + gain")
        lines.append("")
        lines.append("    lowpass = int(params.get('lowpass_hz', 0))")
        lines.append("    if lowpass > 0:")
        lines.append("        audio = low_pass_filter(audio, lowpass)")
        lines.append("")
        lines.append("    highpass = int(params.get('highpass_hz', 0))")
        lines.append("    if highpass > 0:")
        lines.append("        audio = high_pass_filter(audio, highpass)")
        lines.append("")
        lines.append("    if params.get('normalize', False):")
        lines.append("        audio = normalize(audio)")
        lines.append("")
        lines.append("    reverb = float(params.get('reverb', 0))")
        lines.append("    if reverb > 0:")
        lines.append("        delay_ms = int(80 * reverb)")
        lines.append("        decay = 0.3 * reverb")
        lines.append("        echo = audio - (20 * (1 - decay))")
        lines.append("        padded = AudioSegment.silent(duration=delay_ms) + echo")
        lines.append("        if len(padded) > len(audio):")
        lines.append("            padded = padded[:len(audio)]")
        lines.append("        else:")
        lines.append("            padded = padded + AudioSegment.silent(duration=len(audio) - len(padded))")
        lines.append("        audio = audio.overlay(padded)")
        lines.append("")
        lines.append("    return audio")
        lines.append("")
        lines.append("")
        lines.append("def _play_audio(audio):")
        lines.append('    """Play an AudioSegment using pygame."""')
        lines.append("    tmp = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)")
        lines.append("    tmp.close()")
        lines.append("    audio.export(tmp.name, format='wav')")
        lines.append("    try:")
        lines.append("        pygame.mixer.music.load(tmp.name)")
        lines.append("        pygame.mixer.music.play()")
        lines.append("        while pygame.mixer.music.get_busy():")
        lines.append("            pygame.time.wait(50)")
        lines.append("    finally:")
        lines.append("        pygame.mixer.music.unload()")
        lines.append("        try:")
        lines.append("            os.unlink(tmp.name)")
        lines.append("        except OSError:")
        lines.append("            pass")

    lines.append("")
    lines.append("")

    for bm in bookmarks:
        func_name = f"speak_{_safe_identifier(bm.label)}"
        uses_post = _needs_post(bm)
        
        lines.append(f'def {func_name}(text: str) -> None:')
        lines.append(f'    """')
        lines.append(f'    Voice preset: {bm.label}')
        lines.append(f'    Engine:       {bm.engine_name}')
        lines.append(f'    Voice:        {bm.voice_name}')
        for k, v in bm.params.items():
            lines.append(f'    {k}: {v!r}')
        lines.append(f'    """')

        if "pyttsx3" in bm.engine_name:
            lines.append(f"    engine = pyttsx3.init('sapi5')")
            lines.append(f"    engine.setProperty('voice', {bm.voice_id!r})")
            for k, v in bm.params.items():
                if k == "volume":
                    lines.append(f"    engine.setProperty('volume', {float(v)})")
                elif k == "rate":
                    lines.append(f"    engine.setProperty('rate', {int(v)})")
            
            if uses_post:
                # Render to file, apply effects, play
                lines.append(f"    tmp = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)")
                lines.append(f"    tmp.close()")
                lines.append(f"    engine.save_to_file(text, tmp.name)")
                lines.append(f"    engine.runAndWait()")
                lines.append(f"    try:")
                lines.append(f"        audio = AudioSegment.from_wav(tmp.name)")
                lines.append(f"        audio = _apply_effects(audio, {bm.params!r})")
                lines.append(f"        _play_audio(audio)")
                lines.append(f"    finally:")
                lines.append(f"        try:")
                lines.append(f"            os.unlink(tmp.name)")
                lines.append(f"        except OSError:")
                lines.append(f"            pass")
            else:
                lines.append(f"    engine.say(text)")
                lines.append(f"    engine.runAndWait()")

        elif "gtts" in bm.engine_name.lower():
            slow = bm.params.get("slow", False)
            tld = bm.params.get("tld", "com")
            lines.append(f"    tts = gTTS(text=text, lang={bm.voice_id!r}, slow={slow!r}, tld={tld!r})")
            lines.append(f"    tmp = tempfile.NamedTemporaryFile(suffix='.mp3', delete=False)")
            lines.append(f"    tmp.close()")
            lines.append(f"    tts.save(tmp.name)")
            lines.append(f"    try:")
            
            if uses_post:
                lines.append(f"        audio = AudioSegment.from_mp3(tmp.name)")
                lines.append(f"        audio = _apply_effects(audio, {bm.params!r})")
                lines.append(f"        _play_audio(audio)")
            else:
                lines.append(f"        pygame.mixer.music.load(tmp.name)")
                lines.append(f"        pygame.mixer.music.play()")
                lines.append(f"        while pygame.mixer.music.get_busy():")
                lines.append(f"            pygame.time.wait(50)")
                lines.append(f"        pygame.mixer.music.unload()")
            
            lines.append(f"    finally:")
            lines.append(f"        try:")
            lines.append(f"            os.unlink(tmp.name)")
            lines.append(f"        except OSError:")
            lines.append(f"            pass")

        lines.append("")
        lines.append("")

    # Convenience: a dispatch dict
    lines.append("# ── Quick dispatch ─────────────────────────────")
    lines.append("VOICES = {")
    for bm in bookmarks:
        func_name = f"speak_{_safe_identifier(bm.label)}"
        lines.append(f'    {bm.label!r}: {func_name},')
    lines.append("}")
    lines.append("")
    lines.append("")
    lines.append('def speak(voice_name: str, text: str) -> None:')
    lines.append('    """Speak text using a named voice preset."""')
    lines.append('    fn = VOICES.get(voice_name)')
    lines.append('    if fn is None:')
    lines.append('        raise ValueError(f"Unknown voice {voice_name!r}. Available: {list(VOICES)}")')
    lines.append('    fn(text)')
    lines.append("")

    return "\n".join(lines)
