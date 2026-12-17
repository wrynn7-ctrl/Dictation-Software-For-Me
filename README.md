# Dictation

Local, private speech-to-text for Windows: hold a hotkey, speak, and the text is
typed into whichever window is active. Transcription runs on your own GPU with
[faster-whisper](https://github.com/SYSTRAN/faster-whisper); no audio leaves the PC.

**Status: milestone 8.** There are two editions, built from the same code:

- **One-computer edition**: everything happens on this PC. It contains no
  server or network features at all.
- **Networked edition**: the same app, plus the option to send speech to a
  [dictation server](#dictation-server) on another machine in your home.

See [Installer](#installer) for building each, [TODO.md](TODO.md) for what is planned, and
[TEST-DRIVE.md](TEST-DRIVE.md) for the checks still to be done by hand.
[DEPLOY.md](DEPLOY.md) says what the dictation server needs from the machine it runs on.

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
| Blue | Asleep: listening only for "wake up" |
| Grey, struck through | Off, or something went wrong |

Left-click the icon to turn dictation on or off. Right-click for the menu:
on/off, hotkey mode, start with Windows, settings, macros, open the log, and exit.
While dictation is off the hotkey is released and the microphone is closed.

Problems are shown in the app's own pop-up in the corner of the screen (so
Windows' Do Not Disturb cannot hide them; click it to close it) and written to
`%APPDATA%\Dictation\dictation.log`. The log records timings, never what you said.

To run in a console instead, which prints each phrase as it is transcribed:

```bash
python -m dictation --console
```

If a notification says the GPU could not be used, the details are in the log.

## Ways to dictate

Choose one under **Hotkey mode** in the tray menu or the settings window.

| Mode | How it works |
|---|---|
| Hold to talk | Hold the hotkey, speak, release; the text is typed on release |
| Press to start, press again to type | Press, speak for as long as you like, press again |
| Continuous | Press once to start listening. Each phrase is typed when you pause. Press again to stop |
| Press once | Press, speak, and stop talking: the phrase is typed at your first pause and the microphone closes by itself. Press again for the next one |

In the continuous and press-once modes the length of pause that ends a phrase
is adjustable (default 0.7 seconds). Shorter feels faster but may split a
sentence in two.

### Status window

Tick **Show status window** in the tray menu (or on the General tab) for a
small box on screen that says Listening, Transcribing or Asleep. It is off
unless you ask for it, hides itself while nothing is happening, and never
takes the keyboard away from the window you are dictating into. Drag it
anywhere and it stays there; double-click it to hide it again.

### Other General options

- **End short phrases with a full stop** (on). Untick it and a phrase of four
  words or fewer is typed without the full stop the speech model adds
  ("John Smith" rather than "John Smith."), which suits names and search
  boxes. Capital letters are kept either way, and it has no effect in
  "Spoken only" punctuation.
- **Type more slowly** (off; 10 ms per character when on). For programs that
  lose letters when text arrives at full speed, such as some remote desktops
  and web forms. At 10 ms a 100-character sentence takes about a second.

### Numbers

Speech models choose for themselves whether to write "three" or "3". Settings
> General > **Numbers** makes it consistent:

- **As the speech model writes them** (the default): nothing is changed.
- **Always as digits**: "three clients" is typed as "3 clients", "twenty-five"
  as "25", "nineteen ninety nine" as "1999", "three point five" as "3.5".
- **Always as Roman numerals**: "chapter three" is typed as "Chapter III".
  This covers 1 to 3999; zero and decimals stay as words.

To type a number as a word, say the literal word first, the same way as for
punctuation: "word three" types "three". A lone "one" that is not a count is
left alone ("no one", "the one", "one of them"). Ordinals ("third") and times
the model writes itself ("10:30") are not changed.

## Voice commands

Say one of these on its own, with a pause before and after, and it is obeyed
instead of typed. The phrases can be changed, or switched off, on the
**Voice commands** tab of the settings window.

| Say | What happens |
|---|---|
| "scratch that" | Deletes the last phrase typed. Say it again to delete the one before |
| "go to sleep" | Continuous mode: keeps listening but types nothing |
| "wake up" | Starts typing again |
| "stop listening" | Continuous mode: closes the microphone; press the hotkey to resume |
| "correct that" | Opens a box to fix the last phrase (see Corrections) |
| "add word" | Opens a box to teach a new word (see Vocabulary) |

**Command word.** If your work uses these phrases as ordinary words, tick
"Only obey commands that start with" on the Voice commands tab and choose a
word or phrase, e.g. "computer". Then only "computer scratch that" is obeyed and
plain "scratch that" is typed as text. Spoken punctuation and shortcuts are not
affected.

**Alternatives.** Anywhere you enter a phrase to be heard (voice commands,
shortcuts, pronunciations, spoken punctuation, macros) you can list several
ways it might be heard, separated by `|`. For example a pronunciation rule
"liza | lies uh" → "Lyza", or the command "add word | edward".

**What it heard.** The tray menu's **What it heard…** shows the last phrases
exactly as the speech model heard them and what was done with each. Use it
when a command or macro does not trigger: the phrase must match word for word.
**Copy all** and **Save to file…** export the list, for example to send when
reporting a problem. Otherwise it is kept in memory only and never saved.

"Scratch that" presses Backspace once per character, so it only works properly
if the cursor is still at the end of what was dictated.

While asleep, speech is still transcribed on your PC to listen for the wake
phrase, but nothing is typed or kept.

## Shortcut phrases

On the **Shortcuts** tab, pair a short phrase with the full text it stands for.
Say the phrase, in any mode and anywhere in a sentence, and the full text is
typed in its place. For example "location statement" →
"Client verified to be at home, provider provided treatment in a private office."

Matching ignores capitals and punctuation but the words must match exactly, so
choose phrases the model hears reliably and that you would not say otherwise.
"Scratch that" removes a whole expansion in one go.

## Vocabulary and pronunciations

The **Vocabulary** tab has two parts:

- **Words to listen out for**: names and jargon, spelled as they should be
  written. The speech model is nudged toward them when it hears something
  similar. Keep the list short.
- **Pronunciations and fixes**: "when it hears X, write Y" rules, applied to
  everything dictated. Use these for words not said the way they are spelled
  ("shavon" → "Siobhan") or that should always be written a certain way
  ("e m d r" → "EMDR").

Saying "add word" opens a small box that adds to both at once.

## Corrections

Say "correct that" straight after a phrase comes out wrong. A box opens with
the phrase; fix it and press Enter, and the text in your document is replaced.
If you changed a single word or run of words, a tick box offers to remember it
as a pronunciation rule; it is off by default so that one-off fixes such as
"there" → "their" do not become permanent.

Dictation is paused while the box is open. As with "scratch that", the
replacement only works if the cursor is still at the end of the phrase.

## Macros

A macro is a spoken phrase that carries out a list of steps. Right-click the
tray icon and choose **Macros…** to add or edit them. Each step is one of:

| Step | Example |
|---|---|
| Type text | any text; `\n` is the Enter key |
| Press keys | `ctrl+s`, `alt+f4`, `win+r`, `enter` |
| Open | a program, file, folder or web address, e.g. `chrome` |
| Wait | a number of seconds, to let a program catch up |

Say the phrase on its own, with a pause before and after. If the command word
is switched on, macros need it too.

Opening a program that has not finished starting will swallow the steps that
follow, so put a Wait step after an Open step before typing or pressing keys.
To open a web page, one Open step is enough: `chrome https://mail.google.com`,
or just the address to use your default browser. The editor's **Test in 3
seconds** button runs the steps without saving, which shows whether a problem
is in the steps or in how the phrase is heard.

**Protection.** Macros can do real damage if someone changes them, so:

- Saving any change needs the macro passphrase. Dictating and running macros never do.
- The first time you save, Windows asks for administrator approval once. This
  stores the key used to check your macros where it cannot be changed without
  that approval.
- At every start the macro file is checked against that key. If it was changed
  outside the app in any way, no macro runs and a warning is shown.
- A forgotten passphrase cannot be recovered. **Reset** deletes all macros and
  lets you choose a new one.

Macros are stored per PC in `%APPDATA%\Dictation\macros.json`.

Until the app is installed somewhere that needs administrator approval to
modify (planned), someone who can change the program's own files could remove
the check.

## Settings

Right-click the tray icon and choose **Settings…**. Changes apply as soon as
you press Save; no restart is needed.

The settings are stored in `%APPDATA%\Dictation\config.json`, created on first
run, which can also be edited by hand (restart the app afterwards):

| Setting | Default | Meaning |
|---|---|---|
| `hotkey` | `ctrl+shift+space` | Modifiers plus one key, e.g. `f9`, `ctrl+alt+d` |
| `mode` | `hold` | `hold`, `toggle`, `continuous` or `pause` (see Ways to dictate) |
| `pause_seconds` | `0.7` | Continuous and press-once modes: quiet time that ends a phrase |
| `model` | `large-v3-turbo` | Any faster-whisper model name |
| `device` / `compute_type` | `cuda` / `float16` | Use `cpu` / `int8` without an NVIDIA GPU |
| `language` | `en` | Language code, or `""` to auto-detect |
| `punctuation` | `auto` | `auto`, `spoken` or `both` (see Spoken punctuation) |
| `input_device` | `null` | Microphone name or number from `python -m dictation --list-devices` |
| `keep_mic_open` | `true` | Keeps the microphone open so the first word is never clipped |
| `beep` | `true` | Short tones when recording starts and stops |
| `status_window` | `false` | The on-screen status window; `status_window_pos` remembers where you dragged it |
| `short_phrase_stop` | `true` | `false` drops the full stop from phrases of four words or fewer |
| `typing_delay_enabled` / `typing_delay_ms` | `false` / `10` | Wait after each character typed |

## Spoken punctuation

The **Punctuation** setting on the General tab has three choices:

| Choice | What you get |
|---|---|
| Automatic | The model punctuates; punctuation words you say are typed as words |
| Spoken only | Nothing is punctuated unless you say it |
| Automatic, and spoken words too | The model punctuates, and "question mark", "new line" etc. are obeyed as well |

The
phrases are on the **Spoken punctuation** tab of the settings window, where you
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

- To type a punctuation word itself, say "word" first: "word comma" types
  "comma". This can be switched off, or the word changed, below the table.
- A name at the very start of a phrase can lose its capital mid-sentence.
- Say punctuation in the same breath as the words before it; said on its own
  after releasing the hotkey, it is typed after a space.

## Installer

To turn the project into an ordinary installed program:

1. Install [Inno Setup 6](https://jrsoftware.org/isdl.php) (free), once.
2. Build the edition you want (each takes several minutes and is over 1 GB,
   because it carries the NVIDIA GPU libraries):
   - One-computer edition: double-click `build.bat`. Result: `dist\DictationSetup.exe`
   - Networked edition: in a command window in the project folder, run
     `build.bat networked`. Result: `dist\DictationNetworkedSetup.exe`
3. Exit the running copy from the tray, then run the installer.

Both editions install to the same place and use the same settings, so
installing one replaces the other and nothing is lost. If you go from
networked back to one-computer, the app simply uses this PC's own model again.
Running from the project folder (`Dictation.bat`) gives the networked edition.

The program goes into `C:\Program Files\Dictation` unless you pick another
folder (the installer asks every time), with its own icon, a Start-menu entry
and an uninstaller. Program Files is the safer choice, for the reason below. Your settings, shortcuts and macros are kept where they
already are (`%APPDATA%\Dictation`), so installing, updating or uninstalling
does not touch them.

**Starting with Windows.** Dictation starts by itself when you sign in to
Windows (on Linux, when you log in). This is on unless you switch it off, with
the tick box at the top of Settings > General or "Start with Windows" in the
tray menu. Each time the app starts with the setting on it rewrites the
start-up entry, so it always points at the copy you are using. The choice is
kept per computer and is not shared through the server.

If the copy you run is on a drive other than the Windows one (for example a
BitLocker drive you unlock by hand after signing in), the app puts a small
waiting script in `%APPDATA%\Dictation` and starts that instead. It checks
every five seconds for up to twelve hours and starts Dictation as soon as the
drive is unlocked.

Installing matters for macro protection: files in Program Files cannot be
changed without administrator approval, so the tamper check itself cannot be
quietly removed.

`build.bat` checks the finished build before making the installer. You can
run the same check on an installed copy:

```bat
"C:\Program Files\Dictation\Dictation.exe" --self-test "%TEMP%\dictation-check.txt"
```

## Speech engines

Chosen per computer in Settings > Advanced > **Engine**.

| Engine | Best for | Notes |
|---|---|---|
| **Whisper** (default) | A computer with an NVIDIA card | Can be taught words (the Vocabulary list). Slow without an NVIDIA card. 1.6 GB download. |
| **Parakeet, English** | A computer without an NVIDIA card | About five times quicker than Whisper on a processor alone, with similar accuracy. 0.6 GB download. |
| **Parakeet, 25 European languages** | The same, for other languages | Detects the language itself. |

Measured on an ordinary 4-core processor with no graphics card, an
11-second recording took Whisper 5.7 seconds and Parakeet 1.1 seconds, with
the same words.

With Parakeet:

- The **Vocabulary word list is not used**. Pronunciation rules ("heard as"
  → "write as"), corrections, shortcuts, commands and macros all still work.
- The Whisper model, precision and language boxes are ignored.
- It runs on the processor unless the graphics-card build of its runtime is
  installed; see "Comparing the engines on your computer" below.
- It always punctuates by itself. The "spoken" punctuation setting still
  strips that and obeys the words you say, but how reliably it hears words
  such as "comma" has not been checked yet.

A lighter Whisper model can also be typed into the Whisper model box, for
example `distil-large-v3.5` or `small`.

### Letting the app choose

Settings > Advanced > **Detect this computer's hardware** looks for an NVIDIA
card, other graphics cards, the processor and the memory, and says which
engine suits them. **Use the suggested settings** fills in the boxes; nothing
changes until you press Save. From a terminal: `python -m dictation --hardware`.

| This computer has | Suggested |
|---|---|
| An NVIDIA card with 3 GB or more that can be started | Whisper on the card (older GTX cards with "int8" precision) |
| An NVIDIA card that cannot be started | Parakeet on the processor, and advice to install or update the driver |
| A smaller NVIDIA card, another make of card, or none | Parakeet on the processor |

"Check this computer" on the Troubleshooting tab also warns when the current
settings do not suit the hardware. If the graphics card cannot be used, or the
server fallback ends up running Whisper on the processor, a notification says
so and points here.

### Comparing the engines on your computer

```
python -m dictation --benchmark
```

Speak for 10 seconds after the beep, or give it a recording instead
(`--benchmark clip.wav`). Each engine transcribes the same audio three times.
The report shows how long each took, the words it wrote, and what it really
ran on; a row that was meant for the graphics card but ended up on the
processor is marked. It is also saved as `benchmark.txt` beside `config.json`.
From the installed app: `"C:\Program Files\Dictation\Dictation.exe" --benchmark`
(the report opens when it finishes).

Whisper uses the NVIDIA card out of the box. Parakeet uses the processor
unless you swap in the graphics-card build of its runtime (source install
only, and **not yet tried on a real card**):

```
pip uninstall -y onnxruntime
pip install "onnxruntime-gpu[cuda,cudnn]==1.25.1"
```

That version uses the same generation of NVIDIA libraries as Whisper; newer
ones use a different generation and may clash with it. Running
`pip install -r requirements.txt` again puts the processor build back beside
it, so repeat the two commands afterwards. To undo:
`pip uninstall -y onnxruntime-gpu` then `pip install onnxruntime`. On the
graphics card Parakeet downloads its full-size files (about 2.5 GB) in place
of the compact ones.

The server can use Parakeet too: `python -m dictation_server serve --engine parakeet-v2 --device cpu`.
The engine also decides what the server fallback uses on each computer, so a
PC without an NVIDIA card can fall back to Parakeet.

## Dictation server

One PC with a good GPU can do the transcription for all your devices. The
others run the same app with "use a server" switched on, and need no GPU.

### On the server machine

These steps are for a Windows server; for Ubuntu see [Linux as the server](#linux-as-the-server).

Set it up like the app (the Setup section above: Python, `.venv`,
`pip install -r requirements.txt`). Then, in the project folder with the
`.venv` active:

```bat
python -m dictation_server add-user yourname
```
```bat
python -m dictation_server serve
```

The first command asks for a password (8 characters or more). The second
loads the model and prints a **security code**; leave it running. For an
older card such as a GTX 1080 add `--compute-type float32`.

Windows will ask whether to allow Python through the firewall the first time:
allow it on private networks. The server listens on port 8765.

### On each device

Install the **networked edition** (`build.bat networked`). Then: tray icon > Settings > Server > **Sign in this device…** Enter the server's
address (for example `192.168.1.50`), your user name and password. The app
shows the server's security code: check it matches what the server printed,
then Save.

From then on:

- Speech is sent to the server over an encrypted connection and the text
  comes back. The server keeps no audio and does not log what was said.
- Shortcuts, vocabulary, pronunciations, punctuation settings and
  voice-command words are shared between your signed-in devices. The first
  device to sign in supplies them; a device signing in later **takes the
  server's copy in place of its own**.
- The hotkey, microphone, mode and macros stay separate on each device.
- In the Macros window, **Share to server** copies a macro to a catalog and
  **Server catalog…** imports one. An imported macro still needs Save and
  your macro passphrase on that device.

### If the server is switched off

By default dictation shows an error until the server is back. On a computer
with its own NVIDIA card, tick **"If the server cannot be reached, use this
computer's own speech model meanwhile"** on the Server tab. Then:

- The first phrase after the server disappears waits a few seconds: up to
  four to notice the server is gone, plus loading the local model (and a
  one-off 1.6 GB download if that model has never been used on this computer).
- A pop-up in the corner of the screen says the server cannot be reached and
  that the local model is loading (about 30 seconds the first time; what you
  said is typed when it is ready). The server is tried again about once a
  minute, and another pop-up says when it is back.
- If the server answers but refuses this device (signed out there, or the
  clock is badly wrong), the error is shown and the local model is not used.

On a computer without an NVIDIA card, either leave the box unticked or set
its engine to Parakeet (Settings > Advanced), which is quick on a processor.

### Managing devices

```bat
python -m dictation_server devices
```
```bat
python -m dictation_server revoke DEVICE_ID
```

`revoke` signs a lost or retired device out for good. Running `add-user`
again with the same name changes that account's password.

### If a device cannot reach the server

- **Check the address.** On a Linux server run `hostname -I` and use the
  first address it prints; on a Windows server run `ipconfig` and use the
  IPv4 Address. A wrong address is the most common cause.
- **Firewall.** Windows: allow Python on private networks when asked.
  Ubuntu: `sudo ufw allow 8765/tcp` if `sudo ufw status` says active.
- **A VPN app such as Mullvad** blocks your own network by default. Switch on
  "Local network sharing" in its settings, on the device and on the server.
- **A server in a virtual machine** is only reachable from other computers if
  the VM's network adapter is set to Bridged.
- From Windows, `Test-NetConnection ADDRESS -Port 8765` in PowerShell says
  whether the server can be reached at all.

The server is meant for your home network. To reach it from elsewhere, use a
VPN into your home network rather than opening the port to the internet.

## Linux

Built for Ubuntu with the standard GNOME desktop on Wayland, using a
dictation server for the speech. The Linux machine needs no GPU. It also runs
on other systems (Debian, Mint, Fedora, Arch, openSUSE) and on
[X11 desktops](#x11-desktops), where typing and the hotkey are simpler.

```bash
git clone https://github.com/wrynn7-ctrl/Dictation-Software-For-Me.git
```
```bash
cd Dictation-Software-For-Me && bash linux/setup.sh
```

The script installs what the app needs, lets your account read the keyboard
(for the hotkey) and create a virtual keyboard (for typing), and adds
Dictation to the applications menu. Then:

1. **Log out and back in**, so the new permission takes effect.
2. Sign in to your server (it shows the server's security code to check):
   ```bash
   .venv/bin/python -m dictation --sign-in 192.168.1.50
   ```
3. Start **Dictation** from the applications menu. The icon appears in the top bar.

### X11 desktops

On an X11 session (Linux Mint Cinnamon, Xfce, MATE, or "GNOME/Plasma on
Xorg" where offered) the app uses X11's own routes from its first start:
**xdotool** to type and an **X11 shortcut** for the hotkey. Compared with the
Wayland defaults this types any character on any keyboard layout, hides the
hotkey from other programs, supports hold-to-talk, and needs neither the
`input` group nor logging out after setup. Nothing has to be chosen by hand;
both can be changed in Settings > Troubleshooting. On GNOME you can pick the
X11 session from the gear icon on the login screen, on versions that still have it.

### If typing or the hotkey does not work

Open **Settings > Troubleshooting** from the tray icon.

- **Check this computer** tests the microphone, the server connection, and
  which typing and hotkey methods are available here, with advice for each
  problem. **Copy results** puts the report on the clipboard.
- **Test typing in 3 seconds** types a sample sentence into whichever window
  you click in, using the choices on the tab even before you save them.

The choices:

| Setting | Options |
|---|---|
| Press keys using | **Virtual keyboard** (default; US layout; needs the `input` group). **GNOME remote-control permission** (any layout; GNOME asks you to allow it once; no `input` group needed). **xdotool** (X11 sessions only). |
| Enter text by | **Typing each key** (default). **Typing, but pasting unusual characters** (accents, curly quotes, dashes go through the clipboard). **Pasting everything** (fastest, any character). |
| Paste with | **Ctrl+V** (most programs), **Ctrl+Shift+V** (terminals), **Shift+Insert** (works in both). |
| Show Dictation's windows using | **Automatic** (default): X11 compatibility when the status window is on, otherwise Wayland. **Wayland**. **X11 compatibility**. Takes effect at the next start. |
| Get the hotkey from | **Keyboard devices** (default on Wayland; needs the `input` group). **X11 shortcut** (default on X11; hides the hotkey from other programs). **GNOME shortcut permission** (recent GNOME only; hides the hotkey from other programs). **A command** (you bind a key yourself, below). |

Pasting briefly replaces your clipboard and then puts back what was there,
if it was text.

**A command as the hotkey:** choose it, save, then in GNOME's Settings >
Keyboard > View and Customise Shortcuts > Custom Shortcuts add one that runs
the line below (with your own path). Each press starts or stops dictating,
so hold-to-talk is not available with this method.

```bash
/path/to/Dictation-Software-For-Me/.venv/bin/python -m dictation --toggle
```

With "GNOME remote-control permission" for keys and either of the last two
hotkey methods, the app does not need the `input` group at all.

**The status window on Wayland.** A Wayland desktop does not let an app
place its own windows or keep one on top, so the status window is shown
through X11 compatibility (XWayland), which does. With the default
"Automatic" this happens by itself: switch the status window on, then exit
and start Dictation again. The app's other windows may look slightly less
sharp on a scaled display while it is in this mode. If the X11 route cannot
load, the app starts on Wayland as before rather than failing.

How it differs from Windows:

- **The hotkey is not hidden from the program you are in.** Windows lets the
  app swallow the hotkey; Linux does not, so the program in front also
  receives it. Ctrl+Shift+Space does nothing in most programs. If it gets in
  the way, pick a key such as Pause or Scroll Lock in Settings.
- **Typing assumes a US keyboard layout.** Characters not on a US keyboard
  (accents, curly quotes, long dashes) are entered with the desktop's
  Ctrl+Shift+U method, which works in most but not all programs.
- **Pop-up boxes** ("correct that", "add word") may open behind the current
  window; click them in the top bar or dock.
- **Permission trade-off:** being in the `input` group lets any program you
  run read your keystrokes. That is how this kind of tool has to work on Wayland.
- Macros can open programs by name (`firefox`), files, folders and web addresses.

### Linux as the server

On an Ubuntu machine with an NVIDIA card and its driver installed
(`nvidia-smi` works):

```bash
bash linux/setup-server.sh
```

On a machine with no NVIDIA card, or in a virtual machine (which cannot see
the host's card), run it with `--cpu` instead. The server then uses the
Parakeet engine on the processor: English only, about a second per sentence,
and the Vocabulary word list is not used.

```bash
bash linux/setup-server.sh --cpu
```

Either way it installs the server and registers it as a service. Then, as the script
says at the end: create your account, enable the service, and read its
security code with `.venv/bin/python -m dictation_server code`.

## Known limits

- Windows running as administrator ignore the typing unless this app is also run as administrator.
- Text appears a phrase at a time, after each pause or key release, not word by word.

## Development

```bash
pip install pytest numpy PySide6-Essentials
```
```bash
python -m pytest
```

The tests cover the hotkey logic, text clean-up, keystroke generation, audio
buffering, pause detection, settings, the dictation controller, the tray
menu, the settings window, and the server with its sign-in, signing and sync, using
stand-ins for the microphone, model and keyboard; they run on any OS.
