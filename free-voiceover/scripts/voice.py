"""free-voiceover: script in, voice-over and word timings out. Runs on this computer.

  python voice.py voices                                     list the voices
  python voice.py speak script.txt --voice NAME --out vo     record, check, redo bad parts, join, time every word
        [--tempo 1.07] [--pause 0.28] [--takes 3] [--redo 2 5] [--language English] [--cpu]
  python voice.py design NAME --desc "how the voice sounds"  invent a new voice (needs setup.py --design)
  python voice.py add NAME clip.wav --text "exact words"     use your own voice, from a clean 10-20 s recording

script.txt: one sentence per line. A line may hold "shown text || spoken text" when a name or number is read wrong.
An empty line makes a longer pause. Results in --out: voice.wav, timings.json, captions.srt, report.txt
"""
import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HOME = Path(os.environ.get("FREE_VOICEOVER_HOME", Path.home() / ".free-voiceover"))
PY = HOME / "env" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
BUILT_IN = Path(__file__).resolve().parent.parent / "voices"
MINE = HOME / "voices"
MAX_WORDS, MAX_LINES, LONG_PAUSE, SR = 46, 4, 0.6, 48000
SAMPLE = ("Last summer I found an old radio in my grandfather's garage, and I almost threw it away. Then I plugged it in, just to see what would happen. "
          "It worked. And the strange part is, somebody had left a note inside.")


def voices():
    found = {}
    for folder in (BUILT_IN, MINE):
        for f in sorted(folder.glob("*.json")) if folder.exists() else []:
            if f.with_suffix(".wav").exists():
                found[f.stem] = f.with_suffix(".wav")
    return found


def words(s):
    s = re.sub(r"(?<=\d),(?=\d)", "", s.lower()).replace("\u2019", "'").replace("-", " ").replace("%", " percent")
    s = re.sub(r"([$\u00a3\u20ac])(\d+(?:\.\d+)?)", lambda m: f"{m[2]} " + {"$": "dollars", "\u00a3": "pounds", "\u20ac": "euros"}[m[1]], s)
    return re.findall(r"[^\W_]+(?:'[^\W_]+)*", s)


def load_script(path):
    """[(shown, spoken, long pause after)]"""
    out = []
    for raw in Path(path).read_text(encoding="utf-8-sig").splitlines():
        if not raw.strip():
            if out:
                out[-1][2] = True
            continue
        shown, _, spoken = (p.strip() for p in raw.partition("||"))
        out.append([shown, spoken or shown, False])
    if not out:
        sys.exit("The script is empty.")
    return out


def make_sections(lines):
    """Short groups of sentences: long enough to sound natural, short enough that the voice stays the same."""
    blocks, cur = [], []
    for i, line in enumerate(lines):
        cur.append(i)
        if line[2]:
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)
    out = []
    for block in blocks:                              # even parts: a lone short sentence comes out in a different pitch
        size = [len(lines[i][1].split()) for i in block]
        count = min(len(block), max(-(-sum(size) // MAX_WORDS), -(-len(block) // MAX_LINES)))
        parts, so_far = [[] for _ in range(count)], 0
        for i, n in zip(block, size):
            parts[min(count - 1, int((so_far + n / 2) / sum(size) * count))].append(i)
            so_far += n
        out += [p for p in parts if p]
    return [dict(n=k, lines=c, say=" ".join(lines[i][1] for i in c), pause=lines[c[-1]][2]) for k, c in enumerate(out, 1)]


def load_qwen(which, cpu):
    import torch
    from qwen_tts import Qwen3TTSModel
    folder = HOME / "models" / which
    if not (folder / ".complete").exists():
        sys.exit(f"The {which} model isn't installed. Run setup.py{' --design' if which == 'design' else ''} first.")
    gpu = torch.cuda.is_available() and not cpu
    print("Loading the voice model on the", "graphics card" if gpu else "processor (slow)", flush=True)
    return Qwen3TTSModel.from_pretrained(str(folder), device_map="cuda:0" if gpu else "cpu", dtype=torch.bfloat16 if gpu else torch.float32, attn_implementation="sdpa")


def load_whisper(language):
    from faster_whisper import WhisperModel
    return WhisperModel("small.en" if language == "English" else "small", device="cpu", compute_type="int8", download_root=str(HOME / "models" / "whisper"))


def problems(want, heard):
    """Differences that matter. Numbers and near-spellings are only Whisper writing it differently."""
    bad = []
    for tag, a, b, c, d in difflib.SequenceMatcher(None, want, heard, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        x, y = "".join(want[a:b]), "".join(heard[c:d])
        if x == y or (x and y and (re.search(r"\d", x + y) or difflib.SequenceMatcher(None, x, y).ratio() >= 0.6)):
            continue
        bad.append([" ".join(want[a:b]), " ".join(heard[c:d])])
    return bad


def pitch(x):
    import librosa
    import numpy as np
    p = librosa.yin(x, fmin=60, fmax=400, sr=16000, frame_length=1024, hop_length=256)
    e = librosa.feature.rms(y=x, frame_length=1024, hop_length=256)[0]
    k = min(len(p), len(e))
    return round(float(np.median(p[:k][e[:k] > np.quantile(e, 0.5)])), 1)


def check_take(f, section, asr, lang):
    import librosa
    import numpy as np
    x, _ = librosa.load(f, sr=16000)
    loud = np.flatnonzero(np.abs(x) > 0.02)
    if len(loud) < 1600:
        return dict(bad=[["everything", "silence"]], hz=0, wps=0, gap=9)
    want = words(section["say"])
    heard = words(" ".join(s.text for s in asr.transcribe(x, language=lang, beam_size=5)[0]))
    return dict(bad=problems(want, heard), hz=pitch(x), wps=round(len(want) / ((loud[-1] - loud[0]) / 16000), 2), gap=round(float(np.max(np.diff(loud))) / 16000, 2))


def judge(checks, sections, own):
    """best take per section, and the sections that still have a problem"""
    import numpy as np
    mid = float(np.median([c["hz"] for c in checks.values() if c["hz"]] + [own] * 3))      # own = pitch of the voice clip, it steadies short scripts
    off = lambda c: abs(12 * np.log2(c["hz"] / mid)) if c["hz"] else 99
    best, redo = {}, {}
    for s in sections:
        mine = {k: c for k, c in checks.items() if int(k.split("_")[0]) == s["n"]}
        k = min(mine, key=lambda k: 3 * len(mine[k]["bad"]) + off(mine[k]) + 4 * max(0, mine[k]["gap"] - 0.9))
        c, why = mine[k], []
        if c["bad"]:
            why.append("words: " + "; ".join(f"'{a}' sounded like '{b}'" for a, b in c["bad"]))
        if off(c) > 2.5:
            why.append("pitch is different from the rest")
        if c["gap"] > 1.3:
            why.append(f"silence of {c['gap']} s")
        if not 1.6 < c["wps"] < 4.5:
            why.append(f"odd speed ({c['wps']} words a second)")
        best[s["n"]] = k
        if why:
            redo[s["n"]] = why
    return best, redo


def speak(a):
    import numpy as np
    import soundfile as sf
    import torch
    found = voices()
    if a.voice not in found:
        sys.exit(f"No voice called {a.voice}. There is: {', '.join(found) or 'none yet'}")
    if not Path(a.script).exists():
        sys.exit(f"Can't find {a.script}")
    lines = load_script(a.script)
    sections = make_sections(lines)
    out, clip = Path(a.out), found[a.voice]
    takes = out / "takes"
    takes.mkdir(parents=True, exist_ok=True)

    # a take belongs to its exact words, voice and language, so edited parts are recorded again and the rest is kept
    db = takes / "takes.json"
    old = json.loads(db.read_text(encoding="utf-8")) if db.exists() else {}
    voice_id = hashlib.sha1(clip.read_bytes()).hexdigest()[:10]
    for s in sections:
        s["id"] = hashlib.sha1(f"{s['say']}|{voice_id}|{a.language}".encode()).hexdigest()[:12]
    ids = {s["id"]: s["n"] for s in sections}
    asr = load_whisper(a.language)
    lang = {"English": "en", "Chinese": "zh", "Japanese": "ja", "Korean": "ko", "German": "de", "French": "fr", "Russian": "ru", "Portuguese": "pt", "Spanish": "es", "Italian": "it"}[a.language]

    def table():
        return {f"{ids[v['id']]}_{f}": v for f, v in old.items() if v["id"] in ids and (takes / f).exists()}

    import librosa
    own = pitch(librosa.load(clip, sr=16000)[0])
    model = prompt = None
    force = set(a.redo or [])
    for attempt in range(1, a.takes + 1):
        have = table()
        counted = {int(k.split("_")[0]) for k in have}
        missing = [s for s in sections if s["n"] not in counted]
        if missing:
            todo = missing
        else:
            redo = set(judge(have, sections, own)[1]) if attempt > 1 or not force else set()
            todo = [s for s in sections if s["n"] in (redo | (force if attempt == 1 else set()))]
        if not todo:
            break
        if model is None:
            which = json.loads((HOME / "config.json").read_text())["model"]
            model = load_qwen(which, a.cpu)
            text = json.loads(clip.with_suffix(".json").read_text(encoding="utf-8"))["text"]
            prompt = model.create_voice_clone_prompt(ref_audio=str(clip), ref_text=text, x_vector_only_mode=False)
        print(f"Round {attempt}: recording {len(todo)} of {len(sections)} parts", flush=True)
        for s in todo:
            number = 1 + sum(v["id"] == s["id"] for v in old.values())
            torch.manual_seed(1000 * number + s["n"])
            wavs, sr = model.generate_voice_clone(text=[s["say"]], language=[a.language], voice_clone_prompt=prompt, max_new_tokens=900)
            name = f"{s['id']}_{number}.wav"
            sf.write(takes / name, wavs[0], sr)
            old[name] = dict(id=s["id"], **check_take(takes / name, s, asr, lang))
            db.write_text(json.dumps(old, indent=1, ensure_ascii=False), encoding="utf-8")
            print(f"  part {s['n']}: {len(wavs[0]) / sr:.1f} s", flush=True)

    have = table()
    best, left = judge(have, sections, own)
    parts, level = [], None
    for s in sections:
        f = takes / best[s["n"]].split("_", 1)[1]
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-af", f"atempo={a.tempo}", "-ar", str(SR), "-ac", "1", "-f", "f32le", "-"], stdout=subprocess.PIPE, check=True).stdout
        x = np.frombuffer(raw, np.float32).copy()
        loud = np.flatnonzero(np.abs(x) > 0.012)
        x = x[max(0, loud[0] - int(0.04 * SR)):loud[-1] + int(0.12 * SR)]
        fade = int(0.012 * SR)
        x[:fade] *= np.linspace(0, 1, fade)
        x[-fade:] *= np.linspace(1, 0, fade)
        rms = float(np.sqrt(np.mean(x[np.abs(x) > 0.02] ** 2)))
        level = level or rms
        parts += [x * np.clip(level / rms, 0.7, 1.4), np.zeros(int((a.pause + (LONG_PAUSE if s["pause"] else 0)) * SR), np.float32)]
    y = np.concatenate(parts[:-1])
    y = y / np.max(np.abs(y)) * 0.89
    wav = out / "voice.wav"
    sf.write(wav, y, SR)

    timed, guessed = time_words(wav, lines, asr, lang, len(y) / SR)
    (out / "timings.json").write_text(json.dumps(timed, indent=1, ensure_ascii=False), encoding="utf-8")
    write_srt(out / "captions.srt", timed)
    report = [f"{len(y) / SR:.1f} seconds, {len(timed)} words, voice {a.voice}", f"{guessed} word times were estimated from their neighbours"]
    for n, why in left.items():
        s = sections[n - 1]
        report.append(f"LISTEN to part {n} (lines {s['lines'][0] + 1}-{s['lines'][-1] + 1}): {'; '.join(why)}")
    if not left:
        report.append("Every part passed the checks. Still listen once, names can sound off without a check noticing.")
    (out / "report.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n" + "\n".join(report) + f"\n\nSaved in {out.resolve()}")


def time_words(wav, lines, asr, lang, length):
    """A time for every word of the script as written, from Whisper's word times."""
    import librosa
    sound, _ = librosa.load(wav, sr=16000)
    heard = [(w.start, w.end, words(w.word)) for s in asr.transcribe(sound, language=lang, beam_size=5, word_timestamps=True)[0] for w in s.words]
    flat = [(st, en, t) for st, en, ts in heard for t in ts]
    script = [(tok, n) for n, (shown, _, _) in enumerate(lines, 1) for tok in shown.split() if words(tok)]
    pieces = [(p, i) for i, (tok, _) in enumerate(script) for p in words(tok)]
    start, end = [None] * len(script), [None] * len(script)
    for tag, a, b, c, d in difflib.SequenceMatcher(None, [p for p, _ in pieces], [t for *_, t in flat], autojunk=False).get_opcodes():
        if tag == "equal" or (tag == "replace" and b - a == d - c):
            for (_, i), (st, en, _) in zip(pieces[a:b], flat[c:d]):
                start[i] = st if start[i] is None else min(start[i], st)
                end[i] = en if end[i] is None else max(end[i], en)
        elif tag == "replace":                       # 1849 against "eighteen forty nine": share the same stretch of time
            st, en, n = flat[c][0], flat[d - 1][1], b - a
            for k, (_, i) in enumerate(pieces[a:b]):
                s0, e0 = st + (en - st) * k / n, st + (en - st) * (k + 1) / n
                start[i] = s0 if start[i] is None else min(start[i], s0)
                end[i] = e0 if end[i] is None else max(end[i], e0)
    guessed, i = 0, 0
    while i < len(script):
        if start[i] is None:
            j = i
            while j < len(script) and start[j] is None:
                j += 1
            lo, hi = (end[i - 1] if i else 0.0), (start[j] if j < len(script) else length)
            for k in range(i, j):
                start[k], end[k] = lo + (hi - lo) * (k - i) / (j - i), lo + (hi - lo) * (k - i + 1) / (j - i)
            guessed += j - i
            i = j
        i += 1
    out, last = [], 0.0
    for (tok, n), st, en in zip(script, start, end):
        st = max(last, st)
        en = max(st + 0.02, en)
        out.append(dict(word=tok, start=round(float(st), 3), end=round(float(en), 3), line=n))
        last = st
    return out, guessed


def write_srt(path, timed):
    stamp = lambda t: f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{int(t % 60):02d},{int(round(t % 1 * 1000)) % 1000:03d}"
    groups, cur = [], []
    for w in timed:
        if cur and (len(cur) >= 7 or w["line"] != cur[-1]["line"]):
            groups.append(cur)
            cur = []
        cur.append(w)
    groups.append(cur)
    text = []
    for k, g in enumerate(groups):
        end = min(g[-1]["end"], groups[k + 1][0]["start"]) if k + 1 < len(groups) else g[-1]["end"]
        text.append(f"{k + 1}\n{stamp(g[0]['start'])} --> {stamp(max(end, g[0]['start'] + 0.1))}\n{' '.join(w['word'] for w in g)}\n")
    path.write_text("\n".join(text), encoding="utf-8")


def design(a):
    import soundfile as sf
    import torch
    MINE.mkdir(parents=True, exist_ok=True)
    if a.name in voices() and not a.replace:
        sys.exit(f"{a.name} already exists. Pick another name or add --replace.")
    model = load_qwen("design", a.cpu)
    torch.manual_seed(a.seed)
    wavs, sr = model.generate_voice_design(text=SAMPLE, language="English", instruct=a.desc, max_new_tokens=900)
    sf.write(MINE / f"{a.name}.wav", wavs[0], sr)
    (MINE / f"{a.name}.json").write_text(json.dumps({"text": SAMPLE, "about": a.desc}, indent=1), encoding="utf-8")
    print(f"Saved {MINE / (a.name + '.wav')}. Listen to it. Not right? Same command with --replace and another --seed.")


def add(a):
    if a.name in voices() and not a.replace:
        sys.exit(f"{a.name} already exists. Pick another name or add --replace.")
    if not Path(a.clip).exists():
        sys.exit(f"Can't find {a.clip}")
    MINE.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", a.clip, "-ac", "1", "-ar", "24000", str(MINE / f"{a.name}.wav")], check=True)
    (MINE / f"{a.name}.json").write_text(json.dumps({"text": a.text, "about": "own recording"}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Added {a.name}.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("voices")
    p = sub.add_parser("speak")
    p.add_argument("script")
    p.add_argument("--voice", required=True)
    p.add_argument("--out", default="vo")
    p.add_argument("--tempo", type=float, default=1.07)
    p.add_argument("--pause", type=float, default=0.28)
    p.add_argument("--takes", type=int, default=3)
    p.add_argument("--redo", type=int, nargs="+")
    p.add_argument("--language", default="English", choices=["English", "Chinese", "Japanese", "Korean", "German", "French", "Russian", "Portuguese", "Spanish", "Italian"])
    p.add_argument("--cpu", action="store_true")
    p = sub.add_parser("design")
    p.add_argument("name")
    p.add_argument("--desc", required=True)
    p.add_argument("--seed", type=int, default=11)
    p.add_argument("--replace", action="store_true")
    p.add_argument("--cpu", action="store_true")
    p = sub.add_parser("add")
    p.add_argument("name")
    p.add_argument("clip")
    p.add_argument("--text", required=True)
    p.add_argument("--replace", action="store_true")
    a = ap.parse_args()

    if a.cmd == "voices":
        for name, f in voices().items():
            print(f"{name:16} {json.loads(f.with_suffix('.json').read_text(encoding='utf-8')).get('about', '')}")
        return
    if getattr(a, "name", None) and not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", a.name):
        sys.exit("Use only letters, numbers, - and _ in a voice name.")
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is missing. Install it first.")
    if a.cmd == "add":
        return add(a)
    if Path(sys.prefix).resolve() != (HOME / "env").resolve():        # switch to the skill's own Python
        if not PY.exists():
            sys.exit("Not set up yet. Run setup.py first.")
        sys.exit(subprocess.run([str(PY), str(Path(__file__).resolve()), *sys.argv[1:]]).returncode)
    {"speak": speak, "design": design}[a.cmd](a)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
