# Interpreter App

Real-time, **fully local** speech interpreter (Spanish ⇄ English) — no cloud, no
per-minute fees. It captures the audio of any browser tab, window or screen,
transcribes it with Whisper, translates it, and shows live bilingual captions in
a clean web UI.

Two editions are included, each tuned for different hardware:

| Edition | Folder | STT engine | GPU |
|---|---|---|---|
| **CUDA** (NVIDIA) | repo root | faster-whisper `large-v3` | NVIDIA / CUDA 12.x |
| **Legion Go** (AMD) | [`legiongo/`](legiongo/) | whisper.cpp `large-v3-turbo` (Vulkan) | AMD Radeon 780M (RDNA3) |

---

## Features

- **Browser screen-audio capture** via `getDisplayMedia` — the interpreter's
  microphone is **never** accessed.
- **Live captions**: provisional text updates as the speaker talks, then a larger
  final paragraph is committed on a natural pause (silence-based segmentation).
- **Bilingual UI** matching a modern SaaS look (Inter, light theme, cards).
- ES → EN uses Whisper's built-in translate task; EN → ES uses MarianMT
  (`opus-mt-tc-big-en-es`).
- One-click **Windows installer** (Inno Setup) that bootstraps everything.

## Architecture

```
Browser (getDisplayMedia → 16 kHz PCM)
   → POST /api/audio (every 250 ms)
   → SmartAccumulator (silence-based segmentation: partials + final paragraphs)
   → Whisper (CUDA: faster-whisper | Legion Go: whisper.cpp + Vulkan server)
   → Translation (Whisper translate ES→EN | MarianMT EN→ES)
   → shared_state → Gradio Timer (1 s) → live bilingual captions
```

| File | Role |
|---|---|
| `main.py` | FastAPI app, audio pipeline, model orchestration |
| `transcriber.py` | Whisper wrapper (CUDA edition) |
| `translator.py` | MarianMT EN→ES wrapper |
| `ui.py` | Gradio UI + injected CSS/JS (screen-share capture) |
| `state.py` | Thread-safe shared state |
| `launcher.py` | Installer/launcher (bootstraps Python + deps + models) |

## Running from source (CUDA edition)

```bat
setup.bat        :: creates venv, installs CUDA PyTorch + deps, launches
```
Then open <http://localhost:7860>, click **Share Screen + Audio**, pick a tab and
enable *Share tab audio*.

Requirements: Windows 10/11, NVIDIA GPU (CUDA 12.x), Chrome/Edge, internet for the
first-run model download (~4 GB).

## Legion Go edition (AMD GPU)

The Lenovo Legion Go has an AMD Radeon 780M (no CUDA), so STT runs through
**whisper.cpp with the Vulkan backend** (model kept warm in a local
`whisper-server` process). See [`legiongo/`](legiongo/).

> The Vulkan binaries (`whispercpp/*.exe`, `*.dll`) are third-party
> redistributables from
> [jerryshell/whisper.cpp-windows-vulkan-bin](https://github.com/jerryshell/whisper.cpp-windows-vulkan-bin)
> and are not committed here; the build scripts/installer bundle them.

## Building the installers

```bat
build_exe.bat            :: PyInstaller → dist\Interpreter App.exe
build_installer.bat      :: Inno Setup  → installer\Interpreter App Setup.exe
```
Legion Go: `legiongo\build_installer_legiongo.bat`.

## Tech stack

Python · FastAPI · Gradio · faster-whisper / whisper.cpp (Vulkan) ·
Transformers (MarianMT) · PyTorch · PyInstaller · Inno Setup

---

Built by [Starlin Vilorio](https://starlinit.com) · [GitHub](https://github.com/StarlinVilorio)
