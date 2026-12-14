#!/usr/bin/env bash
# One-time setup for the dictation SERVER on Ubuntu.
# Run from the project folder:
#     bash linux/setup-server.sh          with an NVIDIA card (driver installed; 'nvidia-smi' works)
#     bash linux/setup-server.sh --cpu    without one, e.g. in a virtual machine: Parakeet on the processor
set -euo pipefail
cd "$(dirname "$0")/.."

CPU=no
if [ "${1:-}" = "--cpu" ]; then
    CPU=yes
elif [ -n "${1:-}" ]; then
    echo "Unknown option: $1   (the only option is --cpu)"
    exit 1
fi

if [ "$CPU" = no ] && { ! command -v nvidia-smi >/dev/null || ! nvidia-smi >/dev/null 2>&1; }; then
    echo "nvidia-smi does not work, so no NVIDIA card can be used here."
    echo
    echo "  * A real machine with an NVIDIA card: install the driver, restart, and run this again:"
    echo "        sudo ubuntu-drivers install"
    echo "  * A virtual machine, or a machine with no NVIDIA card: run the server on the processor"
    echo "    instead (the Parakeet engine, English, about a second per sentence):"
    echo "        bash linux/setup-server.sh --cpu"
    exit 1
fi

sudo apt-get update
sudo apt-get install -y python3-venv
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
if [ "$CPU" = yes ]; then
    .venv/bin/pip install faster-whisper numpy cryptography "onnx-asr[hub]>=0.13"
    SERVE="serve --engine parakeet-v2 --device cpu"
else
    .venv/bin/pip install faster-whisper numpy cryptography -r requirements-gpu-linux.txt
    SERVE="serve"
fi

echo "== Installing the service (starts the server whenever this machine starts) =="
sudo tee /etc/systemd/system/dictation-server.service >/dev/null <<UNIT
[Unit]
Description=Dictation server
After=network-online.target
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$PWD
ExecStart=$PWD/.venv/bin/python -m dictation_server $SERVE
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

  4. On each device, sign in to this machine's address:
         $(hostname -I 2>/dev/null | awk '{print $1}')
     (run  hostname -I  to see it again; use the first address it prints)

If the firewall is on, allow the port:   sudo ufw allow 8765/tcp
For an older card such as a GTX 1080, add  --compute-type float32  to the
ExecStart line in /etc/systemd/system/dictation-server.service.
DONE
