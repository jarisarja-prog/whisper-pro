# Whisper Pro – SRT Generator

Simple Windows GUI tool for generating SRT subtitles using faster-whisper.

![Screenshot](screenshot.png)

---

## 🚀 Features

* Easy-to-use GUI (no command line needed)
* Supports video and audio files
* Automatic subtitle splitting (2-line format)
* Adjustable speed/quality presets
* Opens generated SRT directly
* Built-in installation help

---

## 📥 Download

👉 Download the latest version here:
**Releases → https://github.com/jarisarja-prog/whisper-pro/releases**

Download the `.exe` file and run it.

---

## ⚙️ Requirements

* Windows 10 or newer
* No Python installation required

### ⚠️ Important: FFmpeg

Some media formats require **FFmpeg**.

If the app does not work, install FFmpeg:

```bash
winget install Gyan.FFmpeg
```

Then restart the app.

---

## ⚠️ Windows Security Warning

Because this is a new unsigned application, Windows may show a warning:

**“Windows protected your PC”**

If that happens:

1. Click **More info**
2. Click **Run anyway**

This is normal for new open-source apps.

---

## 🧠 How it works

* Uses **faster-whisper** for speech recognition
* Automatically formats subtitles into readable 2-line blocks
* Adjusts timing for optimal reading speed

---

## 🛠️ Usage

1. Open the app
2. Select a video or folder
3. Choose language and model
4. Click **Skapa SRT**
5. Open the generated subtitle file

---

## ❗ Troubleshooting

### App does not start

* Try installing FFmpeg
* Run as administrator

### No subtitles generated

* Check that the file contains speech
* Try a different model (e.g. "medium")

---

## 📄 License

Free to use for personal and educational purposes.

---

## 👤 Author

Created by Jari

🤖 Development note

This project was developed with the help of AI tools (ChatGPT).

The idea, testing, and overall design decisions were made by the author.