# To-do

Add items anywhere; tick them with `[x]` when done. Milestones are in planned
build order, but the order can change.

## Done

- [x] Milestone 1: hotkey → record → transcribe on the GPU → type into the active window
- [x] Spoken punctuation mode ("comma", "full stop", "new line"…)
- [x] Editable list of spoken command words (`spoken_commands` in `config.json`)

## Milestone 2: tray app

- [ ] Tray icon showing on/off state
- [ ] Tray menu: turn dictation on/off, switch hold/toggle mode, exit
- [ ] Run without a console window
- [ ] Option to start with Windows

## Milestone 3: live dictation and spoken commands

- [ ] Continuous dictation: text typed phrase by phrase at each pause (no hotkey held)
- [ ] "Scratch that" to delete the last phrase
- [ ] Turn dictation on/off by voice

## Milestone 4: vocabulary, corrections and shortcut phrases

- [ ] Custom word list that biases the model toward your names and jargon
- [ ] "Correct that": fix the last phrase and remember the fix
- [ ] "Add word" by voice
- [ ] Shortcut phrases that expand to longer user-defined text
- [ ] Pronunciations: "sounds like X → write Y" rules
  - e.g. always write "EMDR" as the letters
  - names whose spelling does not match how they are said

## Milestone 5: settings window (GUI)

- [ ] Edit all settings without touching `config.json`
- [ ] Add/edit/remove spoken command words
- [ ] Add/edit/remove vocabulary, pronunciations and shortcut phrases
- [ ] Add/edit/remove macros (see milestone 6)

## Milestone 6: voice macros

- [ ] Say a command to run a regularly repeated task automatically
- [ ] Decide what a macro may do (keystrokes, typed text, open a program or file, wait…)
- [ ] Macro editor in the settings window
- [ ] Protected macro and command file (see below)

### Protecting the command and macro file

- [ ] Keep it outside the repository so it is never uploaded to GitHub
      (already true: it lives in `%APPDATA%\Dictation`)
- [ ] Encrypt it so it cannot be read or copied off the PC by another account
- [ ] Detect tampering: refuse to load a file changed outside the app
- [ ] Require a passphrase or Windows sign-in prompt to add or change macros
- [ ] Decide: passphrase at app start vs Windows Hello / Credential Manager

## Later / ideas

- [ ] Never contact Hugging Face after the first model download (offline by default)
- [ ] Package as a single `.exe` installer
- [ ] Transcribe audio files
- [ ] Try the NVIDIA Parakeet model as an alternative engine

## Your additions

- [ ] 
