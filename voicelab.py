"""
VoiceLab – TTS playground.

Run:  python voicelab.py

A Tkinter GUI that lets you:
  • Pick a TTS engine (pyttsx3 / gTTS / …)
  • Browse available voices for that engine
  • Tweak every parameter with sliders / checkboxes
  • Type or pick sample text and hit Play
  • Bookmark settings you love
  • Export all bookmarks as a ready-to-use .py module with named voices
"""

from __future__ import annotations

import os
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, scrolledtext
from typing import Dict, List, Any, Optional

# ── local imports ─────────────────────────────────────────────────
from engines.base import TTSEngine, VoiceInfo, EngineParam
from engines.engine_pyttsx3 import Pyttsx3Engine

try:
    from engines.engine_gtts import GTTSEngine, GTTS_AVAILABLE
except Exception:
    GTTS_AVAILABLE = False

from bookmarks import (
    Bookmark, load_bookmarks, save_bookmarks,
    add_bookmark, delete_bookmark, update_bookmark, export_code,
)


# ── Sample texts for quick testing ────────────────────────────────
SAMPLES = [
    "The quick brown fox jumps over the lazy dog.",
    "Welcome to the VoiceLab. Let's find your perfect voice.",
    "In a hole in the ground there lived a hobbit.",
    "Shall I compare thee to a summer's day?",
    "Houston, we have a problem.",
    "I'm sorry Dave, I'm afraid I can't do that.",
    "To be, or not to be — that is the question.",
    "Once upon a time, in a land far, far away…",
    "Good morning! Today's weather looks absolutely splendid.",
    "The year is twenty twenty-six, and the robots are finally helpful.",
]


# ══════════════════════════════════════════════════════════════════
#   Main Application Window
# ══════════════════════════════════════════════════════════════════

class VoiceLabApp:
    """Tk-based TTS playground."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("VoiceLab – TTS Playground")
        self.root.geometry("1060x780")
        self.root.minsize(860, 620)

        # ── state ─────────────────────────────────────────────
        self.engines: Dict[str, TTSEngine] = {}
        self.current_engine: Optional[TTSEngine] = None
        self.voices: List[VoiceInfo] = []
        self.param_vars: Dict[str, tk.Variable] = {}   # key → Tk var
        self.param_widgets: Dict[str, Any] = {}
        self._speaking = False

        self._register_engines()
        self._build_ui()
        self._select_engine(list(self.engines.keys())[0] if self.engines else "")
        self._refresh_bookmarks_list()

    # ── engine registry ───────────────────────────────────────
    def _register_engines(self):
        try:
            e = Pyttsx3Engine()
            self.engines[e.name] = e
        except Exception as exc:
            print(f"[warn] pyttsx3 unavailable: {exc}")

        if GTTS_AVAILABLE:
            try:
                e = GTTSEngine()
                self.engines[e.name] = e
            except Exception as exc:
                print(f"[warn] gTTS unavailable: {exc}")

    # ══════════════════════════════════════════════════════════
    #   UI layout
    # ══════════════════════════════════════════════════════════

    def _build_ui(self):
        style = ttk.Style()
        style.theme_use("clam")

        # ── top bar: engine selector ──────────────────────────
        top = ttk.Frame(self.root, padding=6)
        top.pack(fill="x")

        ttk.Label(top, text="Engine:", font=("Segoe UI", 10, "bold")).pack(side="left")
        self.engine_var = tk.StringVar()
        self.engine_combo = ttk.Combobox(
            top, textvariable=self.engine_var,
            values=list(self.engines.keys()),
            state="readonly", width=28,
        )
        self.engine_combo.pack(side="left", padx=(4, 12))
        self.engine_combo.bind("<<ComboboxSelected>>", lambda e: self._select_engine(self.engine_var.get()))

        # status label
        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(top, textvariable=self.status_var, foreground="gray").pack(side="right")

        # ── main paned: left = controls, right = bookmarks ────
        pane = ttk.PanedWindow(self.root, orient="horizontal")
        pane.pack(fill="both", expand=True, padx=6, pady=(0, 6))

        left = ttk.Frame(pane)
        right = ttk.Frame(pane)
        pane.add(left, weight=3)
        pane.add(right, weight=2)

        self._build_left(left)
        self._build_right(right)

    # ── left panel: voice, params, text, play ─────────────────
    def _build_left(self, parent):
        # voice list
        vf = ttk.LabelFrame(parent, text="Voices", padding=4)
        vf.pack(fill="x", pady=(0, 4))

        cols = ("name", "gender", "language")
        self.voice_tree = ttk.Treeview(vf, columns=cols, show="headings", height=5, selectmode="browse")
        for c in cols:
            self.voice_tree.heading(c, text=c.title())
            self.voice_tree.column(c, width=180 if c == "name" else 90)
        vsb = ttk.Scrollbar(vf, orient="vertical", command=self.voice_tree.yview)
        self.voice_tree.configure(yscrollcommand=vsb.set)
        self.voice_tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        # params frame (dynamically populated)
        self.params_frame = ttk.LabelFrame(parent, text="Parameters", padding=6)
        self.params_frame.pack(fill="x", pady=(0, 4))

        # sample selector + text area
        tf = ttk.LabelFrame(parent, text="Text", padding=4)
        tf.pack(fill="both", expand=True, pady=(0, 4))

        sample_row = ttk.Frame(tf)
        sample_row.pack(fill="x", pady=(0, 4))
        ttk.Label(sample_row, text="Sample:").pack(side="left")
        self.sample_var = tk.StringVar(value=SAMPLES[0])
        sample_cb = ttk.Combobox(sample_row, textvariable=self.sample_var, values=SAMPLES, width=56)
        sample_cb.pack(side="left", padx=4, fill="x", expand=True)
        ttk.Button(sample_row, text="↓ Insert", command=self._insert_sample).pack(side="left")

        self.text_area = scrolledtext.ScrolledText(tf, height=6, font=("Consolas", 11), wrap="word")
        self.text_area.pack(fill="both", expand=True)
        self.text_area.insert("1.0", SAMPLES[0])

        # buttons
        btn_row = ttk.Frame(parent)
        btn_row.pack(fill="x")
        self.play_btn = ttk.Button(btn_row, text="▶  Play", command=self._play)
        self.play_btn.pack(side="left", padx=(0, 6))
        ttk.Button(btn_row, text="⏹  Stop (re-init)", command=self._stop).pack(side="left", padx=(0, 6))
        ttk.Button(btn_row, text="💾  Save WAV…", command=self._save_to_file).pack(side="left", padx=(0, 6))
        ttk.Button(btn_row, text="★  Bookmark", command=self._bookmark_current).pack(side="right")

    # ── right panel: bookmarks ────────────────────────────────
    def _build_right(self, parent):
        bf = ttk.LabelFrame(parent, text="★  Bookmarked Voices", padding=4)
        bf.pack(fill="both", expand=True)

        self.bm_listbox = tk.Listbox(bf, font=("Segoe UI", 10), activestyle="dotbox")
        self.bm_listbox.pack(fill="both", expand=True)
        self.bm_listbox.bind("<Double-1>", lambda e: self._load_bookmark())

        btn_row = ttk.Frame(bf)
        btn_row.pack(fill="x", pady=(4, 0))
        ttk.Button(btn_row, text="Load", command=self._load_bookmark).pack(side="left", padx=(0, 4))
        ttk.Button(btn_row, text="Update", command=self._update_bookmark).pack(side="left", padx=(0, 4))
        ttk.Button(btn_row, text="Delete", command=self._delete_bookmark).pack(side="left", padx=(0, 4))
        ttk.Button(btn_row, text="Export .py…", command=self._export_code).pack(side="right")

        # preview
        pf = ttk.LabelFrame(parent, text="Bookmark details", padding=4)
        pf.pack(fill="x", pady=(6, 0))
        self.bm_detail = tk.Text(pf, height=8, font=("Consolas", 9), state="disabled", wrap="word")
        self.bm_detail.pack(fill="x")
        self.bm_listbox.bind("<<ListboxSelect>>", lambda e: self._show_bm_detail())

    # ══════════════════════════════════════════════════════════
    #   Engine / voice switching
    # ══════════════════════════════════════════════════════════

    def _select_engine(self, name: str):
        if name not in self.engines:
            return
        self.engine_var.set(name)
        self.current_engine = self.engines[name]
        self.voices = self.current_engine.get_voices()
        self._populate_voice_tree()
        self._build_param_controls(self.current_engine.get_params())

    def _populate_voice_tree(self):
        tree = self.voice_tree
        tree.delete(*tree.get_children())
        for v in self.voices:
            tree.insert("", "end", iid=v.id, values=(v.name, v.gender, v.language))
        if self.voices:
            first = self.voices[0].id
            tree.selection_set(first)
            tree.see(first)

    # ── dynamic param controls ────────────────────────────────
    def _build_param_controls(self, params: List[EngineParam]):
        for w in self.params_frame.winfo_children():
            w.destroy()
        self.param_vars.clear()
        self.param_widgets.clear()

        for i, p in enumerate(params):
            ttk.Label(self.params_frame, text=p.label).grid(row=i, column=0, sticky="w", padx=(0, 8))

            if p.kind == "int":
                var = tk.IntVar(value=int(p.default or 0))
                val_lbl = ttk.Label(self.params_frame, text=str(var.get()), width=6)
                scale = ttk.Scale(
                    self.params_frame, from_=p.min_val, to=p.max_val,
                    orient="horizontal", variable=var,
                    command=lambda v, lbl=val_lbl, va=var: lbl.config(text=str(int(float(v)))),
                )
                scale.grid(row=i, column=1, sticky="ew", padx=4)
                val_lbl.grid(row=i, column=2)
                self.param_vars[p.key] = var

            elif p.kind == "float":
                var = tk.DoubleVar(value=float(p.default or 0))
                val_lbl = ttk.Label(self.params_frame, text=f"{var.get():.2f}", width=6)
                scale = ttk.Scale(
                    self.params_frame, from_=p.min_val, to=p.max_val,
                    orient="horizontal", variable=var,
                    command=lambda v, lbl=val_lbl: lbl.config(text=f"{float(v):.2f}"),
                )
                scale.grid(row=i, column=1, sticky="ew", padx=4)
                val_lbl.grid(row=i, column=2)
                self.param_vars[p.key] = var

            elif p.kind == "bool":
                var = tk.BooleanVar(value=bool(p.default))
                cb = ttk.Checkbutton(self.params_frame, variable=var)
                cb.grid(row=i, column=1, sticky="w")
                self.param_vars[p.key] = var

            elif p.kind == "choice":
                var = tk.StringVar(value=str(p.default or ""))
                combo = ttk.Combobox(self.params_frame, textvariable=var, values=p.choices, state="readonly")
                combo.grid(row=i, column=1, sticky="ew", padx=4)
                self.param_vars[p.key] = var

        self.params_frame.columnconfigure(1, weight=1)

    # ══════════════════════════════════════════════════════════
    #   Playback
    # ══════════════════════════════════════════════════════════

    def _get_selected_voice(self) -> Optional[VoiceInfo]:
        sel = self.voice_tree.selection()
        if not sel:
            messagebox.showwarning("No voice", "Select a voice first.")
            return None
        vid = sel[0]
        return next((v for v in self.voices if v.id == vid), None)

    def _get_current_params(self) -> Dict[str, Any]:
        return {k: v.get() for k, v in self.param_vars.items()}

    def _get_text(self) -> str:
        return self.text_area.get("1.0", "end").strip()

    def _play(self):
        voice = self._get_selected_voice()
        if not voice:
            return
        text = self._get_text()
        if not text:
            messagebox.showinfo("Empty", "Type some text first.")
            return
        params = self._get_current_params()

        self.status_var.set("Speaking…")
        self.play_btn.config(state="disabled")
        self._speaking = True

        def _do():
            try:
                self.current_engine.speak(text, voice, params)
            except Exception as exc:
                self.root.after(0, lambda: messagebox.showerror("TTS Error", str(exc)))
            finally:
                self._speaking = False
                self.root.after(0, lambda: self.status_var.set("Ready"))
                self.root.after(0, lambda: self.play_btn.config(state="normal"))

        threading.Thread(target=_do, daemon=True).start()

    def _stop(self):
        """Brute-force stop: re-init the engine (pyttsx3 has no clean stop)."""
        self.status_var.set("Reinitialising engine…")
        name = self.engine_var.get()
        try:
            if "pyttsx3" in name:
                self.engines[name] = Pyttsx3Engine()
                self.current_engine = self.engines[name]
        except Exception:
            pass
        self._speaking = False
        self.play_btn.config(state="normal")
        self.status_var.set("Ready")

    def _save_to_file(self):
        voice = self._get_selected_voice()
        if not voice:
            return
        text = self._get_text()
        if not text:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".wav",
            filetypes=[("WAV files", "*.wav"), ("MP3 files", "*.mp3"), ("All", "*.*")],
        )
        if not path:
            return
        params = self._get_current_params()
        self.status_var.set("Saving…")
        try:
            self.current_engine.speak_to_file(text, voice, params, path)
            self.status_var.set(f"Saved → {os.path.basename(path)}")
        except Exception as exc:
            messagebox.showerror("Save error", str(exc))
            self.status_var.set("Ready")

    def _insert_sample(self):
        self.text_area.delete("1.0", "end")
        self.text_area.insert("1.0", self.sample_var.get())

    # ══════════════════════════════════════════════════════════
    #   Bookmarks
    # ══════════════════════════════════════════════════════════

    def _refresh_bookmarks_list(self):
        self.bm_listbox.delete(0, "end")
        for bm in load_bookmarks():
            self.bm_listbox.insert("end", f"★ {bm.label}  [{bm.engine_name}]")

    def _bookmark_current(self):
        voice = self._get_selected_voice()
        if not voice:
            return
        params = self._get_current_params()

        # ask for a label
        dlg = _AskString(self.root, "Bookmark name", "Give this voice a name:")
        self.root.wait_window(dlg)
        if not dlg.result:
            return

        bm = Bookmark(
            label=dlg.result,
            engine_name=self.engine_var.get(),
            voice_id=voice.id,
            voice_name=voice.name,
            params=params,
        )
        add_bookmark(bm)
        self._refresh_bookmarks_list()
        self.status_var.set(f"Bookmarked: {dlg.result}")

    def _load_bookmark(self):
        sel = self.bm_listbox.curselection()
        if not sel:
            return
        bms = load_bookmarks()
        bm = bms[sel[0]]

        # switch engine
        if bm.engine_name in self.engines:
            self._select_engine(bm.engine_name)

            # select voice
            try:
                self.voice_tree.selection_set(bm.voice_id)
                self.voice_tree.see(bm.voice_id)
            except tk.TclError:
                pass

            # set params
            for k, v in bm.params.items():
                if k in self.param_vars:
                    self.param_vars[k].set(v)

            self.status_var.set(f"Loaded bookmark: {bm.label}")
        else:
            messagebox.showwarning("Engine missing", f"Engine {bm.engine_name!r} is not available.")

    def _delete_bookmark(self):
        sel = self.bm_listbox.curselection()
        if not sel:
            return
        bms = load_bookmarks()
        bm = bms[sel[0]]
        if messagebox.askyesno("Delete bookmark", f"Delete '{bm.label}'?"):
            delete_bookmark(bm.label)
            self._refresh_bookmarks_list()
            self.status_var.set(f"Deleted: {bm.label}")

    def _update_bookmark(self):
        """Update the selected bookmark with current parameter values."""
        sel = self.bm_listbox.curselection()
        if not sel:
            messagebox.showinfo("No selection", "Select a bookmark to update.")
            return
        bms = load_bookmarks()
        bm = bms[sel[0]]

        voice = self._get_selected_voice()
        if not voice:
            return

        # Update bookmark with current settings
        bm.engine_name = self.engine_var.get()
        bm.voice_id = voice.id
        bm.voice_name = voice.name
        bm.params = self._get_current_params()

        update_bookmark(bm)
        self._refresh_bookmarks_list()
        self._show_bm_detail()
        self.status_var.set(f"Updated: {bm.label}")

    def _show_bm_detail(self):
        sel = self.bm_listbox.curselection()
        self.bm_detail.config(state="normal")
        self.bm_detail.delete("1.0", "end")
        if not sel:
            self.bm_detail.config(state="disabled")
            return
        bms = load_bookmarks()
        bm = bms[sel[0]]
        lines = [
            f"Name:   {bm.label}",
            f"Engine: {bm.engine_name}",
            f"Voice:  {bm.voice_name}",
            "",
            "Parameters:",
        ]
        for k, v in bm.params.items():
            lines.append(f"  {k}: {v}")
        self.bm_detail.insert("1.0", "\n".join(lines))
        self.bm_detail.config(state="disabled")

    def _export_code(self):
        bms = load_bookmarks()
        if not bms:
            messagebox.showinfo("Nothing to export", "Bookmark some voices first!")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".py",
            initialfile="my_voices.py",
            filetypes=[("Python", "*.py"), ("All", "*.*")],
        )
        if not path:
            return
        code = export_code(bms)
        with open(path, "w", encoding="utf-8") as f:
            f.write(code)
        self.status_var.set(f"Exported → {os.path.basename(path)}")
        messagebox.showinfo("Exported", f"Saved {len(bms)} voice(s) to:\n{path}")


# ── tiny dialog ──────────────────────────────────────────────────

class _AskString(tk.Toplevel):
    """Minimal string input dialog."""

    def __init__(self, parent, title, prompt):
        super().__init__(parent)
        self.result: Optional[str] = None
        self.title(title)
        self.geometry("360x130")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        ttk.Label(self, text=prompt).pack(padx=12, pady=(12, 4), anchor="w")
        self.entry = ttk.Entry(self, width=40)
        self.entry.pack(padx=12)
        self.entry.focus_set()

        btn = ttk.Frame(self)
        btn.pack(pady=8)
        ttk.Button(btn, text="OK", command=self._ok).pack(side="left", padx=4)
        ttk.Button(btn, text="Cancel", command=self.destroy).pack(side="left", padx=4)

        self.bind("<Return>", lambda e: self._ok())
        self.bind("<Escape>", lambda e: self.destroy())

    def _ok(self):
        txt = self.entry.get().strip()
        if txt:
            self.result = txt
        self.destroy()


# ══════════════════════════════════════════════════════════════════

def main():
    root = tk.Tk()
    app = VoiceLabApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
