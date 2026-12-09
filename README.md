# Dictation

Local, private speech-to-text for Windows: hold a hotkey, speak, and the text is
typed into whichever window is active. Transcription runs on your own GPU with
[faster-whisper](https://github.com/SYSTRAN/faster-whisper); no audio leaves the PC.

**Status: milestone 2** (tray app). Live pause-based dictation, vocabulary,
corrections, shortcut phrases and macros come in later milestones; see
[TODO.md](TODO.md).

## Setup (Windows, NVIDIA GPU)

1. Install [Python 3.11 or 3.12](https://www.python.org/downloads/) and a current NVIDIA driver.
2. In a terminal opened in this folder:

   ```bash
   python -m venv .venv
   ```
   ```bash
   .venv\Scripts\activate
   ```
   ```bash
   pip install -r requirements.txt
   ```
3. Start it by double-clicking **`Dictation.bat`**.

A microphone icon appears in the notification area (on Windows 11 it may be
under the `^` arrow; drag it onto the taskbar to keep it visible). The first
start downloads the speech model (about 1.6 GB), during which the icon is amber.

| Icon | Meaning |
|---|---|
| Green | On and ready: hold **Ctrl+Shift+Space**, speak, release |
| Red | Listening |
| Amber | Loading the model, or transcribing |
| Grey, struck through | Off, or something went wrong |

Left-click the icon to turn dictation on or off. Right-click for the menu:
on/off, hotkey mode, start with Windows, settings, open the log, and exit.
While dictation is off the hotkey is released and the microphone is closed.

Problems are shown as a notification and written to
`%APPDATA%\Dictation\dictation.log`. The log records timings, never what you said.

To run in a console instead, which prints each phrase as it is transcribed:

```bash
python -m dictation --console
```

If a notification says the GPU could not be used, the details are in the log.

## Settings

Right-click the tray icon and choose **Settings…**. Changes apply as soon as
you press Save; no restart is needed.

The settings are stored in `%APPDATA%\Dictation\config.json`, created on first
run, which can also be edited by hand (restart the app afterwards):

| Setting | Default | Meaning |
|---|---|---|
| `hotkey` | `ctrl+shift+space` | Modifiers plus one key, e.g. `f9`, `ctrl+alt+d` |
| `mode` | `hold` | `hold` = talk while held; `toggle` = press to start, press to stop |
| `model` | `large-v3-turbo` | Any faster-whisper model name |
| `device` / `compute_type` | `cuda` / `float16` | Use `cpu` / `int8` without an NVIDIA GPU |
| `language` | `en` | Language code, or `""` to auto-detect |
| `punctuation` | `auto` | `auto` = the model punctuates; `spoken` = you say the punctuation (see below) |
| `input_device` | `null` | Microphone name or number from `python -m dictation --list-devices` |
| `keep_mic_open` | `true` | Keeps the microphone open so the first word is never clipped |
| `beep` | `true` | Short tones when recording starts and stops |

## Spoken punctuation

With `"punctuation": "spoken"` nothing is punctuated unless you say it. The
phrases are on the **Spoken commands** tab of the settings window, where you
can add, change or remove them (in `config.json` they are under `spoken_commands`). The defaults are
"comma", "full stop", "question mark", "exclamation point" / "exclamation mark",
"colon", "semicolon", "new line" and "new paragraph".

```json
"spoken_commands": {
  "comma": ",",
  "full stop": ".",
  "new line": "\n"
}
```

The left side is what you say, the right side is what gets typed (`\n` is
Enter). Closing punctuation attaches to the word before it and opening
brackets to the word after. The next word is capitalised after anything ending in `.`, `?` or `!`
and after a new paragraph.

- A command phrase is always converted, so pick phrases you would not otherwise say.
- A name at the very start of a phrase can lose its capital mid-sentence.
- Say punctuation in the same breath as the words before it; said on its own
  after releasing the hotkey, it is typed after a space.

## Known limits

- Windows running as administrator ignore the typing unless this app is also run as administrator.
- Text appears after you release the hotkey, not while you speak.

## Development

```bash
pip install pytest numpy PySide6-Essentials
```
```bash
python -m pytest
```

The tests cover the hotkey logic, text clean-up, keystroke generation, audio
buffering, settings, the dictation controller and the tray menu, using
stand-ins for the microphone, model and keyboard; they run on any OS.
