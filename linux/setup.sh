#!/usr/bin/env bash
# One-time setup for the Dictation app on Ubuntu (GNOME, Wayland or X11).
# Run from the project folder:   bash linux/setup.sh
# It asks for your password once, for the two steps that need administrator rights.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== Installing system packages =="
sudo apt-get update
sudo apt-get install -y python3-venv libportaudio2 libxcb-cursor0 wl-clipboard xclip
# Only used if you pick xdotool in Settings > Troubleshooting (X11 sessions).
sudo apt-get install -y xdotool || true
# Shows tray icons in GNOME's top bar; already present on standard Ubuntu.
sudo apt-get install -y gnome-shell-extension-appindicator || true

echo "== Allowing this account to read the keyboard (hotkey) and type (virtual keyboard) =="
# The hotkey is read from /dev/input and text is typed through /dev/uinput.
# Both are opened to members of the 'input' group.
echo 'KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"' |
    sudo tee /etc/udev/rules.d/70-dictation-uinput.rules >/dev/null
echo uinput | sudo tee /etc/modules-load.d/dictation-uinput.conf >/dev/null
sudo modprobe uinput
sudo udevadm control --reload-rules
sudo udevadm trigger --name-match=uinput
sudo usermod -aG input "$USER"

echo "== Installing the app into .venv =="
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

echo "== Adding Dictation to the applications menu =="
mkdir -p "$HOME/.local/share/applications"
rm -f "$HOME/.local/share/applications/dictation.desktop"
cat > "$HOME/.local/share/applications/com.dictation.Dictation.desktop" <<ENTRY
[Desktop Entry]
Type=Application
Name=Dictation
Comment=Speech to text in any window
Exec="$PWD/.venv/bin/python" -m dictation
Path=$PWD
Icon=audio-input-microphone
Terminal=false
Categories=Utility;
ENTRY

cat <<DONE

Setup finished. Two things left:

  1. LOG OUT and back in (or restart), so the new keyboard permission takes effect.
  2. Sign this device in to your dictation server:
         .venv/bin/python -m dictation --sign-in SERVER_ADDRESS

Then start "Dictation" from the applications menu.

If typing or the hotkey misbehaves, open Settings > Troubleshooting from the
tray icon: it can check this computer and switch to other methods.
DONE
