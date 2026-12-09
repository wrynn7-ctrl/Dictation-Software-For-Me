# To-do

Add items anywhere; tick them with `[x]` when done. Milestones are in planned
build order, but the order can change.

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

## Milestone 3: live dictation and voice commands (built; needs checking on Windows)

- [x] Continuous dictation: text typed phrase by phrase at each pause (no hotkey held)
- [x] "Scratch that" to delete the last phrase
- [x] Sleep and wake by voice ("go to sleep" / "wake up"); "stop listening" closes the microphone
- [x] Voice command phrases editable in the settings window
- [ ] Confirm all of the above work on the real PC

## Milestone 4: vocabulary, corrections and shortcut phrases (built; needs checking on Windows)

- [x] Shortcut phrases (plain text expansions): say a short trigger, the full
      user-defined text is typed
- [x] Custom word list that biases the model toward your names and jargon
- [x] "Correct that": fix the last phrase and optionally remember the fix
- [x] "Add word" by voice
- [x] Pronunciations: "sounds like X → write Y" rules
- [x] Settings tabs for shortcuts, vocabulary and pronunciations
- [x] Optional command word: commands obeyed only when they start with it
- [x] "Word comma" types the punctuation word itself (can be switched off)
- [ ] Confirm all of the above work on the real PC
- [x] "Remember this fix" stays unticked by default (decided)

## Milestone 5: settings window (GUI)

- [x] Edit settings without touching `config.json` (built; needs checking on Windows)
- [x] Add/edit/remove spoken command words (built; needs checking on Windows)
- [x] Add/edit/remove vocabulary, pronunciations and shortcut phrases (built; needs checking on Windows)
- [x] Add/edit/remove macros (see milestone 6)

## Milestone 6: voice macros (built; needs checking on Windows)

- [x] Say a command to run a regularly repeated task automatically
- [x] Macro steps: type text, press keys, open a program/file/web address, wait
- [x] Macro editor (tray menu → Macros…)
- [x] Macros obey the command word when it is switched on
- [ ] Confirm all of the above work on the real PC, including the Windows
      administrator prompt on first save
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
      modify (part of packaging); until then the check could be removed by
      changing the program's files
- [ ] Decide whether spoken commands and shortcuts should get the same protection

## Later / ideas

- [ ] Never contact Hugging Face after the first model download (offline by default)
- [ ] Package as a single `.exe` installer
- [ ] Transcribe audio files
- [ ] Try the NVIDIA Parakeet model as an alternative engine
- [ ] Linux version, after the Windows version is done
      (needs Linux replacements for typing into windows, the global hotkey and start-at-login)

## Long-term goal: home server with per-device apps

One machine with a GPU runs the speech model; each PC or laptop runs only the
small interface app and connects to it.

- [ ] Server program that transcribes audio sent by the apps
- [ ] "Use a server" engine option in the app (alongside the local model)
- [ ] User accounts on the server. Decided: sign in once per device with a
      password; the device then keeps its own key, which can be revoked
- [ ] Encrypted connection between app and server
- [ ] Each user's settings, vocabulary and shortcuts stored on the server so a
      new device only needs the app installed and a sign-in
- [ ] Macros live on each device and are tailored to it; they do not sync (decided)
- [ ] Macro catalog on the server: a master list you can publish macros to
- [ ] Import chosen macros from the catalog onto a device
  - shows what the macro does before importing
  - needs the macro passphrase, like any other macro change
  - later changes in the catalog never alter a device's copy automatically
- [ ] Server keeps no audio and logs nothing that was said
- [ ] Test the GTX 1080 as the server GPU (use `int8` or `float32` precision, not `float16`)

## Your additions

- [ ] 
