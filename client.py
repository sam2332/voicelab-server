

import json
import urllib.request
import urllib.error
from typing import List, Dict, Any, Optional


# ── Configuration ─────────────────────────────────────────────────

BASE_URL = "http://localhost:8765"


# ── Helper ────────────────────────────────────────────────────────

def _post_json(endpoint: str, data: dict, timeout: int = 30) -> dict:
    """POST JSON to the API and return the response."""
    url = f"{BASE_URL}{endpoint}"
    body = json.dumps(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8")
        try:
            error_json = json.loads(error_body)
            raise RuntimeError(error_json.get("error", str(e)))
        except json.JSONDecodeError:
            raise RuntimeError(f"HTTP {e.code}: {error_body}")


def _get_json(endpoint: str) -> dict:
    """GET JSON from the API."""
    url = f"{BASE_URL}{endpoint}"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8")
        try:
            error_json = json.loads(error_body)
            raise RuntimeError(error_json.get("error", str(e)))
        except json.JSONDecodeError:
            raise RuntimeError(f"HTTP {e.code}: {error_body}")


# ── Public API ────────────────────────────────────────────────────

def list_voices() -> List[str]:
    """
    Get list of available voice names.

    Returns:
        List of voice name strings.

    Example:
        >>> list_voices()
        ['Narrator (Calm)', 'Old Wizard', 'Young Girl', ...]
    """
    data = _get_json("/voices")
    return [v["name"] for v in data.get("voices", [])]


def get_voices() -> List[Dict[str, Any]]:
    """
    Get detailed info for all voices.

    Returns:
        List of dicts with name, engine, voice, params.

    Example:
        >>> for v in get_voices():
        ...     print(f"{v['name']}: {v['engine']}")
    """
    data = _get_json("/voices")
    return data.get("voices", [])


def speak(
    voice: str,
    text: str,
    sync: bool = False,
    *,
    pitch: Optional[float] = None,
    rate: Optional[float] = None,
    volume: Optional[float] = None,
) -> dict:
    """
    Speak text using a voice (plays on the server machine).

    Args:
        voice: Name of the voice preset (case-insensitive)
        text: Text to speak
        sync: If True, wait for speech to finish before returning
        pitch: Pitch adjustment: -0.7 to +0.7 (optional)
        rate: Rate adjustment: -0.7 to +0.7 (optional)
        volume: Absolute volume: 0.0 to 1.0 (optional)

    Returns:
        Response dict with status

    Example:
        >>> speak("Old Wizard", "You shall not pass!")
        {'status': 'speaking', 'voice': 'Old Wizard', 'text': '...'}
        >>> speak("Old Wizard", "Deep voice", pitch=-0.5, rate=-0.2)
    """
    endpoint = "/speak/sync" if sync else "/speak"
    body = {"voice": voice, "text": text}
    if pitch is not None:
        body["pitch"] = pitch
    if rate is not None:
        body["rate"] = rate
    if volume is not None:
        body["volume"] = volume
    
    # Calculate timeout based on text length (sync needs longer timeout)
    if sync:
        # Estimate: ~6 chars/sec base, adjusted for rate and pitch
        rate_mult = 1.0 + (rate if rate is not None else 0)
        pitch_mult = 1.0 + abs(pitch if pitch is not None else 0)  # pitch changes add processing time
        chars_per_second = 6 * max(rate_mult, 0.3) / pitch_mult
        estimated_seconds = len(text) / max(chars_per_second, 1)
        timeout = max(60, int(estimated_seconds * 2.5 + 30))
    else:
        timeout = 10  # Async returns immediately
    
    return _post_json(endpoint, body, timeout=timeout)


def synthesize(
    voice: str,
    text: str,
    output_path: str,
    format: str = "wav",
    *,
    pitch: Optional[float] = None,
    rate: Optional[float] = None,
    volume: Optional[float] = None,
) -> str:
    """
    Generate audio file from text.

    Args:
        voice: Name of the voice preset
        text: Text to speak
        output_path: Path to save the audio file
        format: Audio format ("wav" or "mp3")
        pitch: Pitch adjustment: -0.7 to +0.7 (optional)
        rate: Rate adjustment: -0.7 to +0.7 (optional)
        volume: Absolute volume: 0.0 to 1.0 (optional)

    Returns:
        Path to the saved file

    Example:
        >>> synthesize("Young Girl", "Hello!", "greeting.wav")
        'greeting.wav'
        >>> synthesize("Old Wizard", "Deep", "deep.wav", pitch=-0.5)
    """
    url = f"{BASE_URL}/synthesize"
    body_dict = {"voice": voice, "text": text, "format": format}
    if pitch is not None:
        body_dict["pitch"] = pitch
    if rate is not None:
        body_dict["rate"] = rate
    if volume is not None:
        body_dict["volume"] = volume
    body = json.dumps(body_dict).encode("utf-8")
    
    # Calculate timeout based on text length
    rate_mult = 1.0 + (rate if rate is not None else 0)
    pitch_mult = 1.0 + abs(pitch if pitch is not None else 0)  # pitch changes add processing time
    chars_per_second = 6 * max(rate_mult, 0.3) / pitch_mult
    estimated_seconds = len(text) / max(chars_per_second, 1)
    timeout = max(60, int(estimated_seconds * 2.5 + 30))
    
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            with open(output_path, "wb") as f:
                f.write(resp.read())
        return output_path
    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8")
        try:
            error_json = json.loads(error_body)
            raise RuntimeError(error_json.get("error", str(e)))
        except json.JSONDecodeError:
            raise RuntimeError(f"HTTP {e.code}: {error_body}")


def health() -> dict:
    """Check if the server is running."""
    return _get_json("/health")


# ── Quick test ────────────────────────────────────────────────────

if __name__ == "__main__":
    print("Checking server health...")
    try:
        h = health()
        print(f"Server OK: {h}")
    except Exception as e:
        print(f"Server not available: {e}")
        print("Start with: python server.py")
        exit(1)

    voices = list_voices()
    print(f"\nAvailable voices ({len(voices)}):")
    for v in voices:
        print(f"  - {v}")

    print("\nTesting all voices...")
    for v in voices:
        print(f"  Testing: {v}...", end=" ", flush=True)
        result = speak(v, f"Hello, I am {v}.", sync=True)
        print("OK" if result.get("status") == "done" else result.get("status", "?"))
