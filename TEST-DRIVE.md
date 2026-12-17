# Test drive

Everything here has passed automated tests, but none of it has been tried by
a person on real hardware unless it says so. Tick each box as you go. If
something misbehaves, note what you said or did and what happened; the tray
menu's **What it heard…** and **Open log** are the two things worth copying
into the report.

Already confirmed by you: the Windows installer installs and the app runs;
sleep, wake and stop listening; shortcut expansion; "correct that"; the
command word and the literal word; macros; the 0.5 second pause; and "both"
punctuation; hardware detection and the speed test; and all of parts 2, 3
and 4. Those boxes are ticked below.

Rough time: part 1 takes ten minutes, parts 2 and 3 about half an hour
together, parts 4 and 5 an evening each.

## 1. The 5080 PC: hardware and speed (10 minutes)

- [x] **Hardware detection.** Settings > Advanced > **Detect this computer's
      hardware**. It should name the RTX 5080 with 16 GB, suggest Whisper on
      the NVIDIA card, and say the boxes already match.
- [x] **Speed test.** In the project folder with `.venv` active, run
      `python -m dictation --benchmark` and speak for 10 seconds after the
      beep. Paste me the report (also saved as `benchmark.txt` beside
      `config.json`). Whisper's row should say "ran on: graphics card".
- [ ] **Optional: Parakeet on the card.** Follow "Comparing the engines on
      your computer" in the README, run the speed test again, and send the
      report. This path has never run anywhere, so a failure here is useful
      news, not a surprise.

## 2. Everyday dictation on Windows (15 minutes)

Open Notepad and keep the cursor in it.

- [x] **Hold to talk.** Hold Ctrl+Shift+Space, say a sentence, release. The
      text appears, capitalised and punctuated.
- [x] **Press to start, press again.** Switch mode in the tray menu and repeat.
- [x] **Continuous, default pause.** Switch to Continuous, press the hotkey
      once, and speak three sentences with natural pauses. Each is typed when
      you pause.
- [x] **Continuous, 0.5 second pause.** Set the pause to 0.5 on the General
      tab. Does it feel quicker without chopping sentences in two?
- [x] **"Scratch that"** deletes the last phrase; said again, the one before.
- [x] **"Go to sleep"** (icon turns blue, nothing typed), then **"wake up"**.
- [x] **"Stop listening"** closes the microphone; the hotkey resumes.
- [x] **Command word.** Voice commands tab: tick "Only obey commands that
      start with", use "computer". Plain "scratch that" should now be typed
      as words; "computer scratch that" should delete. Untick afterwards if
      you prefer it off.
- [x] **Turning it off.** Left-click the tray icon: it goes grey and the
      hotkey does nothing. Click again to turn it back on.

## 3. Words, shortcuts and punctuation (15 minutes)

- [x] **Shortcut phrase.** Add one on the Shortcuts tab, then say it alone
      and also in the middle of a sentence. The full text replaces it both
      times, and "scratch that" removes the whole expansion in one go.
- [x] **"Correct that".** After a phrase comes out wrong, say it. A box opens
      with the phrase; fix it, press Enter, and the text in Notepad is
      replaced. The "remember this" box should start unticked.
- [x] **"Add word".** Say it, teach a name, then dictate a sentence using
      that name.
- [x] **Pronunciation rule.** Vocabulary tab: add one (for example "e m d r"
      → "EMDR") and dictate it.
- [x] **Spoken only punctuation.** General tab > Punctuation > Spoken only.
      Say "hello comma how are you question mark new line". Expect
      `Hello, how are you?` and a new line, with nothing added on its own.
- [x] **"Both" punctuation.** Choose "Automatic, and spoken words too" and
      say the same thing. Spoken marks are obeyed and the rest is punctuated
      for you, without doubled marks such as `,,` or `?.`.
- [x] **Literal word.** In either of those modes say "word comma". It should
      type the word "comma".

## 4. Macros (10 minutes)

- [x] **Create one.** Tray > Macros… > add a macro with an Open step
      (`notepad`), a Wait step (1 second) and a Type text step. Saving asks
      for the macro passphrase, and the very first save asks Windows for
      administrator approval once.
- [x] **Run it by voice.** Say its phrase on its own. Dictating and running
      macros should never ask for the passphrase.
- [x] **Open a web page.** A macro with one Open step holding a web address
      opens it in your browser.
- [x] **Tamper check.** Exit the app, open `%APPDATA%\Dictation\macros.json`
      in Notepad, change one letter, save, and start the app. It should warn
      you and refuse to run any macro. Put the letter back and restart: the
      macros work again.

## 4b. The newest options (10 minutes)

These were added after parts 1 to 4 were ticked.

- [ ] **Status window.** Tray menu > **Show status window**. In continuous
      mode it should say Listening, then Transcribing, then Listening again,
      and Asleep after "go to sleep". Typing must keep going into Notepad
      while it is showing.
- [ ] **Moving and hiding it.** Drag it somewhere else, exit and restart the
      app: it comes back in the same place. Double-click it: it disappears
      and the tray menu item is unticked. The tick box on the General tab
      does the same job.
- [ ] **Short phrases.** General tab: untick "End short phrases with a full
      stop". Say "John Smith": no full stop, capitals kept. Say a full
      sentence: it keeps its full stop. Tick the box again if you prefer.
- [ ] **Typing delay.** General tab: tick "Type more slowly", leave 10 ms.
      Dictate a sentence: it appears a little more slowly, with nothing
      missing. "Scratch that" still removes it. Untick afterwards.
- [x] **Installer.** `build.bat` finds Inno Setup and makes the setup file;
      running it installs the app and it runs.
- [x] **Starts with Windows.** After installing this version and running it
      once, the tray menu shows "Start with Windows" ticked without you doing
      anything. Restart the PC and sign in: the tray icon appears by itself.
      Then untick it (tray menu or Settings > General), restart: it does not
      start. Tick it again.
- [ ] **Starts after unlocking the drive.** With the app on the BitLocker
      drive: restart, sign in, leave E: locked for a minute (no icon, no
      error), then unlock it. The tray icon appears within about ten seconds.
- [ ] **Numbers.** General tab > Numbers > "Always as digits". Say "I saw
      three clients and twenty five came later": 3 and 25. Say "word three":
      the word "three". "No one" stays as words. Then try "Always as Roman
      numerals": "chapter three" gives "Chapter III".
- [ ] **Press-once mode.** Hotkey mode > "Press once". Press the hotkey, say
      one sentence and stop: it is typed and the icon goes back to green by
      itself. Press again for the next sentence.

## 5. The server, between two computers (an evening)

On the 5080 PC (see "Dictation server" in the README):

- [ ] `python -m dictation_server add-user yourname` accepts a password.
- [ ] `python -m dictation_server serve` loads the model and prints a
      security code. Allow it through the firewall on private networks.

On a second computer with the networked edition installed:

- [ ] **Sign in.** Settings > Server > Sign in this device…. The security
      code shown matches the one the server printed.
- [ ] **Dictate.** Text appears about as quickly as on the 5080 PC itself.
- [ ] **Shared settings.** Add a shortcut on one computer and Save. Exit and
      restart the app on the other: the shortcut works there too.
- [ ] **Macro catalog.** "Share to server" on one computer, "Server
      catalog…" on the other. The imported macro still needs Save and that
      computer's passphrase.
- [ ] **Server off, no fallback.** Stop the server (Ctrl+C). Dictating shows
      an error and types nothing. Start the server: it works again without
      restarting the app.
- [x] **Server off, with fallback.** Tick the fallback box on the Server
      tab, stop the server, and dictate. After a few seconds a notification
      says this computer's own model is in use and the text appears. If that
      computer has no NVIDIA card and is set to Whisper, a second
      notification should say it is running on the processor.
- [x] **The outage pop-up.** Restart the app, stop the server and dictate. A
      dark pop-up appears at the bottom right saying the server cannot be
      reached and asking you to be patient for about 30 seconds. It never
      takes the keyboard, and a click closes it.
- [ ] **Server back.** Start the server. Within about a minute a
      notification says it is back.
- [ ] **Hardware detection on the second computer.** Advanced tab > Detect.
      On a computer without an NVIDIA card it should suggest Parakeet on the
      processor; press "Use the suggested settings", Save, and repeat the
      fallback test. It should now be quick.
- [ ] **Revoke.** On the server, `python -m dictation_server devices`, then
      `revoke` the second computer. It can no longer dictate until it signs
      in again.

## 5b. The server on the Ubuntu VM (processor only)

- [x] `bash linux/setup-server.sh --cpu` finishes without errors.
- [x] `.venv/bin/python -m dictation_server add-user YOURNAME` accepts a password.
- [x] `sudo systemctl enable --now dictation-server`, then
      `systemctl status dictation-server` says "active (running)".
- [x] `.venv/bin/python -m dictation_server code` prints the security code.
- [x] A Windows PC with the networked edition signs in to the VM's address
      and dictates through it.
- [ ] Restart the VM: the server is running again without you starting it.

## 6. Linux on the Ubuntu VM (an evening)

- [x] **Setup.** `bash linux/setup.sh` finishes without errors. Log out and
      back in.
- [ ] **Sign in** with `.venv/bin/python -m dictation --sign-in ADDRESS`.
- [x] **Start it** from the applications menu. An icon appears in the top bar.
- [ ] **Check this computer.** Settings > Troubleshooting. Use **Copy
      results** and send them to me whatever they say.
- [ ] **Test typing in 3 seconds** into the text editor, then into a terminal.
- [x] **Dictate** with the hotkey into the text editor.
- [ ] **Accents and symbols.** Dictate something that produces an accented
      letter or a dash. If it comes out wrong, try "Typing, but pasting
      unusual characters" on the Troubleshooting tab.
- [ ] **The GNOME permission routes.** Try "GNOME remote-control permission"
      for keys and "GNOME shortcut permission" for the hotkey. GNOME should
      ask you to allow each once. These have only ever run against a
      stand-in, so they are the likeliest to need fixing.
- [ ] **"Correct that" box.** Does it open in front, or behind the window?
- [ ] **Status window.** Tick "Show status window" in the tray menu. A
      notification asks you to exit and start Dictation again; do that. The
      box should then stay on top of other windows, stay where you drag it,
      and typing should keep going into the text editor while it shows.
      Tell me if the settings window looks blurry enough to bother you.
- [ ] **Start at login** from the tray menu, then log out and in.

## 7. Later, when the dedicated server arrives

- [ ] `bash linux/setup-server.sh` on Ubuntu with the NVIDIA driver working.
- [ ] The service starts at boot and survives a restart.
- [ ] Every device signs in to the new address and checks the new security code.

## What I checked from my side

So you know what is already covered: 119 automated tests, both Windows
editions built and self-tested on GitHub for every change, the real Whisper
and Parakeet models run on a processor, a real server and client talking over
an encrypted connection on one machine, and typing and hotkeys on a simulated
X11 desktop. No graphics card, no real GNOME desktop and no second computer
were available to me.
