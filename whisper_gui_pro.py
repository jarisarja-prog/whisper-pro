# whisper_gui_pro.py
# KOKO TIEDOSTO. Korvaa vanha tällä.

import os
import sys
import threading
import queue
import time
import shutil
import math
import re
import subprocess
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

# -----------------------------
# SRT-SÄÄNNÖT (muokkaa näitä)
# -----------------------------
MAX_LINE_LEN = 37
OPT_CPS = 12
MIN_DUR_MS = 1800
MAX_DUR_MS = 7000

MEDIA_EXTS = {
    ".mp4", ".mov", ".mkv", ".m4v", ".avi", ".webm",
    ".mp3", ".wav", ".m4a", ".aac", ".flac"
}

MODEL_CHOICES = ["tiny", "base", "small", "medium", "large-v2", "large-v3"]

LANG_CHOICES = [
    ("Auto", ""),
    ("Finska (fi)", "fi"),
    ("Svenska (sv)", "sv"),
    ("Engelska (en)", "en"),
]

PRESETS = [
    ("CPU – snabb (int8)", {"device": "cpu", "compute_type": "int8", "beam_size": 1}),
    ("CPU – noggrannare (int8_float32)", {"device": "cpu", "compute_type": "int8_float32", "beam_size": 3}),
    ("GPU – snabbast (float16)", {"device": "cuda", "compute_type": "float16", "beam_size": 1}),
    ("GPU – noggrannast (float16 + beam)", {"device": "cuda", "compute_type": "float16", "beam_size": 5}),
]

APP_TITLE = "Whisper Pro – SRT-generator"

PYTHON_DOWNLOAD_URL = "https://www.python.org/downloads/"
FFMPEG_DOWNLOAD_URL = "https://ffmpeg.org/download.html"
FASTER_WHISPER_URL = "https://pypi.org/project/faster-whisper/"


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def open_path(path: str):
    """
    Avaa tiedoston tai kansion käyttöjärjestelmän oletustavalla.
    """
    p = str(path)
    try:
        if os.name == "nt":
            os.startfile(p)
        elif sys.platform == "darwin":
            subprocess.run(["open", p], check=False)
        else:
            subprocess.run(["xdg-open", p], check=False)
    except Exception as e:
        raise RuntimeError(f"Polun avaaminen epäonnistui: {e}")


def open_url(url: str):
    try:
        webbrowser.open(url)
    except Exception:
        pass


def show_missing_dependency_dialog(title: str, message: str, url: str | None = None):
    """
    Näyttää virheilmoituksen ja voi avata lataussivun.
    """
    if url:
        ask = message + "\n\nVill du öppna nedladdningssidan nu?"
        if messagebox.askyesno(title, ask):
            open_url(url)
    else:
        messagebox.showerror(title, message)


def _best_two_line_split(words, max_len: int):
    best_i = None
    best_score = None
    for i in range(1, len(words)):
        left = " ".join(words[:i])
        right = " ".join(words[i:])
        if len(left) <= max_len and len(right) <= max_len:
            score = abs(len(left) - len(right))
            if best_score is None or score < best_score:
                best_score = score
                best_i = i
    return best_i


def two_line_chunk(text: str, max_len: int = MAX_LINE_LEN) -> tuple[str, str]:
    """
    Subtitle Edit -tyylinen 2-rivinen auto-break.
    Palauttaa (chunk, rest). Ei tiputa sanoja.
    Sisältää fallbackin erittäin pitkille sanoille / merkkijonoille.
    """
    text = clean_text(text)
    if not text:
        return "", ""

    if len(text) <= max_len:
        return text, ""

    words = text.split()

    split_i = _best_two_line_split(words, max_len)
    if split_i is not None:
        line1 = " ".join(words[:split_i])
        line2 = " ".join(words[split_i:])
        return f"{line1}\n{line2}", ""

    line1 = ""
    line2 = ""
    used = 0

    while used < len(words):
        w = words[used]
        cand = w if not line1 else f"{line1} {w}"
        if len(cand) <= max_len:
            line1 = cand
            used += 1
        else:
            break

    while used < len(words):
        w = words[used]
        cand = w if not line2 else f"{line2} {w}"
        if len(cand) <= max_len:
            line2 = cand
            used += 1
        else:
            break

    if used == 0:
        forced = text[:max_len].strip()
        rest = text[max_len:].strip()
        return forced, rest

    chunk = line1 + ("\n" + line2 if line2 else "")
    rest = " ".join(words[used:]).strip()
    return chunk, rest


def split_to_two_line_chunks(text: str, max_len: int = MAX_LINE_LEN) -> list[str]:
    parts = []
    rest = clean_text(text)

    safety = 0
    while rest:
        safety += 1
        if safety > 10000:
            raise RuntimeError("Tekstin chunkkaus jumittui turvallisuusrajaan.")

        chunk, new_rest = two_line_chunk(rest, max_len)

        if not chunk:
            break

        parts.append(chunk)

        if new_rest == rest:
            forced = rest[:max_len].strip()
            remainder = rest[max_len:].strip()
            if forced:
                parts[-1] = forced
                rest = remainder
            else:
                break
        else:
            rest = new_rest

    return parts


def required_ms_for_text(text: str) -> int:
    t = clean_text(text).replace("\n", " ")
    chars = len(t)
    if chars == 0:
        return MIN_DUR_MS
    return max(MIN_DUR_MS, int(math.ceil((chars / OPT_CPS) * 1000)))


def split_words_even(text: str, parts: int) -> list[str]:
    words = clean_text(text).split()
    if parts <= 1 or not words:
        return [clean_text(text)]

    n = len(words)
    out = []
    for i in range(parts):
        a = round(i * n / parts)
        b = round((i + 1) * n / parts)
        chunk = " ".join(words[a:b]).strip()
        if chunk:
            out.append(chunk)

    return out if out else [clean_text(text)]


def format_segments_for_srt(segments_list):
    """
    Palauttaa listan (start, end, text) sääntöjen mukaan.
    Lisää pienen suojan päällekkäisyyksiä vastaan.
    """
    out = []
    prev_end = 0.0

    for seg in segments_list:
        raw = clean_text(getattr(seg, "text", ""))
        if not raw:
            continue

        start = float(getattr(seg, "start", 0.0))
        end = float(getattr(seg, "end", start))
        dur_ms = int(max(0.0, end - start) * 1000)

        if dur_ms <= 0:
            dur_ms = MIN_DUR_MS
            end = start + dur_ms / 1000.0

        need_ms = required_ms_for_text(raw)
        parts_by_cps = max(1, int(math.ceil(need_ms / MAX_DUR_MS)))
        parts_by_time = max(1, int(math.ceil(dur_ms / MAX_DUR_MS)))

        chunks_by_lines = split_to_two_line_chunks(raw, MAX_LINE_LEN)
        parts_by_lines = len(chunks_by_lines)

        parts_min = max(parts_by_cps, parts_by_time, parts_by_lines, 1)

        if parts_by_lines < parts_min:
            even_word_parts = split_words_even(raw, parts_min)
            chunks = []
            for wp in even_word_parts:
                chunks.extend(split_to_two_line_chunks(wp, MAX_LINE_LEN))
        else:
            chunks = chunks_by_lines

        parts = max(1, len(chunks))

        required_total_ms = parts * MIN_DUR_MS
        total_ms = max(dur_ms, required_total_ms)

        step_ms = total_ms / parts
        step_ms = max(MIN_DUR_MS, min(step_ms, MAX_DUR_MS))

        cur_start = max(start, prev_end)

        for txt in chunks:
            s = cur_start
            e = s + step_ms / 1000.0

            actual_ms = int((e - s) * 1000)
            if actual_ms < MIN_DUR_MS:
                e = s + MIN_DUR_MS / 1000.0
            elif actual_ms > MAX_DUR_MS:
                e = s + MAX_DUR_MS / 1000.0

            out.append((s, e, txt))
            prev_end = e
            cur_start = e

    return out


def write_srt_rules(items, out_path: Path):
    def ts(seconds: float) -> str:
        ms = int(round(max(0.0, seconds) * 1000))
        h = ms // 3600000
        ms %= 3600000
        m = ms // 60000
        ms %= 60000
        s = ms // 1000
        ms %= 1000
        return f"{h:02}:{m:02}:{s:02},{ms:03}"

    lines = []
    for i, (start, end, text) in enumerate(items, 1):
        lines.append(str(i))
        lines.append(f"{ts(start)} --> {ts(end)}")
        lines.append(text)
        lines.append("")

    out_path.write_text("\n".join(lines), encoding="utf-8")


def list_media_files(path: Path):
    if path.is_file():
        return [path] if path.suffix.lower() in MEDIA_EXTS else []

    files = []
    for p in sorted(path.rglob("*")):
        if p.is_file() and p.suffix.lower() in MEDIA_EXTS:
            files.append(p)
    return files


try:
    from faster_whisper import WhisperModel
except Exception as e:
    WhisperModel = None
    _IMPORT_ERR = e


class WhisperProApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("860x590")

        self.msg_q = queue.Queue()
        self.worker_thread = None
        self.stop_flag = threading.Event()

        self.last_output_dir = None
        self.last_srt_path = None

        self._build_ui()
        self._center()
        self.after(120, self._poll_messages)

        if WhisperModel is None:
            show_missing_dependency_dialog(
                "Saknat bibliotek",
                "faster-whisper är inte installerat.\n\n"
                "Lösning:\n"
                "1. Installera Python 3.11\n"
                "2. Kör:\n"
                "   python -m pip install faster-whisper\n\n"
                f"Fel: {_IMPORT_ERR}",
                FASTER_WHISPER_URL,
            )

        if shutil.which("ffmpeg") is None:
            show_missing_dependency_dialog(
                "FFmpeg saknas",
                "FFmpeg verkar inte finnas i PATH.\n\n"
                "Vissa video- och ljudformat kan misslyckas utan FFmpeg.\n\n"
                "Rekommendation:\n"
                "Installera FFmpeg och starta sedan om programmet.\n\n"
                "Exempel i terminalen:\n"
                "winget install Gyan.FFmpeg",
                FFMPEG_DOWNLOAD_URL,
            )

    def _center(self):
        self.update_idletasks()
        w = self.winfo_width()
        h = self.winfo_height()
        x = (self.winfo_screenwidth() // 2) - (w // 2)
        y = (self.winfo_screenheight() // 2) - (h // 2)
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _build_ui(self):
        pad = 12
        root = ttk.Frame(self, padding=pad)
        root.pack(fill="both", expand=True)

        header = ttk.Label(root, text="Whisper Pro (SRT)", font=("Segoe UI", 16, "bold"))
        header.pack(anchor="w", pady=(0, 8))

        desc = ttk.Label(
            root,
            text="Välj video eller mapp. Välj språk + modell. Tryck “Skapa SRT”.\n"
                 "Efteråt kan du öppna SRT direkt för manuell radbrytning (Enter).",
        )
        desc.pack(anchor="w", pady=(0, 10))

        box = ttk.LabelFrame(root, text="Inmatning och inställningar")
        box.pack(fill="x", pady=(0, 12))

        self.path_var = tk.StringVar()
        self.mode_var = tk.StringVar(value="En fil")
        self.lang_var = tk.StringVar(value="")
        self.model_var = tk.StringVar(value="medium")
        self.preset_var = tk.StringVar(value=PRESETS[0][0])
        self.word_ts_var = tk.BooleanVar(value=False)
        self.vad_var = tk.BooleanVar(value=True)

        ttk.Label(box, text="Läge:").grid(row=0, column=0, sticky="w", padx=8, pady=6)
        ttk.Combobox(
            box,
            textvariable=self.mode_var,
            values=["En fil", "Mapp (batch)"],
            state="readonly",
            width=18
        ).grid(row=0, column=1, sticky="w", padx=8, pady=6)

        ttk.Label(box, text="Sökväg:").grid(row=1, column=0, sticky="w", padx=8, pady=6)
        ttk.Entry(box, textvariable=self.path_var, width=68).grid(
            row=1, column=1, columnspan=3, sticky="we", padx=8, pady=6
        )
        ttk.Button(box, text="Välj…", command=self._pick_path).grid(
            row=1, column=4, sticky="e", padx=8, pady=6
        )

        ttk.Label(box, text="Språk:").grid(row=2, column=0, sticky="w", padx=8, pady=6)
        self.lang_display = tk.StringVar(value=LANG_CHOICES[0][0])
        lang_combo = ttk.Combobox(
            box,
            textvariable=self.lang_display,
            values=[x[0] for x in LANG_CHOICES],
            state="readonly",
            width=28
        )
        lang_combo.grid(row=2, column=1, sticky="w", padx=8, pady=6)
        lang_combo.bind("<<ComboboxSelected>>", self._sync_lang_code)

        ttk.Label(box, text="Modell:").grid(row=2, column=2, sticky="w", padx=8, pady=6)
        ttk.Combobox(
            box,
            textvariable=self.model_var,
            values=MODEL_CHOICES,
            state="readonly",
            width=16
        ).grid(row=2, column=3, sticky="w", padx=8, pady=6)

        ttk.Label(box, text="Hastighet/kvalitet:").grid(row=3, column=0, sticky="w", padx=8, pady=6)
        ttk.Combobox(
            box,
            textvariable=self.preset_var,
            values=[p[0] for p in PRESETS],
            state="readonly",
            width=28
        ).grid(row=3, column=1, sticky="w", padx=8, pady=6)

        ttk.Checkbutton(
            box,
            text="VAD (filtrerar tysta partier vid igenkänning)",
            variable=self.vad_var
        ).grid(row=3, column=2, columnspan=2, sticky="w", padx=8, pady=6)

        ttk.Checkbutton(
            box,
            text="Word timestamps (långsammare)",
            variable=self.word_ts_var
        ).grid(row=4, column=1, sticky="w", padx=8, pady=6)

        for c in range(5):
            box.grid_columnconfigure(c, weight=1 if c in (1, 2, 3) else 0)

        actions = ttk.Frame(root)
        actions.pack(fill="x", pady=(0, 10))

        self.run_btn = ttk.Button(actions, text="Skapa SRT", command=self._run)
        self.run_btn.pack(side="left")

        self.stop_btn = ttk.Button(actions, text="Avbryt", command=self._stop, state="disabled")
        self.stop_btn.pack(side="left", padx=(8, 0))

        self.help_btn = ttk.Button(actions, text="Installationshjälp", command=self._show_install_help)
        self.help_btn.pack(side="left", padx=(8, 0))

        self.open_srt_btn = ttk.Button(
            actions,
            text="Öppna senaste SRT",
            command=self._open_last_srt,
            state="disabled"
        )
        self.open_srt_btn.pack(side="right", padx=(0, 8))

        self.open_btn = ttk.Button(
            actions,
            text="Öppna resultatmapp",
            command=self._open_output,
            state="disabled"
        )
        self.open_btn.pack(side="right")

        self.progress = ttk.Progressbar(root, mode="indeterminate")
        self.progress.pack(fill="x", pady=(0, 6))

        self.status_var = tk.StringVar(value="Klar.")
        ttk.Label(root, textvariable=self.status_var).pack(anchor="w", pady=(0, 8))

        log_frame = ttk.LabelFrame(root, text="Logg")
        log_frame.pack(fill="both", expand=True)

        self.log = tk.Text(log_frame, height=16, wrap="word")
        self.log.pack(fill="both", expand=True, padx=8, pady=8)
        self._log("Whisper Pro startat.")

    def _show_install_help(self):
        answer = messagebox.askyesno(
            "Installationshjälp",
            "Om programmet inte fungerar:\n\n"
            "1. Installera Python 3.11\n"
            "2. Installera faster-whisper:\n"
            "   python -m pip install faster-whisper\n"
            "3. Installera FFmpeg:\n"
            "   winget install Gyan.FFmpeg\n\n"
            "FFmpeg behövs för vissa videoformat.\n\n"
            "Vill du öppna Python-nedladdningssidan nu?"
        )
        if answer:
            open_url(PYTHON_DOWNLOAD_URL)

    def _sync_lang_code(self, _evt=None):
        label = self.lang_display.get()
        for disp, code in LANG_CHOICES:
            if disp == label:
                self.lang_var.set(code)
                return

    def _pick_path(self):
        if self.mode_var.get() == "Mapp (batch)":
            p = filedialog.askdirectory(title="Välj mapp")
        else:
            p = filedialog.askopenfilename(
                title="Välj media",
                filetypes=[
                    ("Media", "*.mp4 *.mov *.mkv *.m4v *.avi *.webm *.mp3 *.wav *.m4a *.aac *.flac"),
                    ("Alla filer", "*.*")
                ]
            )
        if p:
            self.path_var.set(p)

    def _open_output(self):
        if self.last_output_dir and Path(self.last_output_dir).exists():
            try:
                open_path(self.last_output_dir)
            except Exception as e:
                messagebox.showerror("Fel", str(e))

    def _open_last_srt(self):
        if self.last_srt_path and Path(self.last_srt_path).exists():
            try:
                open_path(self.last_srt_path)
            except Exception as e:
                messagebox.showerror("Fel", str(e))
        else:
            messagebox.showinfo("Info", "Ingen SRT-fil ännu. Skapa en SRT först.")

    def _stop(self):
        self.stop_flag.set()
        self._log("Avbrytning begärd…")

    def _set_running(self, running: bool):
        self.run_btn.config(state="disabled" if running else "normal")
        self.stop_btn.config(state="normal" if running else "disabled")
        self.help_btn.config(state="disabled" if running else "normal")
        self.open_btn.config(state="disabled" if running else ("normal" if self.last_output_dir else "disabled"))
        self.open_srt_btn.config(state="disabled" if running else ("normal" if self.last_srt_path else "disabled"))

        if running:
            self.progress.start(10)
        else:
            self.progress.stop()

    def _log(self, msg: str):
        ts = time.strftime("%H:%M:%S")
        self.log.insert("end", f"[{ts}] {msg}\n")
        self.log.see("end")

    def _poll_messages(self):
        try:
            while True:
                kind, payload = self.msg_q.get_nowait()
                if kind == "log":
                    self._log(payload)
                elif kind == "status":
                    self.status_var.set(payload)
                elif kind == "done":
                    self._set_running(False)
                    self.last_output_dir = payload
                    self.open_btn.config(state="normal" if payload else "disabled")
                    self.open_srt_btn.config(state="normal" if self.last_srt_path else "disabled")
                    self.status_var.set("Klar.")
                elif kind == "error":
                    self._set_running(False)
                    messagebox.showerror("Fel", payload)
        except queue.Empty:
            pass

        self.after(120, self._poll_messages)

    def _run(self):
        if WhisperModel is None:
            show_missing_dependency_dialog(
                "Fel",
                "faster-whisper saknas.\n\n"
                "Installera paketet med:\n"
                "python -m pip install faster-whisper",
                FASTER_WHISPER_URL,
            )
            return

        path = self.path_var.get().strip()
        if not path:
            messagebox.showerror("Fel", "Välj fil eller mapp.")
            return

        p = Path(path)
        if not p.exists():
            messagebox.showerror("Fel", "Sökvägen finns inte.")
            return

        files = list_media_files(p)
        if not files:
            messagebox.showerror("Fel", "Inga mediafiler hittades.")
            return

        self.stop_flag.clear()
        self._set_running(True)
        self.msg_q.put(("status", f"Bearbetar {len(files)} fil(er)…"))

        self.worker_thread = threading.Thread(target=self._worker, args=(files,), daemon=True)
        self.worker_thread.start()

    def _worker(self, files):
        try:
            model_name = self.model_var.get().strip()
            preset_name = self.preset_var.get()
            preset = dict(next(p[1] for p in PRESETS if p[0] == preset_name))

            beam_size = int(preset.pop("beam_size", 1))
            device = preset.get("device", "cpu")
            compute_type = preset.get("compute_type", "int8")

            self.msg_q.put(("log", f"Modell: {model_name}"))
            self.msg_q.put(("log", f"Preset: {preset_name} (device={device}, compute={compute_type}, beam={beam_size})"))
            self.msg_q.put(("log", f"Språk: {'auto' if self.lang_var.get() == '' else self.lang_var.get()}"))
            self.msg_q.put(("log", "Första körningen laddar modellen automatiskt (kan ta en stund)."))

            try:
                model = WhisperModel(model_name, device=device, compute_type=compute_type)
            except Exception as e:
                self.msg_q.put(("log", f"Vald enhet misslyckades ({e}). Faller tillbaka till CPU/int8…"))
                model = WhisperModel(model_name, device="cpu", compute_type="int8")

            out_dir = str(files[0].parent)

            for idx, f in enumerate(files, start=1):
                if self.stop_flag.is_set():
                    self.msg_q.put(("log", "Avbruten av användaren."))
                    break

                self.msg_q.put(("status", f"{idx}/{len(files)}: {f.name}"))
                self.msg_q.put(("log", f"Startar: {f}"))

                language = self.lang_var.get() or None
                vad_filter = bool(self.vad_var.get())
                word_ts = bool(self.word_ts_var.get())

                segments, info = model.transcribe(
                    str(f),
                    language=language,
                    beam_size=beam_size,
                    vad_filter=vad_filter,
                    word_timestamps=word_ts,
                    no_repeat_ngram_size=3,
                    condition_on_previous_text=False,
                )

                segments_list = list(segments)

                try:
                    detected_lang = getattr(info, "language", None)
                    lang_prob = getattr(info, "language_probability", None)
                    if detected_lang:
                        if lang_prob is not None:
                            self.msg_q.put(("log", f"Tunnistettu kieli: {detected_lang} ({lang_prob:.2f})"))
                        else:
                            self.msg_q.put(("log", f"Tunnistettu kieli: {detected_lang}"))
                except Exception:
                    pass

                out_path = f.with_suffix(".srt")
                items = format_segments_for_srt(segments_list)
                write_srt_rules(items, out_path)

                self.last_srt_path = str(out_path)

                self.msg_q.put(("log", f"Klar SRT: {out_path.name}"))
                out_dir = str(out_path.parent)

            self.msg_q.put(("done", out_dir))

        except Exception as e:
            msg = str(e).lower()

            if "ffmpeg" in msg:
                self.msg_q.put((
                    "error",
                    "FFmpeg saknas eller kunde inte användas.\n\n"
                    "Installera FFmpeg och försök igen.\n\n"
                    "Exempel i terminalen:\n"
                    "winget install Gyan.FFmpeg"
                ))
            elif "no module named" in msg and "faster_whisper" in msg:
                self.msg_q.put((
                    "error",
                    "faster-whisper saknas.\n\n"
                    "Installera paketet med:\n"
                    "python -m pip install faster-whisper"
                ))
            else:
                self.msg_q.put(("error", f"{type(e).__name__}: {e}"))


if __name__ == "__main__":
    app = WhisperProApp()
    app.mainloop()