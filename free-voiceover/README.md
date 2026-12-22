# free-voiceover

A free Claude Code skill. Give it a script, get back a voice-over and the exact time of every word.

- `voice.wav`: the finished voice-over
- `timings.json`: start and end of every word
- `captions.srt`: captions
- `report.txt`: what to listen to again

The voice is made on your own computer with Qwen3-TTS. Whisper listens to every part and has bad ones recorded again. No account, no credits.

## What you need

- [Claude Code](https://claude.com/claude-code)
- Python 3.10, 3.11 or 3.12, and ffmpeg (Claude can install them for you)
- About 11 GB of free space, or 15 GB with the voice designer
- An NVIDIA graphics card. Tested on Windows 11 with an RTX 4060 Ti (8 GB). Everything else, Mac and Linux included, is untested.

## Install

1. Unzip it and put the `free-voiceover` folder in your project, in `.claude/skills`. Make those folders if they don't exist.
2. Open Claude Code in the project.
3. Copy the prompts below.

## The prompts from the video

**Step 1, install**

> Set up the free-voiceover skill. Check my computer first and tell me what you will download before you start.

**Step 2, get a voice** (pick one)

> Show me the voices that come with the free-voiceover skill and tell me where the files are so I can listen.

> Design me a narrator with the free-voiceover skill: [AGE], [HOW THE VOICE SOUNDS], [HOW THEY TALK]. Make 3 versions so I can choose.

> Add my own voice to the free-voiceover skill. The recording is [FILE] and in it I say: "[EXACT WORDS]"

**Step 3, the script**

> Put this script in script.txt, one sentence per line. If a number or a name could be read wrong, add how to say it after two bars. Don't change anything else. [YOUR SCRIPT]

**Step 4, make it**

> Make the voice-over from script.txt with the voice [NAME]. Then tell me which parts I should listen to again.

**Fix something**

> In line [NUMBER], "[WORD]" sounds wrong. It should sound like "[HOW TO SAY IT]". Fix only that.

## Good to know

- It's slow. In our test, 32 seconds of voice took about 2 minutes.
- It checks words, pitch and pauses. It can't hear bad acting, so listen once.
- Everybody gets the same three starter voices. Make your own if you want to stand out.
- Only use your own voice, or one from somebody who said yes.
- Messages about SoX or flash-attn are harmless. You don't need either one.
- To uninstall, delete the folder `.free-voiceover` in your user folder.

MIT license. The models and packages it downloads have their own licenses, listed in `LICENSE`.
