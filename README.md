# Whisper Pro – SRT Generator
![Whisper Pro](screenshot.png)
Simple GUI tool for generating SRT subtitles using faster-whisper.

## 🚀 Features

* GUI (no command line needed)
* Supports video and audio files
* Automatic subtitle splitting (2-line format)
* Adjustable speed/quality presets
* Batch processing (folder support)
* Works on CPU (GPU optional)

## 🧠 Built with

* Python
* faster-whisper
* tkinter

## 📦 Installation

### 1. Install Python (recommended 3.11)

https://www.python.org/downloads/

### 2. Clone repository

```
git clone https://github.com/YOURNAME/whisper-pro.git
cd whisper-pro
```

### 3. Create virtual environment

```
py -3.11 -m venv .venv
.\.venv\Scripts\activate
```

### 4. Install dependencies

```
pip install faster-whisper
```

## ▶️ Run

```
python whisper_gui_pro.py
```

## 📁 Output

* Generates `.srt` file in same folder as media

## ⚠️ Notes

* First run may take longer (model download)
* FFmpeg is required for some video formats

## 💡 Use cases

* YouTube subtitles
* Course material
* Interviews
* Podcasts

## 📸 Screenshot

(Add screenshot here)

## 🧑‍💻 Author

Jari

---

Built to solve a real problem: fast and simple subtitle generation.
