# Local engine and TTS feasibility for the video capability v2

This document is the repository copy of the engine and TTS feasibility research of the video capability v2. The harness research lane wrote it on 2026-12-19 on the Windows box of the owner, with no administrator access and every tool installed per user. The owner rejected the static-cards demo, so the lane answered one question: which licenses and which local engines can carry a deterministic narrated motion-graphics provider on a CPU-only machine. The per-user tool locations below are the recorded install points. The lane ran research only: the proofs are evidence, and no product code carries them.

## 1. License findings

### Remotion: custom two-tier license, risk for an organization

The license text came from the `LICENSE.md` file of `remotion-dev/remotion`, main branch.

- The Free License covers an individual, a for-profit organization with up to 3 employees, a non-profit, or someone still evaluating.
- Anyone else must buy a Company License. See the pricing page at remotion.dev.
- Risk: the free tier is measured by the headcount of the legal entity. An organization with agent contributors sits in a gray zone. The license text counts employees of the entity, and an agent fleet inside a larger organization plausibly exceeds the 3-person tier even though the agents are not people. The FAQ defers edge cases to the vendor. This is a real license exposure for a harness whose whole point is many machine contributors, and a purchase decision is not ours to make.
- Verdict: note the risk, do not build on Remotion.

### Motion Canvas: MIT

The license text came from the `LICENSE` file of `motion-canvas/motion-canvas`, main branch: MIT, Copyright (c) 2022 motion-canvas. No headcount or use restrictions.

Runtime requirements, from the motioncanvas.io docs quickstart and rendering pages, current package version ^3.11.0:

- Node.js version 16 or greater. This box has Node v22.20.0 per-user at `%USERPROFILE%\tools\node\node-v22.20.0-win-x64`, so the requirement is met.
- Project scaffold: `npm init @motion-canvas@latest`, TypeScript or JavaScript, vite dev server for the editor preview at localhost:9000.
- Rendering: the editor renders the frame range to PNG/JPEG/WebP images in the project output directory. The docs then say to convert the frames to video with a tool like ffmpeg. No bundled ffmpeg. The final mp4 step is ours.
- The project self-describes as "designed to create informative vector animations and synchronize them with voice-overs", which is exactly our use case.

### MoviePy: MIT

The license text came from the `LICENCE.txt` file of `Zulko/moviepy`, master branch: MIT, Copyright (c) 2015 Zulko. Current version on PyPI: 2.2.1, checked through the PyPI JSON API, classifier `License :: OSI Approved :: MIT License`.

### kokoro-onnx and Kokoro-82M: MIT code, Apache-2.0 model

- `thewh1teagle/kokoro-onnx` `LICENSE`, main branch: MIT, Copyright (c) 2025 github.com/thewh1teagle.
- `hexgrad/kokoro`, the Kokoro-82M model repository, `LICENSE`: Apache-2.0. Commercial use permitted.
- Model assets from the GitHub release tag `model-files-v1.1` at github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.1:
  - `kokoro-v1.0.onnx`, 325,505,369 bytes (about 310 MiB), sha256 `beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a`
  - `voices-v1.0.bin`, 28,214,398 bytes (about 26.9 MiB), 54 voices, sha256 `bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d`
- Runs on CPU through onnxruntime, no GPU needed. Both local hashes were verified with `Get-FileHash` and match the release digests exactly.

## 2. The kokoro TTS proof on CPU

### Environment

- venv: `%USERPROFILE%\tools\kokoro\venv`, Python 3.13.14.
- The first attempt used Python 3.14.10 from `%USERPROFILE%\tools\python314`. kokoro-onnx from git declares `requires-python <3.14,>=3.10` and refused to install, so the venv was rebuilt on the Store Python 3.13 that the manim venv already uses.
- Installed packages:
  - kokoro-onnx 0.4.7 from PyPI first. This failed against the current re-exported model with `onnxruntime ... INVALID_ARGUMENT : Unexpected input data type. Actual: (tensor(int32)), expected: (tensor(float))`. The release assets were re-uploaded 2026-08-18 and now target the newer kokoro-onnx API (0.6.x), while PyPI still tops out at 0.4.7.
  - Fix: `pip install git+https://github.com/thewh1teagle/kokoro-onnx.git` gives kokoro-onnx 0.6.1, which works with the re-exported model.
  - soundfile 0.14.0, onnxruntime 1.32.0, plus phonemizer-fork 3.3.1 and espeakng-loader 0.2.4. The espeak-ng DLL ships in the wheel, so no system espeak install is needed on Windows.
- Model files: `%USERPROFILE%\tools\kokoro\kokoro-v1.0.onnx` and `%USERPROFILE%\tools\kokoro\voices-v1.0.bin`, hashes verified in section 1.

### Generation commands and result

The script `%USERPROFILE%\tools\kokoro\gen_narration.py` loads the model, then for each voice calls `kokoro.create(TEXT, voice=voice, speed=1.0, lang="en-us")` with the text:

> Phreak renders narrated motion graphics locally. Every frame is deterministic, captions are burned from the narration timing, and no cloud service is involved.

API note: the 0.6.1 signature is `create(text, voice, speed=1.0, lang='en-us', is_phonemes=False, trim=True, sentence_pause=0.25, clause_pause=0.1, continuous=False)`. The parameter is `lang`, not `language`. The call returns `(samples, sample_rate)`.

Timings, wall clock around `create()` only, model load excluded:

| file | voice | sample rate | audio duration | wall time | ratio |
|---|---|---|---|---|---|
| sample1_af_heart.wav | af_heart | 24 kHz | 10.29 s | 10.49 s | 0.98x (cold, includes first-inference warmup) |
| sample2_af_bella.wav | af_bella | 24 kHz | 10.53 s | 5.94 s | 1.77x (steady state) |

Steady-state throughput on this CPU: about 1.7 to 1.8 seconds of audio per second of wall time. A 10-minute narration track costs roughly 5.5 to 6 minutes of CPU.

### Output check

Both wavs exist and are valid PCM. They were generated from identical text at speed 1.0:

- sample1_af_heart.wav, 494,060 bytes (10.29 s x 24,000 Hz x 2 bytes plus header), voice af_heart, US female.
- sample2_af_bella.wav, 505,260 bytes (10.53 s), voice af_bella, US female with a different timbre.

The 0.24 s duration difference between voices is itself evidence the two renders are genuinely different voice profiles. Duration and size are consistent with clean 16-bit mono output. Kokoro is a neural TTS, so quality is well above the robotic espeak-ng fallback, and no espeak fallback was needed.

Per-beat timing: kokoro-onnx 0.6.x also exposes `create_timed()`, which uses the duration output of the model for word-level timestamps. That is the input an srt or caption track needs, straight from the same model.

## 3. The ffmpeg capability proof

Binary: `%USERPROFILE%\tools\manim\venv\Lib\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v9.0.2.exe` (gyan.dev essentials build, ffmpeg 9.0.2, gcc 16.2.0 MSYS2).

- Encoders present: `libx264` (H.264/AVC) and native `aac` (plus aac_mf).
- Filter check: both `subtitles` and `ass` filters are present, reported as "using the libass library". libass IS included in this build.
- Mux test: a color source plus the af_heart wav produced a real mp4 of 151,091 bytes: h264 High 1280x720 yuv420p plus aac 24 kHz mono. Real mp4, aac audio, h264 video.

```
ffmpeg -f lavfi -i color=c=navy:s=1280x720:r=30 -i sample1_af_heart.wav -shortest -c:v libx264 -pix_fmt yuv420p -c:a aac -b:a 128k mux-test.mp4
```

- Burn test: the subtitles filter with `subtitles=test.srt:force_style='FontSize=20'` produced burn-test.mp4 of 182,781 bytes. The probe shows Duration 00:00:10.29, h264 1280x720 plus aac. Caption burn through libass WORKS.
- Windows gotcha, recorded twice: backslash paths inside a `-vf` filter get eaten by the ffmpeg filter parser. The error was `Unable to parse "original_size" option value "Usersm0klus01..."`. Run ffmpeg with its working directory set to the media folder and use relative paths in the subtitles filter, or use escaped forward slashes.

## 4. Engine comparison: deterministic motion graphics, 720p30 mp4, CPU

| criterion | MoviePy 2.2.1 + Pillow | Motion Canvas 3.11 | Remotion | manim (status quo) |
|---|---|---|---|---|
| license | MIT | MIT | custom, a Company License is likely needed for an organization | MIT |
| runtime | pure Python, no new runtime | TypeScript + vite + Node (16 or greater, v22.20.0 present) | React + Node | Python, present |
| render model | frame-by-frame Python draw calls into Pillow, encoded by ffmpeg | editor-rendered frames (PNG/JPEG/WebP), mp4 via external ffmpeg | same shape as Motion Canvas | scene objects, Cairo/ffmpeg |
| deterministic 1280x720@30 | yes, by construction (pure function of inputs) | yes in principle, the render path runs through a browser runtime | same | yes but authoring-bound |
| per-beat timing from narration wavs | trivial: read wav durations with soundfile, schedule beats | possible, needs a JSON handoff to the TS side | same | awkward |
| captions | burn srt via the ffmpeg subtitles filter, proven above | burn in post via the same ffmpeg step | same | limited |
| mp4 assembly (aac + h264) | via the proven imageio-ffmpeg binary | via the same binary, out of band | via the same binary | via ffmpeg |
| kinetic typography | manual (per-word or per-char placement, own easing) but fully controlled | strong: tweening, generators, signals, transforms | strong | weak for this style |
| animated bars, progress arcs, slide-zoom | straightforward Pillow primitives and easing functions | straightforward, better easing library | strong | scene-design ceiling |
| implementation effort for a Python pack tool | low: one Python module, no out-of-band runtime | medium: node project pinned per-user, node invoked out of band by the provider, JSON contract between Python and TS | same as Motion Canvas plus the license risk | already failed the owner |
| why it fits or fails | fits: everything in-process, deterministic, proven assembly chain | fits technically, costs a second runtime and a process boundary | license risk | failed: the scene-design skill of the author is the ceiling, the output was static text cards |

## 5. Recommendation

Primary: **MoviePy 2.2.1 + Pillow**, with the proven imageio-ffmpeg binary as the assembler. It keeps the whole provider in Python, one runtime and one process, with deterministic frames from pure functions. It supports full easing control for kinetic typography, animated bars and progress arcs. It drives per-beat timing directly from the kokoro wav durations through soundfile. It burns captions through the libass-backed subtitles filter proven above. TTS sits beside it in a per-user venv and is Apache-2.0 and MIT clean.

Runner-up: **Motion Canvas** (MIT, Node 16 or greater, voice-over sync is its stated purpose). It is the better motion-design ceiling if the Pillow ceiling of MoviePy proves too low, at the cost of a second runtime and an out-of-band node invocation from the Python pack tools.

Remotion is functionally equivalent to Motion Canvas but carries the org-size license risk, so it is not recommended. Pure manim stays retired for this surface.
