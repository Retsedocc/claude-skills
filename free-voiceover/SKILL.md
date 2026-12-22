---
name: free-voiceover
description: Turns a script into a finished voice-over plus the exact time of every word, free and on the user's own computer. Use when the user needs a voice-over, narration, AI voice or text to speech, wants a voice.wav, timings.json or captions file for a video, wants to design a new AI narrator, or has a video skill that asks for a voice-over with word timings.
---

# Free voice-over

Script in. Out come `voice.wav`, `timings.json` (every word with start and end), `captions.srt` and `report.txt`. The voice model is Qwen3-TTS, and Whisper listens to every part and catches wrong words. After setup nothing leaves the computer and there are no credits.

`SKILL_DIR` is the folder this file is in. Use `python3` on Mac and Linux, `py -3.12` or `python` on Windows.

## 1. Setup, once

1. Run `python SKILL_DIR/scripts/setup.py --check`. It changes nothing.
2. Tell the user in plain words what is missing and the download size: about 10 GB in total, about 4 GB more with `--design`. If there is no NVIDIA card, say that it will be slow and that it is less tested. **Wait for their OK.**
3. If Python 3.10-3.12 or ffmpeg is missing, offer to install it (winget on Windows, Homebrew on Mac).
4. Run `python SKILL_DIR/scripts/setup.py` in the background. Add `--design` only if they want to invent their own voice. If it stops, run it again; finished steps are kept.

## 2. Pick a voice

`python SKILL_DIR/scripts/voice.py voices` lists them. The wav files are in `SKILL_DIR/voices` and `~/.free-voiceover/voices`, so the user can listen first.

Suggest a voice of their own. The starter voices are the same for everybody who has this skill.

- **Design one:** `voice.py design my_narrator --desc "A woman in her thirties, warm and a little dry, talks like she is telling a friend a story. Natural, close microphone, not an announcer."` Describe age, tone, mood and manner. Try other `--seed` numbers with `--replace` until they like it.
- **Their own voice:** `voice.py add me recording.wav --text "the exact words in the recording"`, 10-20 seconds, quiet room, normal talking.

Only add a recording of the user, or of someone who clearly agreed to it. Refuse celebrities, other creators and anyone who hasn't agreed.

## 3. Prepare the script

Save it as `script.txt`, one sentence per line. An empty line makes a longer pause.

Numbers, years, short forms and unusual names are often read wrong. For those lines write what to show, two bars, then what to say:

```
In 1849, Hunt got patent 6,281. || In eighteen forty-nine, Hunt got patent six thousand two hundred eighty-one.
```

Don't change the user's words beyond that without asking.

## 4. Make it

```
python SKILL_DIR/scripts/voice.py speak script.txt --voice NAME --out vo
```

Run it in the background. It records in short parts, checks each one, records bad ones again (3 rounds at most) and joins the best takes. Running it again after editing the script records only the parts that changed.

- `--tempo 1.07` is the default speed. 1.0 is slower, about 1.17 is the most that still sounds natural.
- `--pause 0.28` is the gap between parts, in seconds.
- `--redo 3 5` records those parts again.
- `--language Spanish` and others: Chinese, Japanese, Korean, German, French, Russian, Portuguese, Italian. Tested in English.

Warnings about SoX, flash-attn and pad_token_id are harmless. Don't install anything for them.

Run one voice job at a time. If the graphics card runs out of memory, close games and browsers, or set up again with `--small`.

## 5. Hand it over

Read `report.txt`. Tell the user the length and every `LISTEN` line in plain words, and ask them to listen once. The checks catch missing and wrong words. They can't hear bad acting or a name said slightly wrong, so never call it perfect.

If a word is wrong, fix that line with `||` and run the command again.

`timings.json` is a list of `{"word", "start", "end", "line"}` in seconds, spelled as in the script. If another skill wants a different format, convert it.

If the video goes online, remind the user once that some platforms have rules about AI voices.
