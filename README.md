# Dictation

Local, private speech-to-text for Windows: hold a hotkey, speak, and the text is
typed into whichever window is active. Transcription runs on your own GPU with
[faster-whisper](https://github.com/SYSTRAN/faster-whisper); no audio leaves the PC.

**Status: milestone 1** (hotkey → record → transcribe → type). It runs in a
console window for now; the tray icon, live pause-based dictation, spoken
commands, vocabulary, corrections and shortcut phrases come in later milestones.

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
3. Start it:

   ```bash
   python -m dictation
   ```

The first start downloads the speech model (about 1.6 GB). When it prints
"Model ready on CUDA", click into any text field, hold **Ctrl+Shift+Space**,
speak, and release. Each phrase is also printed in the console with how long it
took to transcribe. Press Ctrl+C in the console to exit.

If it prints a warning and "Model ready on CPU", the GPU libraries did not
load; please report the warning text.

## Settings

Settings live in `%APPDATA%\Dictation\config.json`, created on first run.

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
phrases are listed under `spoken_commands` in `config.json`, and you can add,
change or remove them there (restart the app afterwards). The defaults are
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

See [TODO.md](TODO.md) for what is planned next.

## Development

```bash
pip install pytest numpy
```
```bash
python -m pytest
```

The tests cover the hotkey logic, text clean-up, keystroke generation, audio
buffering and settings; they run on any OS.
