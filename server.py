"""
VoiceLab HTTP API Server

Run:
    python server.py

Endpoints:
    GET  /voices              - List all bookmarked voices
    GET  /voices/:name        - Get voice details
    POST /speak               - Speak text (plays on server, async)
    POST /speak/sync          - Speak text (plays on server, waits)
    POST /synthesize          - Generate audio file and return it
    GET  /health              - Health check

Request Body (POST /speak, /speak/sync, /synthesize):
    voice  (required)  - Name of bookmarked voice
    text   (required)  - Text to speak
    pitch  (optional)  - Pitch adjustment: -0.7 to +0.7 (maps to semitones)
    rate   (optional)  - Rate adjustment: -0.7 to +0.7 (relative speed)
    volume (optional)  - Absolute volume: 0.0 to 1.0
    format (optional)  - For /synthesize: "wav" or "mp3" (default: wav)

Example requests:
    curl http://localhost:8765/voices
    curl -X POST http://localhost:8765/speak -H "Content-Type: application/json" \\
         -d '{"voice": "Old Wizard", "text": "Hello world"}'
    curl -X POST http://localhost:8765/speak -H "Content-Type: application/json" \\
         -d '{"voice": "Old Wizard", "text": "Deep voice", "pitch": -0.5, "rate": -0.2}'
    curl -X POST http://localhost:8765/synthesize -H "Content-Type: application/json" \\
         -d '{"voice": "Narrator (Calm)", "text": "Hello", "volume": 0.8}' --output speech.wav
"""

from __future__ import annotations

import io
import os
import sys
import json
import tempfile
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, unquote
from typing import Optional

# Add parent to path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from voices import list_voices, get_bookmark, speak, speak_to_file
from bookmarks import load_bookmarks


# ── Configuration ─────────────────────────────────────────────────

HOST = "0.0.0.0"
PORT = 8765


# ── Request Handler ───────────────────────────────────────────────

class VoiceLabHandler(BaseHTTPRequestHandler):
    """HTTP request handler for VoiceLab API."""

    def _send_json(self, data: dict, status: int = 200):
        """Send JSON response."""
        body = json.dumps(data, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", len(body))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(self, message: str, status: int = 400):
        """Send error as JSON."""
        self._send_json({"error": message}, status)

    def _send_file(self, path: str, content_type: str = "audio/wav"):
        """Send file as response."""
        with open(path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", len(data))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self) -> Optional[dict]:
        """Read and parse JSON body."""
        content_length = int(self.headers.get("Content-Length", 0))
        if content_length == 0:
            return None
        body = self.rfile.read(content_length)
        try:
            return json.loads(body.decode("utf-8"))
        except json.JSONDecodeError:
            return None

    def do_OPTIONS(self):
        """Handle CORS preflight."""
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        """Handle GET requests."""
        parsed = urlparse(self.path)
        path = unquote(parsed.path)

        # Health check
        if path == "/health":
            self._send_json({"status": "ok", "voices_count": len(list_voices())})
            return

        # List all voices
        if path == "/voices":
            voices = []
            for bm in load_bookmarks():
                voices.append({
                    "name": bm.label,
                    "engine": bm.engine_name,
                    "voice": bm.voice_name,
                    "params": bm.params,
                })
            self._send_json({"voices": voices})
            return

        # Get single voice
        if path.startswith("/voices/"):
            name = path[8:]  # Remove "/voices/"
            bm = get_bookmark(name)
            if bm is None:
                self._send_error_json(f"Voice '{name}' not found", 404)
                return
            self._send_json({
                "name": bm.label,
                "engine": bm.engine_name,
                "voice": bm.voice_name,
                "params": bm.params,
            })
            return

        # Not found
        self._send_error_json("Not found", 404)

    def do_POST(self):
        """Handle POST requests."""
        parsed = urlparse(self.path)
        path = unquote(parsed.path)

        # Parse JSON body
        body = self._read_json_body()
        if body is None:
            self._send_error_json("Invalid or missing JSON body")
            return

        voice_name = body.get("voice")
        text = body.get("text")

        if not voice_name:
            self._send_error_json("Missing 'voice' field")
            return
        if not text:
            self._send_error_json("Missing 'text' field")
            return

        # Validate voice exists
        bm = get_bookmark(voice_name)
        if bm is None:
            self._send_error_json(f"Voice '{voice_name}' not found. Available: {list_voices()}", 404)
            return

        # Build param overrides from optional pitch/rate/volume
        # pitch: -0.7 to +0.7 → maps to pitch_shift semitones (-8 to +8)
        # rate: -0.7 to +0.7 → relative adjustment (0.3x to 1.7x of base rate)
        # volume: 0.0 to 1.0 → absolute volume
        param_overrides = {}
        
        if "pitch" in body:
            pitch = float(body["pitch"])
            pitch = max(-0.7, min(0.7, pitch))  # Clamp to range
            # Map -0.7...+0.7 to -8...+8 semitones
            pitch_shift = int(round(pitch * (8 / 0.7)))
            param_overrides["pitch_shift"] = pitch_shift
        
        if "rate" in body:
            rate_adj = float(body["rate"])
            rate_adj = max(-0.7, min(0.7, rate_adj))  # Clamp to range
            # Get base rate and adjust: -0.7→0.3x, 0→1.0x, +0.7→1.7x
            base_rate = bm.params.get("rate", 160)
            multiplier = 1.0 + rate_adj
            param_overrides["rate"] = int(base_rate * multiplier)
        
        if "volume" in body:
            volume = float(body["volume"])
            volume = max(0.0, min(1.0, volume))  # Clamp to 0-1
            param_overrides["volume"] = volume

        # POST /speak - Play on server (no audio returned)
        if path == "/speak":
            try:
                # Run in background so we can respond immediately
                overrides = param_overrides  # Capture for closure
                def _do():
                    try:
                        speak(voice_name, text, blocking=True, param_overrides=overrides)
                    except Exception:
                        pass  # Ignore errors in background
                t = threading.Thread(target=_do, daemon=True)
                t.start()
                self._send_json({"status": "speaking", "voice": voice_name, "text": text})
            except Exception as e:
                self._send_error_json(str(e), 500)
            return

        # POST /speak/sync - Play on server and wait (with timeout)
        if path == "/speak/sync":
            try:
                # Calculate timeout based on text length and rate
                # Slower rate = longer timeout, more text = longer timeout
                effective_rate = param_overrides.get("rate", bm.params.get("rate", 160))
                # Estimate: rate 160 ≈ 150 wpm ≈ 750 chars/min
                # chars_per_second = (rate / 160) * 12.5
                chars_per_second = (effective_rate / 160) * 12.5
                estimated_seconds = len(text) / max(chars_per_second, 1)
                # Add buffer: 15 sec base + 50% padding
                timeout_seconds = max(30, estimated_seconds * 1.5 + 15)
                
                # Run in thread with dynamic timeout
                result = {"done": False, "error": None}
                overrides = param_overrides  # Capture for closure
                def _do():
                    try:
                        speak(voice_name, text, blocking=True, param_overrides=overrides)
                        result["done"] = True
                    except Exception as e:
                        result["error"] = str(e)
                
                t = threading.Thread(target=_do, daemon=True)
                t.start()
                t.join(timeout=timeout_seconds)
                
                if t.is_alive():
                    self._send_json({"status": "timeout", "voice": voice_name, "text": text})
                elif result["error"]:
                    self._send_error_json(result["error"], 500)
                else:
                    self._send_json({"status": "done", "voice": voice_name, "text": text})
            except Exception as e:
                self._send_error_json(str(e), 500)
            return

        # POST /synthesize - Generate and return audio file
        if path == "/synthesize":
            fmt = body.get("format", "wav").lower()
            if fmt not in ("wav", "mp3"):
                fmt = "wav"

            tmp = tempfile.NamedTemporaryFile(suffix=f".{fmt}", delete=False)
            tmp.close()

            try:
                speak_to_file(voice_name, text, tmp.name, param_overrides=param_overrides)
                content_type = "audio/wav" if fmt == "wav" else "audio/mpeg"
                self._send_file(tmp.name, content_type)
            except Exception as e:
                self._send_error_json(str(e), 500)
            finally:
                try:
                    os.unlink(tmp.name)
                except OSError:
                    pass
            return

        # Not found
        self._send_error_json("Not found", 404)

    def log_message(self, format, *args):
        """Custom logging."""
        print(f"[{self.log_date_time_string()}] {args[0]}")


# ── Main ──────────────────────────────────────────────────────────

def run_server(host: str = HOST, port: int = PORT):
    """Start the HTTP server."""
    server = HTTPServer((host, port), VoiceLabHandler)
    print(f"VoiceLab API Server running at http://{host}:{port}")
    print(f"  GET  /voices         - List all voices")
    print(f"  GET  /voices/:name   - Get voice details")
    print(f"  POST /speak          - Speak (async, plays on server)")
    print(f"  POST /speak/sync     - Speak (sync, waits)")
    print(f"  POST /synthesize     - Generate audio file")
    print(f"  GET  /health         - Health check")
    print()
    print(f"Available voices: {list_voices()}")
    print()
    print("Press Ctrl+C to stop...")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.shutdown()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="VoiceLab HTTP API Server")
    parser.add_argument("--host", default=HOST, help=f"Host to bind (default: {HOST})")
    parser.add_argument("--port", type=int, default=PORT, help=f"Port to bind (default: {PORT})")
    args = parser.parse_args()
    run_server(args.host, args.port)
