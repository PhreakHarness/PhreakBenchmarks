# Research-video patterns: how a research question becomes an explainer video

This document extends the two existing research documents of the video capability v2. `docs/research/platform-video-pipelines.md` records how AI text-to-video platforms build a video from a script. `docs/research/local-engine-feasibility.md` records which local engines and TTS voices run on this CPU-only box. The owner added a new direction on 2026-12-25: the capability must turn a research question, such as a request to research an arxiv paper and summarize it, into a strong explainer video. The video is not limited to one minute. Destinations are vertical shorts for a phone, formal desktop 16:9 videos and product videos. This document records the paper-to-video tooling, the story arc of the educators, the short-form mechanics, the multi-format strategy and the mapping to our provider. Every load-bearing claim carries the URL it was fetched from. Numbers we derived are labeled as derived where they appear.

## 1. Paper-to-video tooling

### NotebookLM Video Overviews

Google NotebookLM turns a set of sources into a narrated video. The launch post of 2025-07-29 describes the first format as narrated slides: the AI host creates new visuals and pulls images, diagrams, quotes and numbers from the user documents ([blog.google launch post](https://blog.google/innovation-and-ai/models-and-research/google-labs/notebooklm-video-overviews-studio-upgrades/)). The help center lists three formats today: Explainer, a structured overview that connects the dots, Cinematic, an immersive story for users 18 and over in English only, and Short, key concepts in about 60 seconds ([support.google.com](https://support.google.com/gemininotebook/answer/16454555)). Two mechanics matter for us:

- **Producer notes before render.** The user turns on review of producer notes, refines them with feedback in one pass, and only then starts the final render, which can take more than 30 minutes. The plan is a reviewable artifact, not a one-way generation ([support.google.com](https://support.google.com/gemininotebook/answer/16454555)).
- **Steering.** The user sets the focus topic, the learning goal and the audience before generation. The launch post gives the example of asking to explain the diagrams in a paper to a reader with no background ([blog.google launch post](https://blog.google/innovation-and-ai/models-and-research/google-labs/notebooklm-video-overviews-studio-upgrades/)).

### Paper2Video and PaperTalker

The lane asked to verify `zhai-lab/paper2video`. That repository does not exist. The GitHub search API shows the current home: `showlab/Paper2Video`, an MIT-licensed Python project with 2443 stars ([api.github.com search](https://api.github.com/search/repositories?q=paper2video&sort=stars)). Its agent PaperTalker takes LaTeX paper sources plus a reference image and a reference voice sample, and runs the ordered stages Slides, Subtitles, Speech, Cursor and Talking Head ([showlab/Paper2Video README](https://raw.githubusercontent.com/showlab/Paper2Video/main/README.md)). Slide layouts are refined with tree search before the later stages consume them. The README names GPT-4.1 or Gemini 2.5 Pro as the text and vision models, and a 48 GB NVIDIA A6000 as the minimum GPU for the full pipeline. Its benchmark side is also useful: PresentQuiz generates questions from the paper and checks that the video answers them, and IP Memory tests what a viewer remembers ([showlab/Paper2Video README](https://raw.githubusercontent.com/showlab/Paper2Video/main/README.md)).

### The open-source paste-a-paper wave

The same search lists three 2026 projects that mirror our shape. All descriptions come from the search result above, and the shared shape is the division of roles we need:

- `SunandBean/paper2video`: a Claude Code skill that turns an arxiv paper into a narrated, fact-checked explainer video with Three.js scenes, local Kokoro TTS and ffmpeg.
- `Lunamos/paper2video`: a Claude Code skill for a 3Blue1Brown-style explainer built with Remotion, with script, narration, captions and covers.
- `edwardyen724-g/paper2video`: Claude writes a Manim script, Kokoro does the voiceover, ffmpeg assembles the video, local TTS and no paid services.

A coding agent authors the scene plan or scene code, a local TTS makes the narration, and ffmpeg assembles the file. The model authors and deterministic code renders.

### Gamma, the slide-first cousin

Gamma generates presentations from a topic, from pasted text or from an imported file, in three modes named Generate, Paste and Import ([help.gamma.app](https://help.gamma.app/en/articles/7838093-how-do-i-create-a-new-presentation-document-or-webpage-in-gamma)). Pasted text splits into one card per section at a line of three hyphens, and the user can require the exact wording. A Plan mode shows the template and plan for review before the build. A carousel is the social format: square or vertical cards exported as images for LinkedIn or Instagram. Gamma stops at slides, and the narrated-slides step that NotebookLM adds on top is the step our capability performs.

### What transfers to a local deterministic provider and what does not

| Mechanic in the surveyed tools | Transfer to a local deterministic provider |
|---|---|
| Narrated slides over source material | Transfers. Our statement, diagram, chart and quote beats are the same genre |
| Producer notes reviewed before render | Transfers. Our beat plan is the reviewable producer artifact |
| Steering prompts for audience and goal | Transfers as pack parameters on the beat script |
| Quiz evaluation of the finished video | Transfers as a model-graded check after render |
| Talking-head rendering | Does not transfer. The reference pipeline needs a 48 GB GPU for it |
| Cinematic generated visuals | Does not transfer. Cloud video models only, per the sibling doc |

## 2. The research-summary story arc

Evidence from the educators and platforms:

- **3Blue1Brown.** Grant Sanderson states his rules on the about page: concrete before abstract, open with the key exercise instead of the framework, never start with definitions because definitions are an ending point, be visual, and make every movement serve the same point the narration makes ([3blue1brown.com/about](https://www.3blue1brown.com/about/)).
- **Two Minute Papers.** The channel distills research papers into short visual explainers. Its tagline states the audience contract: research papers are for experts, Two Minute Papers are for everyone ([TU Wien talk page](https://www.cg.tuwien.ac.at/courses/konversatorium/Two-minute-papers)).
- **Veritasium.** The viral-video analysis of Derek Muller argues that the recommendation algorithm and the click-through rate decide who sees a video, so the clickable surface earns the audience before the content teaches it ([veritasium.com](https://www.veritasium.com/videos/2019/5/23/my-video-went-viral-heres-why)).
- **NotebookLM.** The Explainer format is a structured overview that connects the dots inside user sources, steered by a focus topic and an audience ([support.google.com](https://support.google.com/gemininotebook/answer/16454555)).

The beat-plan template below is our design conclusion, derived from the rules above. A slot count of one line each keeps every beat under about 25 words of narration at the fetched median pace of 216 words per minute for videos under one minute, which is about 7 seconds of audio per slot. That split is derived, not fetched.

| # | Beat | Narration job | Visual type |
|---|------|---------------|-------------|
| 0 | Title | Name the subject | title |
| 1 | Hook | State the result or the question in one line | statement or counter |
| 2 | Stakes | Say why a viewer should care | statement |
| 3 | Core idea | State the one idea everything rests on | diagram, built step by step |
| 4 | Method | Walk how it works | diagram |
| 5 | Evidence | Show the numbers | chart or counter |
| 6 | Demo | Show the moment it runs | image or kenburns |
| 7 | Limits | Name what the work does not claim | list |
| 8 | Takeaway | Leave one sentence the viewer keeps | statement |
| 9 | Loop or CTA | Ask the question the hook answers, or name the next step | quote or statement |

Rules for using the template, all our design conclusions:

- A short uses slots 1 to 9, skips the title because the first frame is the hook, and lands near 60 seconds. A desktop explainer expands slots 3 to 5 into several beats each and runs several minutes. A product video ends on an explicit call to action instead of the loop, the vendor pattern the sibling doc records.
- The hook never greets the viewer, the verdict frame or the result comes first, and every beat names its visual type from the pack vocabulary so the renderer never invents one.

## 3. Shorts formatting mechanics

These are the checkable rules for a vertical cut.

- [ ] **Canvas.** Vertical short-form video is 9:16 at 1080x1920, the frame RGBA calls the standard behind roughly 95 percent of mobile video consumption ([rgba.ai](https://rgba.ai/blog/social-media-safe-zones)). YouTube caps Shorts uploads at 1080p ([support.google.com Shorts](https://support.google.com/youtube/answer/10059070)).
- [ ] **Safe zones.** On 1080x1920, TikTok covers about 140 px at the top, 400 px at the bottom and 180 px on the right, and YouTube Shorts covers about 180 px at the top and 350 to 400 px at the bottom with the same right rail ([rgba.ai](https://rgba.ai/blog/social-media-safe-zones)). The universal rule from the same source: keep all critical content in a centered box of 900 by 1400 pixels, x 90 to 990 and y 260 to 1660.
- [ ] **Captions sit in the middle, not the bottom.** Bottom-anchored captions are the most common safe-zone error per RGBA. Burned-in captions survive every player and cannot be switched off, which is the intent for a short ([short.now captions](https://short.now/blog/tiktok-captions/)). The TikTok ad safe-zone template keeps the bottom 660 px and a 180 px right column clear ([short.now captions](https://short.now/blog/tiktok-captions/)).
- [ ] **The hook is the first frame.** If the first 2 seconds do not deliver value, the viewer swipes, and a retention curve that drops in the first 3 seconds never recovers ([prepublish.ai](https://prepublish.ai/guides/youtube-shorts-retention)). The YouTube upload flow runs a Get feedback analysis of hook and pacing, which makes the hook an official quality dimension ([support.google.com Shorts](https://support.google.com/youtube/answer/10059070)).
- [ ] **A beat every 2 to 3 seconds.** A beat is a cut, a text overlay, a zoom, a sound or a topic shift. Five seconds without one risks the swipe ([prepublish.ai](https://prepublish.ai/guides/youtube-shorts-retention)).
- [ ] **Duration norms.** Square or vertical videos up to 3 minutes, uploaded on or after 2024-10-15, count as Shorts ([support.google.com three-minute Shorts](https://support.google.com/youtube/answer/15424877)). TikTok allows 10 minutes recorded in-app and 60 minutes uploaded ([short.now length](https://short.now/blog/tiktok-video-length/)). In the Socialinsider analysis of 8,000,795 TikTok videos, 15 to 30 seconds won the engagement rate at 6.0 percent and 120 to 180 seconds won median views at 11,136 ([short.now length](https://short.now/blog/tiktok-video-length/)).
- [ ] **The ending feeds the loop.** A sign-off gives the viewer a reason to leave. An ending that raises the question the beginning answers pushes percentage viewed above 100 percent, because replays count as watch time ([prepublish.ai](https://prepublish.ai/guides/youtube-shorts-retention)).
- [ ] **Word budget.** The Prepublish corpus puts the median narration pace of videos under one minute at 216 words per minute, so a 30-second short carries about 108 words ([prepublish.ai](https://prepublish.ai/guides/youtube-shorts-retention)). Treat it as one corpus figure, not a platform rule.

## 4. Multi-format strategies

The platforms export one story in 16:9, 9:16 and 1:1 from one script, as the sibling doc records. One level deeper:

- **Design once against the smallest common safe area.** RGBA states that one 1080x1920 video built inside the universal box reads correctly on TikTok, Reels and Shorts without three separate edits ([rgba.ai](https://rgba.ai/blog/social-media-safe-zones)).
- **Reframing is a crop with a subject anchor.** The clipping workflow describes reframing a 16:9 source as cropping a 9:16 window that follows the speaker, because an uncropped 16:9 frame plays as a thin strip in a vertical feed ([short.now length](https://short.now/blog/tiktok-video-length/)).
- **What stays fixed across framings:** the narration timeline, the beat order, the caption text and the word timings. **What re-lays out:** text scale, caption position, diagram size and the safe margins.

The per-framing re-layout rules below are our design conclusion. No fetched source states them as rules. They follow from the safe-zone numbers and caption rules of section 3, and the pack tests them.

- Scale body text and captions up by about half again in the vertical framing, because the phone screen is smaller.
- Place captions in the vertical middle third, above the bottom UI band.
- Re-wrap diagrams to a narrower column, and split one wide diagram into stacked steps when it does not fit.
- Keep every critical element inside the safe box of each framing. Scaled to our 720x1280 vertical canvas, the universal box is about 600 by 933 pixels with about 173 px clear at the top and bottom and 120 px on the right, derived from the RGBA numbers by a factor of two thirds. For our 1280x720 landscape master, keep captions and critical text inside a center band with at least 80 px clear above the bottom edge. The landscape margin is our design conclusion, not a fetched number.

## 5. Mapping to our provider

The video pack renders landscape 1280x720, vertical 720x1280 and square 1080x1080, with kokoro narration and burned captions. The model proposes and deterministic code decides. The production recipe for the arxiv-paper example starts with intake: the user asks a research question, with an optional paper URL or PDF.

1. **Research digest.** The model reads the sources and writes a digest: the claim, the evidence, the limits, each item with its source link. A check rejects any claim without a source.
2. **Arc.** The model maps the digest onto the beat plan of section 2 and names a visual type per beat from the pack vocabulary.
3. **Beat script.** One line per beat. The model proposes the words. Code checks the word budget against the target duration before any render.
4. **Landscape master.** kokoro synthesizes each line and returns per-word timestamps, as the sibling doc records. Code measures the audio, sets every duration from it, wraps and burns captions, renders the motion, and assembles 1280x720 with a ducked music bed.
5. **Vertical and square cuts.** Same narration and timing. Code re-lays out to 720x1280 with the margins of section 4, and to 1080x1080 for product surfaces, and re-renders only the layout layer.
6. **Revise loop.** The transcript is the edit surface. An edited line re-synthesizes and re-times only its own beat, the way the platform tools re-cut from the transcript. The NotebookLM producer-notes step becomes our review gate: the user reads the beat plan before the first render.

Out of scope for now: talking-head rendering, which needs a 48 GB GPU in the reference pipeline, and cloud video models, which the sibling doc rules out on this box.

## Sources fetched

- https://blog.google/innovation-and-ai/models-and-research/google-labs/notebooklm-video-overviews-studio-upgrades/
- https://support.google.com/gemininotebook/answer/16454555
- https://api.github.com/search/repositories?q=paper2video&sort=stars
- https://raw.githubusercontent.com/showlab/Paper2Video/main/README.md
- https://help.gamma.app/en/articles/7838093-how-do-i-create-a-new-presentation-document-or-webpage-in-gamma
- https://www.3blue1brown.com/about/
- https://www.cg.tuwien.ac.at/courses/konversatorium/Two-minute-papers
- https://www.veritasium.com/videos/2019/5/23/my-video-went-viral-heres-why
- https://support.google.com/youtube/answer/10059070
- https://support.google.com/youtube/answer/15424877
- https://prepublish.ai/guides/youtube-shorts-retention
- https://rgba.ai/blog/social-media-safe-zones
- https://short.now/blog/tiktok-captions/
- https://short.now/blog/tiktok-video-length/

Not obtained: `https://github.com/zhai-lab/paper2video` returns 404. The GitHub search API shows `showlab/Paper2Video` as the current home of the name. `https://gamma.app` returns 403 to fetching, so the Gamma help center article carries its facts. `https://www.twominutepapers.com/` failed with a transport error, `https://en.wikipedia.org/wiki/Two_Minute_Papers` returned 429 twice, and `https://youtube.fandom.com/wiki/Two_Minute_Papers` returned 403, so the TU Wien talk page carries the channel facts. `https://www.kapwing.com/resources/tiktok-safe-zones/` returns 404, and the RGBA article cites Kapwing while carrying the numbers itself. `https://support.tiktok.com/guide/video-specs` returned an empty JavaScript shell, so the TikTok length limits come from short.now, which quotes the TikTok Help Center camera-tools page. The Cinematic announcement post was found in search results but not fetched, so its model names appear nowhere in this document.
