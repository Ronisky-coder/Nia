# START HERE (Windows, from zero)

This folder is the whole project: nothing else is needed. You need **Windows 10 or 11, Python 3.11 or newer, and internet** for the first install.

## 1. Check Python

Open **PowerShell** and run:

```powershell
python --version
```

If it prints `Python 3.11` or higher (3.12 and 3.13 are fine), continue. If not, install Python from https://www.python.org/downloads/ and **tick "Add python.exe to PATH"**, then open a new PowerShell window.

## 2. Unzip to a folder on your Desktop

Download `Nia_complete.zip` (it goes to your Downloads folder), then run:

```powershell
$desk = [Environment]::GetFolderPath("Desktop")
New-Item -ItemType Directory -Force "$desk\Openwist" | Out-Null
Expand-Archive "$HOME\Downloads\Nia_complete.zip" -DestinationPath "$desk\Openwist" -Force
cd "$desk\Openwist\Nia"
dir
```

You should see `README.md`, `START_HERE.md`, `src`, `tests`, `results`, `video` and more.

## 3. Install and test in one command

```powershell
powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1
```

It finds Python, creates a private environment (`.venv`), installs Nia, runs the automated tests, then runs an 8-step demo. It takes a few minutes the first time. At the end you should see:

```
8 of 8 steps passed.
All good.
```

If the script stops, it prints a red `STOP:` line. Copy everything it printed and send it to me.

## 4. The same thing by hand (if you prefer)

```powershell
cd "$([Environment]::GetFolderPath('Desktop'))\Openwist\Nia"
python -m venv .venv
.\.venv\Scripts\Activate.ps1        # if blocked, first run: Set-ExecutionPolicy -Scope Process Bypass
python -m pip install --upgrade pip
pip install -e ".[dev]"
python scripts/dev.py test          # automated tests (about 190)
python scripts/try_it.py            # the 8-step end-to-end demo
```

Next time you open PowerShell, go to the folder and run `.\.venv\Scripts\Activate.ps1` again before using `nia`.

## 5. Things to try after it works

```powershell
nia --version
nia eval scenarios/toy --seeds 100-199 --out results/mine --split evaluation   # the held-out run (about a minute)
nia report results/mine                                                        # the results table
nia report results/evaluation                                                  # the results from the submission, for comparison
nia profile from-spec examples/robotforge/rover.json --out profiles/my_rover --max-speed 1.0
dir profiles\my_rover                                                          # profile.yaml, rules.yaml, provenance.json
notepad profiles\my_rover\profile.yaml                                         # every limit says derived, assumed or input
```

The demo video is `video\Nia_demo_3min.mp4`. The evidence clips are in `results\evaluation\videos\`.

## 6. Optional: the stricter checks

```powershell
python -m ruff check . --fix
python scripts/dev.py check          # lint, types and tests
```

These two tools have never been run on this code, so a few findings are possible. They do not mean it is broken. Send me the output and I will fix them.

## 7. If something goes wrong

| What you see | Do this |
|---|---|
| `python` is not recognised | Install Python and tick "Add to PATH"; open a new window |
| `running scripts is disabled` | `Set-ExecutionPolicy -Scope Process Bypass`, then retry |
| `pip install` fails or hangs | Check internet; try a phone hotspot; run it again |
| `nia` is not recognised | Run `.\.venv\Scripts\Activate.ps1` first |
| A test or demo step fails | Copy the whole output and send it to me |

## macOS and Linux

```bash
cd ~/Desktop && mkdir -p Openwist && unzip -o ~/Downloads/Nia_complete.zip -d Openwist && cd Openwist/Nia
bash setup_unix.sh
```

## What is inside

| Folder or file | What it is |
|---|---|
| `README.md` | The honest pitch and results |
| `src/nia` | The code: rules engine, wrapper, evidence log, evaluation, advisor, spec-to-profile bridge |
| `tests` | The automated tests |
| `profiles`, `scenarios` | Rule packs and test scenarios |
| `results` | The submission's measured results and evidence clips |
| `video` | The demo video, its generator and narration |
| `docs` | Design, protocol, roadmap pieces and the RobotForge integration notes |
| `NIA_ROADMAP.md`, `MUST_DO.md`, `MUSE_PROMPT.md` | Plan, checklist and prompts for working with Muse Code |

## What is not verified

The tests and the 8-step demo were run where this was written, with small stand-ins for two test libraries (the real ones could not run there). The setup scripts themselves were not run on a real Windows machine. Everything involving Meta Motivo, real robots and the Muse API is separate and is described in the README.
