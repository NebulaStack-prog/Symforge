# Symforge

<img src="SF.png" width="200" alt="Symforge emblem">

> Forge art from symbols.

| Project Information | Details |
|---|---|
| Project ID | NS-025 |
| Direction | Infotech |
| Development Phase | Phase III |
| Version | v0.2.1 |
| Platform | Desktop (Windows / Linux) |
| Language | Python |
| Status | Functional MVP — Windows release available |

> [![CI/CD](https://github.com/NebulaStack-prog/Symforge/actions/workflows/ci.yml/badge.svg)](https://github.com/NebulaStack-prog/Symforge/actions/workflows/ci.yml)

## 📖 Overview

**Symforge** is a desktop studio for creating, editing and animating ASCII art within the NESTIMS ecosystem. It converts images and videos into editable grids of real ASCII characters with individual foreground and background colors, rather than simply applying a visual filter.

The application works locally and does not require an AI service or a dedicated GPU. Its modular rendering engine is designed for efficient CPU-based processing.

## 📋 Key Features

- Color image conversion with local glyph-shape matching, automatic aspect ratio and adjustable contrast

- Five conversion modes: detailed color, color on black, monochrome, green terminal and existing ASCII artwork

- Import of video and GIF animations (bounded to 240 frames and 12 FPS)

- Editable layers, per-cell characters, RGB colors and transparency

- Animation preview, playback timeline, undo and redo

- Sway, wave, twinkle, pulse, snow, rain, rotation and reveal effects

- Two editable examples: Digital Bloom and Digital Winter

- Native `.nsa` projects and export to PNG, GIF, MP4, SVG, TXT and standalone Python scripts

- Russian-language interface and command-line rendering

## 🖥 Interface

| Section | Description |
|---|---|
| Import | Convert an image, GIF or video into an ASCII grid |
| Layers | Manage editable objects and their visibility |
| Animation | Apply an effect and adjust motion parameters |
| Brush | Edit individual symbols and colors |
| Project | Configure cell size, font, frame rate and duration |
| Export | Save a project or render it in a supported format |

## 🗂 Architecture

| Module | Purpose |
|---|---|
| `main.py` | GUI and command-line entry point |
| `studio/model.py` | Grid, layer, effect and project storage |
| `studio/converter.py` | Image, GIF and video conversion |
| `studio/render.py` | Cached CPU renderer and animation effects |
| `studio/procedural.py` | Experimental mathematical generators |
| `studio/export.py` | Image, video, text and Python export |
| `studio/ui.py` | PySide6 desktop interface |
| `examples/` | Editable ASCII projects |
| `tests/` | Automated tests |

## 🛠 Technology Stack

- Python 3.11–3.12
- PySide6
- NumPy
- Pillow
- OpenCV
- FFmpeg (imageio-ffmpeg)
- PyInstaller
- pytest / GitHub Actions

## 💾 Installation

- Download the Windows executable from Releases: [more...](https://github.com/NebulaStack-prog/Symforge/releases)

- Download the current single-file release: [Symforge.exe — v0.2.1](https://github.com/NebulaStack-prog/Symforge/releases/download/v0.2.1/Symforge.exe)

- Or run with Python original source code: [more...](main.py)

### Run from source

Python 3.12 is recommended.

```bash
git clone https://github.com/NebulaStack-prog/Symforge.git
cd Symforge
python -m pip install -r requirements.txt
python main.py
```

On Windows, `run_windows.bat` creates a virtual environment and starts the studio.

### Build a single Windows executable

From the repository root on Windows:

```powershell
python -m pip install -r requirements-dev.txt
python -m PyInstaller --clean --noconfirm --onefile --windowed --name Symforge --collect-all imageio_ffmpeg --add-data "studio;studio" --add-data "examples;examples" main.py
```

The resulting executable is `dist/Symforge.exe`. The existing `build_windows.bat` and CI workflow use the directory-based (`--onedir`) build instead; that build requires the entire `dist/Symforge/` directory.

## 📤 Export Formats

| Format | Output |
|---|---|
| NSA | Editable native project |
| PNG | Rendered image |
| GIF / MP4 | Animation or video |
| SVG | Base-frame vector characters without effects |
| TXT | Base-frame monochrome ASCII text |
| PY | Standalone player (requires NumPy, Pillow and Tkinter) |

## 📖 Development Scope

Symforge is a functional MVP. Release v0.2.1 provides a single-file Windows executable. Automatic object segmentation, keyframe animation, GPU acceleration and a language switch are not implemented. The current source-based application also supports Linux.

## 📸 Screenshots (Old version)

![](SF_1.png)

![](SF_2.png)

![](SF_3.png)

## 📸 Screenshots (Last version)

![](SF1.png)

![](SF2.png)

![](SF3.png)

© NESTIMS
