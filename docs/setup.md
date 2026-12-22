# Setup Guide: Development Environment

Chronicle transcribes with NVIDIA Parakeet through `onnx-asr` and routes
questions with a local e5 embedding model, both running on ONNX Runtime (CPU).
There is no Whisper, faster-whisper or PyTorch dependency.

1) Python
   - Python 3.12 (64-bit). The pins in `requirements.txt` were verified on it.

2) Create a virtual environment in the project root
       py -3.12 -m venv .venv312
       .venv312\Scripts\activate

   Any `.venv*/` or `venv*/` folder is ignored by git.

3) Install dependencies
       pip install -r requirements-dev.txt

   `requirements-dev.txt` pulls in `requirements.txt` (everything the app
   imports) plus the test tools. Use `requirements.txt` alone for a runtime-only
   install.

   Keep `onnxruntime==1.20.1`: newer versions can fail to import on some
   Windows / Python 3.12 setups with a DLL initialization error.

4) OpenRouter API key
   - The assistant, summaries and live answers call OpenRouter. For
     development, create a `.env` file in the project root:
         OPENROUTER_API_KEY=sk-or-...
   - The key can also be saved from inside the app (Settings > API Key), which
     stores it in the Windows Credential Manager. `.env` / the environment
     variable wins when both are set.

5) Models
   - Two models come from Hugging Face:
     - Parakeet `nemo-parakeet-tdt-0.6b-v3` (speech-to-text)
     - `intfloat/multilingual-e5-small` (session routing embeddings)
   - Download them once with the model manager (resumable; Ctrl+C to stop):
         python -m src.model_manager
     About 2.6 GB for full-precision Parakeet (the default,
     `TRANSCRIPTION['quantization'] = None` in `src/config.py`) plus 0.5 GB
     for e5. Changing the quantization means running this again.
   - When running from source, models already in the default Hugging Face
     cache (`~/.cache/huggingface`) are reused; otherwise they go to
     `models/` in the data folder. Once installed, the app runs with
     `HF_HUB_OFFLINE=1` and never downloads a model mid-session.
   - Optional: set `HF_TOKEN` for faster / higher-limit downloads.

6) Run
       python -m src.main

   User data (`chronicle.db`, `sessions/`, `preferences.json`) lives in the
   project root when running from source. Set `CHRONICLE_DATA_DIR` to put it
   somewhere else.

7) Tests
       python -m pytest tests

8) Building the app folder (BU126)
       powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -SkipInstaller

   One command: it makes a fresh venv in `build\venv` from `requirements.txt`
   plus PyInstaller (never reuse `.venv312`, whose extra packages would be
   bundled), runs `packaging\chronicle.spec` and prints the size of
   `dist\Chronicle\` (about 280 MB). Add `-Test` to also run the unit suite in
   that venv first.
   - `dist\Chronicle\Chronicle.exe` runs on Windows 10/11 x64 with no Python
     installed. No models are bundled: the setup wizard downloads them.
   - The build fails if a database, `sessions\`, `preferences.json`,
     `setup_state.json`, `.env` or a `.wav` ends up in the folder.
   - The version is `APP_VERSION` in `src/config.py`. It sets the .exe
     version resource, the installer name, the setup wizard title and
     Settings > About.
   - `--onedir` on purpose: `--onefile` unpacks everything to a temp folder on
     every launch (slow, and more antivirus false positives).
   - `packaging\hooks\` overrides PyInstaller hooks that do not fit the pinned
     packages (`webrtcvad-wheels`).

9) Building the installer (BU127)
   - Install Inno Setup 6.3 or later (https://jrsoftware.org/isinfo.php). The
     script looks for `ISCC.exe` on PATH, in the default install folders, or
     in `$env:ISCC`.
   - Run the full build:
         powershell -ExecutionPolicy Bypass -File packaging\build.ps1
     It builds `dist\Chronicle\`, then runs `packaging\chronicle.iss` and
     writes `dist\ChronicleSetup-<APP_VERSION>.exe`. The first run downloads
     `vc_redist.x64.exe` from Microsoft into `packaging\redist\` (ignored by
     git) to bundle it.
   - What the installer does:
     - "Install for me only" (default, no admin rights,
       `%LOCALAPPDATA%\Programs\Chronicle`) or "for all users"
       (`C:\Program Files\Chronicle`, admin prompt). The folder page always
       shows, so any path or drive can be chosen.
     - Start-menu shortcut, optional desktop shortcut.
     - Installs the Visual C++ 2015-2022 runtime only if 14.40 or later is
       missing (registry check). On a "just me" install this is the one case
       that shows a UAC prompt.
     - Refuses to install or uninstall while Chronicle runs (it holds the
       `Chronicle-AppRunning` mutex, `APP_MUTEX` in `src/main.py`).
     - "Launch Chronicle" on the last page opens the setup wizard on a first
       install.
     - The `AppId` GUID in `chronicle.iss` must never change: upgrades find the
       previous install through it. User data, models and the API key are not
       in the install folder, so upgrades keep them.
   - The uninstaller removes the app and its shortcuts, then asks (default: No)
     whether to delete the user data too: Chronicle's files in the data folder
     named by `%APPDATA%\Chronicle\location.json`, that pointer file, and the
     saved API key. It only deletes Chronicle's own files and removes the data
     folder only if nothing else is left in it. For an all-users install, the
     question is about the data of the user running the uninstaller.
   - The installer is not code-signed, so Windows SmartScreen shows "Windows
     protected your PC" (More info > Run anyway).

10) Google Calendar sign-in (BU130)
   Chronicle signs in with an OAuth "Desktop app" client from a Google Cloud
   project. To create one (for the bundled Chronicle client, or for your own
   custom client):
   - In https://console.cloud.google.com create a project, then enable the
     "Google Calendar API" (APIs & Services > Library).
   - OAuth consent screen (Google Auth Platform > Branding / Audience / Data
     access): user type "External", add the scope
     `https://www.googleapis.com/auth/calendar.events` (plus `openid` and
     `email`), and while the app is in "Testing" add every Google account that
     will sign in under Test users (at most 100). Until Google verifies the
     app, users see "Google hasn't verified this app" (Continue).
   - Clients > Create client > Application type "Desktop app", then download
     the JSON (it has an `installed` block; a "Web application" client is
     rejected).
   - Where the JSON goes:
     - Chronicle client, development: set `CHRONICLE_GOOGLE_CLIENT_ID` and
       `CHRONICLE_GOOGLE_CLIENT_SECRET` in the environment, or
       save the file as `google_oauth_client.json` in the project root.
     - Chronicle client, build: put `google_oauth_client.json` in the project
       root before running `packaginguild.ps1`; `chronicle.spec` bundles it
       when present. It is git-ignored.
     - Custom client: import the file in the app; it is copied to
       `google_client.json` in the data folder (also git-ignored).
   - The refresh token is stored in Windows Credential Manager (service
     `Chronicle`, user `google_calendar_refresh_token`), never in a file.

## Reproduce the Linux offscreen desktop test baseline

Run from the root of a separate clean checkout of the revision in
[BU277](build_plan/BU277.md), using the documented Python 3.12 environment.
The reference run used CachyOS Linux x86_64. Use the package versions listed in
BU277 when comparing exact results. No Chronicle session data, model cache,
provider credentials, desktop audio server, or physical device is required.
The reference runner also denied socket access, including loopback. This
accounts for the socket-dependent failures listed in BU277.

Set `test_python` to the absolute path of your Python 3.12 environment's
executable. Each invocation below creates a fresh home, cache, Chronicle
data directory and pytest workspace. The ALSA file gives PortAudio a null
output and avoids physical device discovery on headless Linux.

```bash
test_python=/absolute/path/to/.venv312/bin/python
run_offscreen() {
    local run_dir
    run_dir=$(mktemp -d /tmp/chronicle-tests.XXXXXX) || return
    mkdir -m 700 "$run_dir"/{home,data,runtime,cache,config} || return
    cat > "$run_dir/alsa.conf" <<'ALSA'
pcm.!default { type null }
ctl.!default { type hw card 999 }
ALSA
    time env -i PATH=/usr/bin:/bin LANG=C.UTF-8 HOME="$run_dir/home" \
        XDG_RUNTIME_DIR="$run_dir/runtime" XDG_CACHE_HOME="$run_dir/cache" \
        XDG_CONFIG_HOME="$run_dir/config" CHRONICLE_DATA_DIR="$run_dir/data" \
        ALSA_CONFIG_PATH="$run_dir/alsa.conf" QT_QPA_PLATFORM=offscreen \
        HF_HUB_OFFLINE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONUNBUFFERED=1 \
        timeout 300s "$test_python" -m pytest -o cache_dir="$run_dir/cache/pytest" \
        --basetemp="$run_dir/pytest" "$@"
}
run_offscreen --collect-only -q
run_offscreen -vv -ra -o faulthandler_timeout=15 --junitxml=/tmp/chronicle-run-1.xml
run_offscreen -vv -ra -o faulthandler_timeout=15 --junitxml=/tmp/chronicle-run-2.xml
```

The baseline suite exits with status 1 for the recorded test failures. Compare
the exact failed and skipped test IDs, as well as the totals. Status 124 means
the time limit expired before pytest could complete.

To verify physical loopback capture, run `python tests/test_system_audio.py`
in a native desktop session with a working default speaker. Play audio during
the ten-second capture and listen to `system_audio.wav` in the working
directory. The script overwrites that file, so run it from a scratch directory
using the absolute script path if you need to keep an existing recording.

For the physical microphone check, run `python tests/test_recording.py` with
a working default input device. Speak when prompted and check the reported
input level and stability. The script writes `/tmp/test_recording.wav`.

## Optional: transcribe on the graphics card (BU183)

The default install is CPU-only. On a machine with an NVIDIA card (driver with
CUDA 12 or newer), swap in the GPU build of ONNX Runtime:

```bash
python -m pip uninstall -y onnxruntime
python -m pip install -r requirements-gpu.txt
```

Then Settings → Storage & Performance → Background work → **Use graphics card**
(Auto) shows the card's name. Windows with AMD/Intel graphics: install
`onnxruntime-directml` instead. To go back to CPU-only, uninstall
`onnxruntime-gpu` and reinstall `requirements.txt`.

## Connect Claude Code or Codex to Chronicle

1. Record or import a session so Chronicle has a library to read.
2. Open **Settings → Integrations → AI coding tools** and turn it on.
3. Review **What agents may read** and **Tools exposed**. On a fresh setup, summaries,
   transcripts and screenshot descriptions are selected. Attached documents are unavailable.
   Turning off a category hides tools that depend on it. For example, session search uses
   both summaries and transcripts.
4. Click **Copy setup for Claude Code** or **Copy setup for Codex**. Paste and run the
   command in PowerShell on Windows or in your terminal on macOS or Linux. For other MCP
   clients, use **Copy JSON for other tools** and paste the server entry into the client's
   MCP configuration.
5. Start a new client session and ask it to summarize a specific Chronicle session.
   Restart the client after changing Chronicle permissions. The server reads permissions at startup.

The command uses the current Python environment and an absolute source path when run from
a checkout. Packaged builds use the Chronicle executable path. The current windowed Windows
package may lack usable standard streams for MCP. Use the source launch if the packaged
client cannot connect.

10) Resource benchmark (BU184)
    Developer tool that replays a stored session's audio and prints peak
    memory, average CPU, wall time and disk size, and writes a JSON file.
        python -m tools.benchmark sessions/session_001 --mode light
        python -m tools.benchmark sessions/session_001 --mode live --realtime --threads 2
        python -m tools.benchmark sessions/session_001 --mode light --json out.json
    - `live`: local Parakeet in 10 s windows. `light`: local Parakeet over each
      stored chunk back to back. Both need the models installed, but no audio
      device or network. Works on WAV chunks and compacted Opus audio.
    - `--realtime` paces the replay at real time (default is max speed);
      `--threads N` and `--precision full|int8` set Parakeet's options.
    - `cloud`: `--engine groq|openai|deepgram --allow-cloud-upload`. Without
      the flag and a saved key it stops before any audio is sent.
    - JSON defaults to `benchmark_<mode>.json` in the current folder.
