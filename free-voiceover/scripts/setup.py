"""Set up free-voiceover: its own Python environment, the packages and the voice model.

  python setup.py --check            show what is there and what would be downloaded, change nothing
  python setup.py                    install (safe to run again, it continues where it stopped)
  python setup.py --design           also get the model that invents new voices
  python setup.py --small            use the smaller voice model (for graphics cards under 8 GB)

Everything goes into ~/.free-voiceover (or the folder in FREE_VOICEOVER_HOME). Delete that folder to uninstall.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

HOME = Path(os.environ.get("FREE_VOICEOVER_HOME", Path.home() / ".free-voiceover"))
ENV = HOME / "env"
PY = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
TORCH = "2.7.1"
PACKAGES = ["qwen-tts==0.1.1", "faster-whisper==1.2.1", "soundfile"]
MODELS = {"big": "Qwen/Qwen3-TTS-12Hz-1.7B-Base", "small": "Qwen/Qwen3-TTS-12Hz-0.6B-Base", "design": "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"}


def gpu():
    """(name, GB) of the NVIDIA card, or None"""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=20)
        name, mb = r.stdout.strip().splitlines()[0].rsplit(",", 1)
        return name.strip(), round(int(mb) / 1024, 1)
    except Exception:
        return None


def done(which):
    return (HOME / "models" / which / ".complete").exists()


def run(*cmd):
    print(">", " ".join(str(c) for c in cmd), flush=True)
    if subprocess.run([str(c) for c in cmd]).returncode:
        sys.exit("\nThat step failed. The message above says why. Fix it and run setup.py again, finished steps are kept.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--design", action="store_true")
    ap.add_argument("--small", action="store_true")
    a = ap.parse_args()

    card = gpu()
    main_model = "small" if a.small or (card and card[1] < 7.5) else "big"
    want = [main_model] + (["design"] if a.design else [])
    ok_python = (3, 10) <= sys.version_info[:2] <= (3, 12)

    print(f"Python      {sys.version.split()[0]} {'ok' if ok_python else 'NOT SUPPORTED: use Python 3.10, 3.11 or 3.12'}")
    print(f"ffmpeg      {'ok' if shutil.which('ffmpeg') else 'MISSING: install it first'}")
    print(f"Graphics    {f'{card[0]}, {card[1]} GB' if card else 'no NVIDIA card found: it will run on the processor, which is much slower'}")
    print(f"Folder      {HOME}")
    print(f"Packages    {'installed' if (HOME / 'packages.ok').exists() else 'to install'}")
    for w in want:
        print(f"Model       {MODELS[w]}: {'installed' if done(w) else 'to download'}")
    space = HOME if HOME.exists() else HOME.parent
    print(f"Free space  {shutil.disk_usage(space).free / 1e9:.0f} GB (a full install needs about 15 GB)")
    if a.check:
        return
    if not ok_python or not shutil.which("ffmpeg"):
        sys.exit("\nFix the lines marked above, then run this again.")

    HOME.mkdir(parents=True, exist_ok=True)
    if not PY.exists():
        print("Making the environment...", flush=True)
        venv.create(ENV, with_pip=True)
    if not (HOME / "packages.ok").exists():
        index = "https://download.pytorch.org/whl/" + ("cu128" if card else "cpu")
        extra = [] if sys.platform == "darwin" else ["--index-url", index]
        run(PY, "-m", "pip", "install", f"torch=={TORCH}", f"torchaudio=={TORCH}", *extra)
        run(PY, "-m", "pip", "install", *PACKAGES)
        (HOME / "packages.ok").write_text("ok")
    for w in want:
        if not done(w):
            folder = HOME / "models" / w
            run(PY, "-c", f"from huggingface_hub import snapshot_download; snapshot_download({MODELS[w]!r}, local_dir={str(folder)!r})")
            (folder / ".complete").write_text("ok")
    (HOME / "config.json").write_text(json.dumps({"model": main_model}))
    print("\nReady.")


if __name__ == "__main__":
    main()
