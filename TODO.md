# To-do

Add items anywhere; tick them with `[x]` when done. Milestones are in planned
build order, but the order can change.

## Decisions so far

A record of what was chosen and why, so it does not have to be remembered.
Add to it whenever something is decided.

**Foundations**
- Windows first; a Linux version after the Windows one is finished.
- Speech recognition runs locally on the NVIDIA GPU; nothing is sent to a cloud
  service. The AMD integrated graphics is not used (far too slow).
- Model: Whisper `large-v3-turbo`. No AI clean-up pass over the text: fastest
  and most predictable.
- Built in Python with a Qt tray app and settings window.

**Dictating**
- Three hotkey modes: hold to talk, press/press, and continuous (types at each pause).
- Pause that ends a phrase: default 0.7 s; 0.5 s is being tried.
- The log file records timings only, never what was said. "What it heard"
  stays in memory unless you press Copy or Save.

**Punctuation**
- Three choices: Automatic, Spoken only, or Automatic and spoken words too.
  Spoken punctuation does nothing while the setting is Automatic.
- "Period" was replaced by "full stop" so that "period" could be said as an
  ordinary word. Now that "word period" types the word itself, both can be
  listed as `full stop | period`.
- Saying "word" before a punctuation word types the word (on by default).
- A symbol whose phrase starts with "open" hugs the next word; "close" hugs the
  previous one.

**Commands and matching**
- A command, shortcut or macro triggers only when its phrase is heard word for
  word (capitals and punctuation ignored). No near-miss guessing: a wrong
  command running is worse than one not triggering.
- `|` lists alternative hearings, e.g. `adword | add word`. No "not" operator:
  anything not listed never matches, and for mid-sentence rules the longest
  matching phrase wins, which handles exceptions.
- Optional command word (off by default, "computer"): when on, voice commands
  and macros need it; spoken punctuation and shortcuts do not.
- In the correction box, "remember this fix" starts unticked, so one-off fixes
  such as "there" → "their" do not become permanent rules.

**Shortcuts and macros**
- Shortcuts are plain text expansions and are not passphrase-protected.
- Macros can type, press keys, open things and wait. They are protected by
  tamper detection, and a passphrase is asked for only when adding or changing
  them, never to dictate or run one.
- A forgotten macro passphrase cannot be recovered; reset deletes all macros.
- Macros belong to each device and do not sync.

**Home server**
- One machine with a GPU does the transcription; each PC or laptop runs only
  the interface app.
- Sign in once per device with a password; the device then holds its own key.
- A macro catalog on the server; importing one onto a device shows its steps
  and needs the macro passphrase. Catalog changes never update a device by themselves.
- Phrases are cut at pauses on the device and sent one at a time; the server
  only transcribes. Punctuation words, shortcuts, commands and macros are all
  applied on the device, so the server can never make a device do anything.
- The server makes its own certificate. A device shows the server's security
  code at sign-in and remembers it, so no domain name is needed and another
  machine cannot pose as the server. Behind Caddy with a real domain also works.
- Shared settings: the newest saved copy wins. A device that edits while the
  server is unreachable has those edits replaced if another device saved since.
- Falling back to the local model is off by default and set per device,
  because on a computer without an NVIDIA card it would be very slow. It
  applies only when the server cannot be reached, never when the server
  answers and refuses (for example a signed-out device).
- Device-only settings (never shared): hotkey, mode, microphone, pause length,
  model choice, macros.
- The dedicated server will probably run Ubuntu, without a desktop at boot.
  GNOME is installed but started only when working at the machine
  (`sudo systemctl start gdm3`). Day-to-day management from the PC over SSH
  with a key, plus Cockpit in the browser; remote desktop for the odd longer
  session. To be set up when the server machine is bought.
- Hardware being considered: MSI Aegis RS2 with RTX 5060 Ti 16 GB, memory to
  be raised to 32 GB. The old GTX 1080 would also work, more slowly.

**Network and protection**
- The app may contact Hugging Face at each start to check the model for
  updates. Only the model name, IP address and software versions are sent.
- Shortcuts and spoken punctuation are not passphrase-protected, because they
  can only type text (including Enter); they cannot open programs or press key
  combinations. Known limit: typed text plus Enter would run as a command if a
  command window happened to be in focus.

- **Two editions, one codebase** (not two copies of the project): a
  one-computer edition with no server code in it, and a networked edition.
  Fixes and features reach both. They share an install location and settings.
- **Linux**: Ubuntu/GNOME on Wayland, speech done by the server. Wayland stops
  programs watching the keyboard or typing into each other, so the hotkey is
  read from the keyboard devices and text is typed by a virtual keyboard. That
  needs the account to be in the `input` group, which also lets any program
  you run read your keystrokes: the usual trade-off for this kind of tool.
- **Linux input methods are settings, not one fixed choice**, because which
  one works depends on the Ubuntu version and the program being typed into.
  The virtual keyboard stays the default.
- **Speech engines** (checked December 2026, on real speech on a 4-core
  processor with no graphics card, 11 seconds of audio): Whisper
  large-v3-turbo 5.7 s; Parakeet 1.1 s with an identical transcript; Whisper
  base 1.4 s. Whisper stays the default because it runs on your NVIDIA cards
  and can be taught words. Parakeet was added as the choice for computers
  without an NVIDIA card. Looked at and not added: Moonshine (fast, but it
  cut one sentence into four with stray full stops); the leaderboard leaders
  (Qwen3-ASR, Granite Speech, Nemotron), which are large language-model
  systems too heavy for live dictation; Whisper through whisper.cpp for
  AMD/Intel cards, which has no ready-made Windows package.
- **Installer**: built with PyInstaller and Inno Setup, installed to Program
  Files so changing the program needs administrator approval. Settings and
  macros stay in your user folder, so reinstalling or updating keeps them.

**Hardware and testing**
- Hardware detection only suggests; it never changes settings by itself. You
  press "Use the suggested settings" and then Save.
- The checks that need a person are listed in `TEST-DRIVE.md`; tick them there.
- Looked at savbell/whisper-writer for ideas (its code is GPL, so nothing was
  copied). Taken from it: an optional status window, a typing delay, an option
  to drop the full stop from short phrases, and a press-once mode. Not taken:
  sending speech to a cloud service, and a free-text prompt box.
- Status window: off by default, toggled from the tray menu and from Settings,
  because Dragon's sometimes got in the way.
- Typing delay: off by default, 10 ms per character when switched on.
- Short phrases keep their full stop by default and always keep their capital.
- Press-once is a fourth hotkey mode; continuous remains the one in daily use.
- Status window on Ubuntu: shown through X11 compatibility (XWayland), chosen
  automatically when the status window is on; text beside the tray icon is
  the fallback idea if that proves unreliable on the real desktop.
- Notices are shown in the app's own pop-up, because the Windows notification
  for the server outage never appeared on the real PC.
- The full stop Parakeet adds at each pause is left as it is; worked around by hand.

**Dedicated server (planned; not bought yet)**
- One machine will host three projects: this dictation server, a telehealth
  server and a web server. Each has its own repository.
- The dictation server runs on the host itself so it has direct use of the
  graphics card, probably an RTX 5060 Ti. It is not exposed to the internet.
- The telehealth server's safeguards (security, HIPAA, access logs and the
  rest) were worked out over about three weeks in a separate conversation, and
  it keeps no client information. Do not re-raise those topics here.
- A separate "server setup" session will guide setting the machine up, with
  the three repositories attached for reading only. Each repository carries a
  `DEPLOY.md` saying what it needs from the machine; this one's is written.
- **Starting with the computer is a setting, on by default.** Asked for so
  the app is simply there after signing in to Windows. A tick box on the
  General tab and the existing tray menu item both change it. The app applies
  the setting each time it starts, so existing installs switch on at the next
  update, and switching it off sticks. Kept per device, not shared through
  the server.
- **Numbers can always be written as digits or as Roman numerals.** A
  setting on the General tab with three choices: as the speech model writes
  them (the default), digits (3), Roman numerals (III). The request said
  "Roman numerals"; both were built in case ordinary digits were meant.
  "word three" types the word, the same rule as "word comma". A lone "one"
  used as a pronoun ("no one", "one of them") is left as a word. Shared
  between devices through the server, like punctuation.
- **The installer always asks where to install.** Program Files remains the
  suggestion because of the macro tamper check; another folder is allowed.
- **A copy on a locked drive waits for it.** The app runs from a BitLocker
  drive that is unlocked by hand after sign-in, so Windows cannot start it
  directly. When the app is on a drive other than the Windows one, the
  start-up entry runs a small script kept on the Windows drive that waits
  (up to 12 hours) for the drive and then starts the app. Auto-unlock was
  the alternative and was not needed.

## Done

- [x] Milestone 1: hotkey → record → transcribe on the GPU → type into the active window
- [x] Spoken punctuation mode ("comma", "full stop", "new line"…)
- [x] Editable list of spoken command words (`spoken_commands` in `config.json`)

## Milestone 2: tray app

- [x] Tray icon showing on/off state
- [x] Tray menu: turn dictation on/off, switch hold/toggle mode, exit
- [x] Run without a console window (`Dictation.bat`)
- [x] Option to start with Windows
- [x] Confirmed working on the real PC

## Milestone 3: live dictation and voice commands (confirmed on Windows)

- [x] Continuous dictation: text typed phrase by phrase at each pause (no hotkey held)
- [x] "Scratch that" to delete the last phrase
- [x] Sleep and wake by voice ("go to sleep" / "wake up"); "stop listening" closes the microphone
- [x] Voice command phrases editable in the settings window
- [x] Confirmed on the real PC: all three hotkey modes, "scratch that", sleep,
      wake, stop listening, the 0.5 s pause, turning dictation off from the tray

## Milestone 4: vocabulary, corrections and shortcut phrases (confirmed on Windows)

- [x] Shortcut phrases (plain text expansions): say a short trigger, the full
      user-defined text is typed
- [x] Custom word list that biases the model toward your names and jargon
- [x] "Correct that": fix the last phrase and optionally remember the fix
- [x] "Add word" by voice
- [x] Pronunciations: "sounds like X → write Y" rules
- [x] Settings tabs for shortcuts, vocabulary and pronunciations
- [x] Optional command word: commands obeyed only when they start with it
- [x] "Word comma" types the punctuation word itself (can be switched off)
- [x] Confirmed on the real PC: shortcut expansion, "correct that", the command
      word, the literal word, "both" punctuation
- [x] Confirmed on the real PC: "add word", a pronunciation rule, "spoken only" punctuation
- [x] "Remember this fix" stays unticked by default (decided)

## Milestone 5: settings window (GUI)

- [x] Edit settings without touching `config.json` (built; needs checking on Windows)
- [x] Add/edit/remove spoken command words (built; needs checking on Windows)
- [x] Add/edit/remove vocabulary, pronunciations and shortcut phrases (built; needs checking on Windows)
- [x] Add/edit/remove macros (see milestone 6)

## Milestone 6: voice macros (confirmed on Windows)

- [x] Say a command to run a regularly repeated task automatically
- [x] Macro steps: type text, press keys, open a program/file/web address, wait
- [x] Macro editor (tray menu → Macros…)
- [x] Macros obey the command word when it is switched on
- [x] Confirmed on the real PC: creating and running macros, opening programs
- [x] Confirmed on the real PC: opening a web page from a macro, and the tamper check
- [x] `|` between alternative phrasings, everywhere a heard phrase is entered
- [x] "What it heard" window for seeing why a phrase did not trigger
- [x] "Test in 3 seconds" button in the macro editor
- [x] Punctuation choice: automatic and spoken words together
- [ ] "Not" operator for phrases: probably unnecessary, since only listed phrases
      ever match; revisit if a real case turns up that `|` cannot handle

### Protecting the macro file

Goal: nobody can silently change what a spoken command does (e.g. make
"open Chrome" delete files). Decided: tamper detection plus a passphrase that
is asked for only when adding or editing macros, never to start or dictate.

- [x] File kept outside the repository (`%APPDATA%\Dictation\macros.json`)
- [x] File signed whenever it is saved; the passphrase regenerates the signing key
- [x] Signature checked at every start, with no passphrase needed
- [x] If the check fails: no macro runs and a clear warning is shown
- [x] Passphrase asked only to add, edit or delete macros
- [x] Checking key stored where changing it needs Windows administrator approval
- [x] Forgotten passphrase: reset wipes all macros
- [ ] Install the app itself somewhere that needs administrator approval to
      modify: the installer (milestone 7) puts it in Program Files. Running
      from the project folder leaves this gap open.

## Milestone 7: installer (written; not yet built on Windows)

- [x] Build recipe that turns the app into `Dictation.exe` with everything it
      needs, including the GPU libraries (`build.bat`)
- [x] Installer script: installs to Program Files, Start-menu entry, uninstaller
- [x] Self-test of a finished build (`Dictation.exe --self-test report.txt`)
- [x] "Start with Windows" points at the installed program
- [x] First successful build and install on your PC
- [x] Two installers: one-computer (`build.bat`) and networked (`build.bat networked`)
- [x] Automatic check on GitHub's Windows machines: unit tests on every push,
      full build when the packaging changes (uses GitHub Actions minutes)
- [ ] The speech model is still downloaded on first run (about 1.6 GB); it
      could be put inside the installer instead

## Milestone 9: Linux (running on the Ubuntu VM; the finer points still to check)

For Ubuntu with GNOME on Wayland, using the dictation server for speech.

- [x] Global hotkey read from the keyboard devices (works on Wayland and X11)
- [x] Typing through a virtual keyboard (works on Wayland and X11)
- [x] Tray icon, settings, macros, start at login, single-instance check
- [x] Sign in to the server from the terminal before first start (`--sign-in`)
- [x] One-time setup script for the app (`linux/setup.sh`)
- [x] Linux server: setup script, runs as a service at boot (`linux/setup-server.sh`)
- [x] Linux server without an NVIDIA card: `bash linux/setup-server.sh --cpu` (Parakeet on the processor)
- [x] Confirmed on the Ubuntu VM: the `--cpu` setup script runs to the end
- [x] Confirmed with a real outage: with the server stopped, the Windows PC said so
      and carried on with its own model (first phrase took 25 s while it loaded)
- [x] Confirmed between two real machines: a Windows PC signed in to the server on
      the Ubuntu VM (Parakeet on the processor) and dictates through it
- [x] Other ways to type, chosen in Settings > Troubleshooting: GNOME's
      remote-control permission, clipboard paste, xdotool (X11)
- [x] Other ways to get the hotkey: GNOME's shortcut permission, or a command
      (`--toggle`) bound to a key in GNOME's own settings
- [x] Troubleshooting tab: "Check this computer" and "Test typing" (both systems)
- [x] X11 desktops and non-Ubuntu systems: X11 shortcut for the hotkey and
      xdotool for typing, chosen automatically on a first start under X11;
      setup script handles apt, dnf, pacman and zypper. Tested here on a
      real X11 test display.
- [x] Status window on Wayland via X11 compatibility. Tried here against
      GNOME's own window manager: in its X11 mode the box stayed on top, kept
      its place, could be dragged and never took the keyboard; on a headless
      Wayland session it started in X11 compatibility, kept its place and left
      the Wayland window active. Not yet seen on a real Ubuntu desktop.
- [x] First real run of the app on Ubuntu (the VM): setup script, hotkey from
      the keyboard devices, and dictation into a window all work
- [ ] Try each typing and hotkey method on real GNOME; the GNOME-permission
      ones were only tested against a stand-in desktop service
- [ ] Typing as an input method (like a language keyboard): not built; it
      needs system packages and cannot press key combinations for macros
- [ ] First real run of the server on Linux with an NVIDIA card
- [ ] Keyboard layouts other than US for typing
- [ ] The hotkey is also seen by the program you are in (it cannot be hidden
      from it the way Windows allows); a proper fix needs a GNOME-specific method
- [ ] "Correct that" and "add word" boxes may open behind the current window
      on Wayland, which does not let a program bring itself to the front
- [ ] Macro tamper check on Linux keeps its checking key in your own folder,
      so it is weaker than on Windows until the key is moved somewhere root-owned
- [ ] A packaged Linux app (for now it runs from the project folder)

## Later / ideas

- [ ] Transcribe audio files
- [x] NVIDIA Parakeet as an alternative engine (Settings > Advanced > Engine)
- [x] Speed test: `python -m dictation --benchmark` times Whisper and Parakeet
      on the computer it runs on and says what hardware each really used
- [x] Hardware detection: a button on the Advanced tab suggests the engine
      for each computer; notifications when speech ends up on the processor
- [x] Confirmed on the RTX 5080 PC: hardware detection and the speed test
- [ ] Parakeet on a graphics card: the code path and install steps are written
      (README, "Comparing the engines on your computer") but have never run on
      a real card. Run the speed test on the RTX 5080 to find out.
- [ ] Teach Parakeet words (it has no equivalent of Whisper's word list yet)
- [ ] Check how Parakeet writes spoken punctuation words ("comma", "full stop")

## Milestone 8: home server (built; needs checking on your machines)

One machine with a GPU runs the speech model; each PC or laptop runs only the
small interface app and connects to it.

- [x] Server program that transcribes audio sent by the apps (`python -m dictation_server serve`)
- [x] "Use a server" option in the app, alongside the local model (Settings > Server)
- [x] User accounts on the server; sign in once per device with a password,
      after which the device uses its own key
- [x] Devices can be listed and signed out from the server (`devices`, `revoke`)
- [x] Encrypted connection; the device remembers the server's identity at sign-in
- [x] Shortcuts, vocabulary, pronunciations, punctuation and command words
      stored on the server and shared between your devices
- [x] Macros live on each device and do not sync (decided)
- [x] Macro catalog on the server: share a macro to it, import from it
  - shows what the macro does before importing
  - needs the macro passphrase, like any other macro change
  - later changes in the catalog never alter a device's copy automatically
- [x] Server keeps no audio and logs nothing that was said
- [ ] First real run: server on one PC, app on another
- [ ] Test the GTX 1080 as the server GPU (use `--compute-type float32` or `int8`, not `float16`)
- [x] Run the server automatically when its machine starts (Linux: `linux/setup-server.sh`)
- [ ] When the dedicated server arrives: Ubuntu, SSH key sign-in, Cockpit,
      fixed address in the router, desktop off at boot, then `linux/setup-server.sh`
- [ ] Setup steps for a Linux server, once the server machine and its system are chosen
- [ ] "Sign out" in the app should also sign the device out on the server
      (for now use `revoke` on the server)
- [x] If the server cannot be reached, fall back to this computer's own model
      (a tick box on the Server tab, off by default)

## Your additions

- [ ] 
