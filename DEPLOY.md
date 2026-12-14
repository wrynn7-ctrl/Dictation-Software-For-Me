# Deploying the dictation server

What the dictation server needs from the machine it runs on. Written for
whoever sets up the shared home server (a person, or a separate "server
setup" session reading this repository), so that nothing has to be worked out
from the code. Day-to-day use is in [README.md](README.md).

The same machine is planned to host two other projects, a telehealth server
and a web server, each with its own repository and its own `DEPLOY.md`.

## At a glance

| | |
|---|---|
| What it does | Turns speech sent by the user's own devices into text and returns it. Also keeps their shared settings and a macro catalog. |
| Where it runs | **On the host itself, not in a virtual machine**, so it can use the graphics card directly. |
| Operating system | Ubuntu (planned). Windows also works. |
| Listens on | TCP **8765**, HTTPS, all network interfaces by default |
| Reachable from | **The home network only.** Never forwarded from the router. |
| Runs as | A systemd service, `dictation-server`, under an ordinary user account (not root) |
| Graphics card | NVIDIA, about 2 GB of graphics memory in use. Planned card: RTX 5060 Ti. |
| Memory and disk | Allow 2 GB of RAM (1.3 GB at peak was measured with the processor engine) and 6 GB of disk for the 1.6 GB model and the Python libraries. |
| Internet access needed | Outbound only: package downloads at install, and `huggingface.co` for the model on first start and a check at later starts |
| Shared with other projects | Nothing. No database server, no web server, no reverse proxy. |

## What must be in place first

1. Ubuntu with the NVIDIA driver working: `nvidia-smi` shows the card.
   (`sudo ubuntu-drivers install`, then restart.)
2. `git`, and Python 3.11 or 3.12 with `venv` (the setup script installs `python3-venv`).
3. A fixed address for the machine, reserved in the router. Devices sign in to
   an address, so it must not change.

## Installing

As the user account the service should run under, in that user's home folder:

```bash
git clone https://github.com/wrynn7-ctrl/Dictation-Software-For-Me.git
```

```bash
cd Dictation-Software-For-Me && bash linux/setup-server.sh
```

The script creates `.venv` inside the project folder, installs the speech
libraries and the NVIDIA libraries into it, and writes
`/etc/systemd/system/dictation-server.service`. It asks for the sudo password.
It installs nothing else system-wide.

Then:

```bash
.venv/bin/python -m dictation_server add-user NAME
```

```bash
sudo systemctl enable --now dictation-server
```

```bash
.venv/bin/python -m dictation_server code
```

The last command prints the **security code** that each device shows when it
signs in. `hostname -I` prints the address devices should use.

On a machine with no NVIDIA card (a test VM, for example) use
`bash linux/setup-server.sh --cpu`, which runs the Parakeet engine on the
processor instead.

## Network and firewall

- **Inbound:** TCP 8765 from the home network. With `ufw`:
  `sudo ufw allow from 192.168.1.0/24 to any port 8765 proto tcp`
  (with the home network's own range). This is tighter than the
  `sudo ufw allow 8765/tcp` the setup script suggests, and is the better rule
  on a machine that also hosts internet-facing services.
- **The router must not forward 8765.** To use dictation away from home, use
  a VPN into the home network.
- **Other services on this machine should not be able to reach 8765.** If the
  web server or telehealth server runs in a VM on its own network, block that
  network from the host's port 8765. Nothing else needs to talk to this server.
- **Outbound:** `huggingface.co` and its download hosts, for the speech model.
  Once the model is downloaded the server still makes a brief check there at
  each start; it does not need the internet while running.
- **VPN apps on the server** (Mullvad and the like) block the home network by
  default. "Local network sharing" must be on, or devices cannot connect.
- **Encryption** is built in: the server makes its own certificate on first
  start and devices remember its fingerprint. It needs no domain name, no
  certificate authority and no reverse proxy. If one is wanted anyway,
  `serve --no-tls --host 127.0.0.1` makes it plain HTTP on the machine itself
  for a proxy to wrap.

## What it stores, and what to back up

Everything the server owns is in `~/.local/share/dictation-server/` of the
service's user (override with `--data FOLDER`):

| File | Holds | If lost |
|---|---|---|
| `server.db` | Accounts (password hashes), each device's public key, the shared settings, the macro catalog | Every device must sign in again; shared shortcuts and vocabulary must be re-entered on one device |
| `cert.pem`, `key.pem` | The server's certificate and its private key | A new one is made, the security code changes, and every device must sign in again |

Back up that folder. It is small. Keep `key.pem` private (it is created
readable only by its owner).

Not worth backing up:

- `~/.cache/huggingface/` holds the downloaded speech model (1.6 GB); it is
  fetched again if missing.
- The project folder and its `.venv` are rebuilt by cloning and running the
  setup script.

**It does not store** audio or the text of what was said, and neither appears
in its log. Audio exists only in memory while a phrase is being transcribed.

## Running it

| To | Command |
|---|---|
| See whether it is running | `systemctl status dictation-server` |
| Read its log | `journalctl -u dictation-server -n 50` |
| Restart it | `sudo systemctl restart dictation-server` |
| List signed-in devices | `.venv/bin/python -m dictation_server devices` |
| Sign a device out for good | `.venv/bin/python -m dictation_server revoke DEVICE_ID` |
| Change a password | `.venv/bin/python -m dictation_server add-user NAME` (same name) |
| Show the security code | `.venv/bin/python -m dictation_server code` |

The service starts at boot, after the network is up, and restarts itself five
seconds after a crash. Starting takes 5 to 15 seconds while the model loads;
the very first start also downloads the model.

To change how it runs (another port, another model, an older card needing
`--compute-type float32`), edit the `ExecStart` line of
`/etc/systemd/system/dictation-server.service`, then
`sudo systemctl daemon-reload` and restart. `serve --help` lists the options.

## Updating

```bash
cd ~/Dictation-Software-For-Me && git pull
```

```bash
bash linux/setup-server.sh
```

```bash
sudo systemctl restart dictation-server
```

Running the setup script again is safe: it updates the libraries and rewrites
the service file, and leaves accounts, devices and the certificate alone.
A hand-edited `ExecStart` line is overwritten, so reapply any such change.

## Sharing the machine with the other projects

- **Graphics card:** the dictation server assumes it can use the card whenever
  a phrase arrives. If another project also uses the card, they share its
  memory; the dictation server needs about 2 GB of it.
- **Processor and memory:** light and bursty. A phrase takes a fraction of a
  second on the card.
- **Ports:** 8765 only. It does not use 80 or 443.
- **Start order:** independent of the other projects.
- **Isolation:** it runs on the host, so the internet-facing projects should
  be the ones boxed into VMs, with their network kept away from port 8765.

## Checked and not checked

- Confirmed on a real Ubuntu system (a VM): the `--cpu` setup, the service
  starting at boot, a Windows PC signing in and dictating through it, and the
  fallback when the server is stopped.
- **Not yet run anywhere:** the graphics-card path on Linux (the setup script
  without `--cpu`, with the NVIDIA libraries it installs). Expect to check the
  first start's log for a line saying the card could not be used.
- A paused or suspended machine answers nothing and takes a few minutes to be
  reachable again after it resumes. Sleep should be switched off on the server.
