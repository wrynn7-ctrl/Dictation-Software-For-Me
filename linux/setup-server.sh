#!/usr/bin/env bash
# One-time setup for the dictation SERVER on Ubuntu with an NVIDIA card.
# Run from the project folder:   bash linux/setup-server.sh
# Needs the NVIDIA driver already installed (check that 'nvidia-smi' works).
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v nvidia-smi >/dev/null || ! nvidia-smi >/dev/null 2>&1; then
    echo "nvidia-smi does not work, so the NVIDIA driver is missing or not loaded."
    echo "Install it first:  sudo ubuntu-drivers install   (then restart)"
    exit 1
fi

sudo apt-get update
sudo apt-get install -y python3-venv
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install faster-whisper numpy cryptography -r requirements-gpu-linux.txt

echo "== Installing the service (starts the server whenever this machine starts) =="
sudo tee /etc/systemd/system/dictation-server.service >/dev/null <<UNIT
[Unit]
Description=Dictation server
After=network-online.target
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$PWD
ExecStart=$PWD/.venv/bin/python -m dictation_server serve
Environment=PYTHONUNBUFFERED=1
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload

cat <<DONE

Setup finished. Next:

  1. Create your account:
         .venv/bin/python -m dictation_server add-user YOURNAME
  2. Start the server now and at every boot:
         sudo systemctl enable --now dictation-server
  3. See its security code (devices show it when signing in):
         .venv/bin/python -m dictation_server code

If the firewall is on, allow the port:   sudo ufw allow 8765/tcp
For an older card such as a GTX 1080, add  --compute-type float32  to the
ExecStart line in /etc/systemd/system/dictation-server.service.
DONE
