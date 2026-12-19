# Platform research: how AI text-to-video platforms build videos

This document is the repository copy of the platform research of the video capability v2. The harness research lane wrote it on 2026-12-19. The owner rejected the first demo as static text cards fading in and out, and asked how the platforms that ship AI videos actually make them. The lane surveyed seven platforms and recorded the pipeline anatomy they share, the quality bar they enforce, the narration-first timing rule, and the reach of local generative models. Every load-bearing claim carries the URL it was fetched from. One number in the quality bar is derived, not fetched, and it is labeled as derived where it appears.

## 1. Pipeline anatomy: the ordered stages every script-to-video platform shares

The seven platforms surveyed (Pictory, InVideo AI, Synthesia, HeyGen, Fliki, Lumen5, and the open-source HyperFrames engine of HeyGen) all converge on the same ordered pipeline. Stages 3 and 4 are the load-bearing reordering versus a Manim-first flow: narration is synthesized before any visual timing exists.

| # | Stage | Inputs | Outputs |
|---|-------|--------|---------|
| 1 | Brief and source intake | Script, one-line idea, URL, blog post, PDF, PowerPoint, audio file, screen recording | Normalized source text |
| 2 | Script generation and scene plan | Source text, audience, length, tone | A written script plus a shot or scene plan |
| 3 | Script segmentation | The script | An ordered list of short scene lines, one visual idea each |
| 4 | Narration synthesis (TTS) | Each scene line, chosen voice | Per-scene audio files with per-word timestamps |
| 5 | Scene timing | The measured narration audio | Cut points and durations derived from the audio |
| 6 | Visual selection or generation per scene | Scene line, media library, image or video models | A visual asset per scene |
| 7 | Caption generation | The per-word timestamps | Burned-in, brand-styled captions |
| 8 | Motion pass | Scenes, visuals, captions | Ken Burns pans and zooms, slide-ins, animated text |
| 9 | Music bed | Music library | Ducked background music under the voice |
| 10 | Assembly and export | All tracks | MP4 in 16:9, 9:16 and 1:1 |

Evidence per stage:

1. **Intake.** Pictory accepts text, scripts, URLs, PowerPoint decks, images, audio and screen recordings ([pictory.ai](https://pictory.ai/)). Lumen5 starts from blogs, PDFs and bullet points ([lumen5.com](https://lumen5.com/)). Synthesia turns docs, PowerPoints or links into a draft ([synthesia.io](https://www.synthesia.io/)). HeyGen takes a single prompt and returns a finished video ([heygen.com](https://www.heygen.com/)).
2. **Script and plan.** InVideo storyboards any script or idea into a shot-by-shot plan before generating ([invideo.io](https://invideo.io/)). The Pictory agent "plans the script and scenes, and you review and refine" ([pictory.ai](https://pictory.ai/)). Lumen5 ships AI script writing ([lumen5.com](https://lumen5.com/)).
3. **Segmentation.** Pictory: "Paste a script and Pictory gives every line a scene, a visual, a voice and captions" ([pictory.ai](https://pictory.ai/)). Fliki: "I just upload my script, and it automatically breaks it into smaller segments for me" ([fliki.ai](https://fliki.ai/)). The PowerPoint flow of Fliki turns every slide into a narrated scene ([fliki.ai](https://fliki.ai/)).
4. **Narration synthesis.** Voice selection happens in setup, before the preview is built. The second step of Pictory asks for the voiceover, visual sources, aspect ratio and brand kit before script and scene review ([pictory.ai](https://pictory.ai/)). Fliki generates the AI voiceover and then picks visuals ([fliki.ai](https://fliki.ai/)).
5. **Scene timing.** Scenes inherit their duration from the voice line they carry. Captions are "timed to every spoken word" in Fliki ([fliki.ai](https://fliki.ai/)) and "accurate, synced captions" in Pictory ([pictory.ai](https://pictory.ai/)).
6. **Visuals.** Pictory blends stock selection with its AI Studio for generated images and clips ([pictory.ai](https://pictory.ai/)). InVideo has a dedicated b-roll generator and transition builder ([invideo.io](https://invideo.io/)). HeyGen composes three visual layers: AI presenter footage as A-roll, B-roll footage, and "visual overlays, explanatory animations" ([heygen.com](https://www.heygen.com/)). Lumen5 matches media from a media library onto scenes ([lumen5.com](https://lumen5.com/)).
7. **Captions.** Burned-in and brand-styled on every platform: Pictory brand-style captions ([pictory.ai](https://pictory.ai/)), Fliki animated word-by-word captions ([fliki.ai](https://fliki.ai/)), HeyGen auto captions in the Brand Kit flow ([heygen.com](https://www.heygen.com/)).
8. **Motion.** Lumen5 and Fliki apply template motion to every scene. The motion graphics of Fliki build "a motion design launch film with kinetic visuals" in 19 motion styles ([fliki.ai](https://fliki.ai/)). HyperFrames ships 208 premade effects and an animation catalog of blocks, transitions and components ([hyperframes.studio](https://hyperframes.studio/), [hyperframes.heygen.com/catalog](https://hyperframes.heygen.com/catalog)).
9. **Music.** Fliki adds AI voiceover, music and subtitles in one pass ([fliki.ai](https://fliki.ai/)). InVideo runs a music-designer agent and ducks "music under VO" ([invideo.io](https://invideo.io/)). The music-video flow of Fliki cuts to the beat ([fliki.ai](https://fliki.ai/)).
10. **Export.** Pictory exports MP4 in 16:9, 9:16 and 1:1 with platform presets ([pictory.ai](https://pictory.ai/)). Fliki publishes to TikTok, Reels and Shorts ([fliki.ai](https://fliki.ai/)).

A production detail that recurs: editing the transcript edits the video. Pictory removes filler words from the transcript and the video follows ([pictory.ai](https://pictory.ai/)). Fliki auto-trims silences, removes filler words and syncs b-roll from raw footage ([fliki.ai](https://fliki.ai/)). HyperFrames cuts pauses and filler words by editing the transcript ([hyperframes.studio](https://hyperframes.studio/)). The transcript, not a timeline, is the source of truth.

## 2. The quality bar: concrete, implementable mechanics

The first demo failed because it had no cuts, no motion and no reading surface. These are the mechanics the platforms use instead, each stated as a checkable rule.

- [ ] **One scene per script line or clause.** The segmentation unit is one spoken line carrying one visual idea. Every script line gets its own scene, visual, voice and captions in Pictory ([pictory.ai](https://pictory.ai/)). Fliki segments automatically ([fliki.ai](https://fliki.ai/)).
- [ ] **Scene length = narration length.** A scene exists exactly as long as the voice line it carries. There is no scene duration decided before the audio exists. This alone produces a natural cut cadence: at default narration pacing a sentence runs a few seconds, so cuts land in the 3 to 8 second band. This band is derived from the caption arithmetic below, not fetched from a source.
- [ ] **Captions are the primary reading surface.** They are burned in, styled to the brand, and word-synced. Rules from the W3C Web Accessibility Initiative: captions are one or two lines, kept under 32 characters per line, a new sentence starts on a new line, and a sentence broken across captions breaks at a logical phrase ([W3C WAI transcribing guide](https://www.w3.org/WAI/media/av/transcribing/)). Captions must be synchronized with the audio ([W3C WAI captions guide](https://www.w3.org/WAI/media/av/captions/)). WebVTT is the common web caption format ([W3C WAI captions guide](https://www.w3.org/WAI/media/av/captions/)).
- [ ] **Motion on every element.** A static frame is a defect. Stills get the Ken Burns treatment: slow zooming and panning with fading transitions, which "gives the feeling of motion, and keeps the viewer visually engaged" ([Wikipedia, Ken Burns effect](https://en.wikipedia.org/wiki/Ken_Burns_effect)). Text gets kinetic typography: motion mixed with text to convey the idea, historically produced by animating individual letters or words on separate layers ([Wikipedia, kinetic typography](https://en.wikipedia.org/wiki/Kinetic_typography)). Vendors operationalize this as template motion: the 19 motion styles of Fliki ([fliki.ai](https://fliki.ai/)), the 208 effects and catalog components of HyperFrames ([hyperframes.studio](https://hyperframes.studio/)), and the keyframe animation and transitions of InVideo ([invideo.io](https://invideo.io/)).
- [ ] **Motion follows the narration.** The canonical Ken Burns example pans a group photo and comes to rest on the player the narrator is discussing ([Wikipedia, Ken Burns effect](https://en.wikipedia.org/wiki/Ken_Burns_effect)). Visual emphasis lands where the voice is, not where the layout happens to be.
- [ ] **Visual variety rotation.** HeyGen alternates A-roll presenter footage, B-roll, and motion-graphic overlays in one narrative ([heygen.com](https://www.heygen.com/)). Screen-recording scenes auto-zoom on every click, with b-roll swapped in over the voice ([fliki.ai](https://fliki.ai/)). The rotation matters because each scene type has a different visual texture.
- [ ] **Multiple framings of the same subject.** HeyGen generates wide shots, medium frames and close-ups from one source so the same presenter or subject changes framing across scenes ([heygen.com](https://www.heygen.com/)). For stills, the Ken Burns crop achieves the same effect: crop to a detail, then pan ([Wikipedia, Ken Burns effect](https://en.wikipedia.org/wiki/Ken_Burns_effect)).
- [ ] **Music bed under the voice, ducked.** Background music always sits under narration with volume ducked while the voice speaks ([invideo.io](https://invideo.io/), [fliki.ai](https://fliki.ai/)).
- [ ] **Transcript is the edit surface.** Filler-word removal, silence trimming and re-timing all operate on the transcript ([pictory.ai](https://pictory.ai/), [hyperframes.studio](https://hyperframes.studio/)).
- [ ] **Aspect presets per destination.** Export in 16:9, 9:16 and 1:1 with per-platform presets ([pictory.ai](https://pictory.ai/)).
- [ ] **Hook and payoff structure at the extremes.** Every vendor demo clip runs 25 to 105 seconds, opens with a title card stating the subject, and ends on a call to action ([pictory.ai](https://pictory.ai/)).

## 3. The narration-first timing rule, stated precisely

**Who waits for whom: the visuals wait for the audio. The audio never waits for the visuals.**

Precisely:

1. The script is segmented into scene lines before any media exists.
2. TTS synthesizes each scene line and returns the audio plus per-word timestamps.
3. Scene durations, cut points and caption cues are computed from the measured audio. Nothing about timing is decided from text length estimates when measured audio exists.
4. Visuals are then selected, generated or trimmed to fill exactly those durations, and the motion pass is scheduled inside them.
5. If the script changes, only the affected scenes re-synthesize and re-time. The video is a projection of the audio timeline.

This is the single biggest structural difference from a Manim-first flow. In the Manim flow, the animation decides its own duration and the voice is squeezed onto it afterward. On every surveyed platform the direction is the opposite: Pictory gives "every line a scene, a visual, a voice and captions" with synced captions ([pictory.ai](https://pictory.ai/)), the captions of Fliki are "timed to every spoken word" ([fliki.ai](https://fliki.ai/)), Synthesia renders a draft where scenes carry the script text to the avatar ([synthesia.io](https://www.synthesia.io/)), and the whole editing model of HyperFrames is transcript-driven: edit the words, the video re-cuts ([hyperframes.studio](https://hyperframes.studio/)). The Ken Burns pattern even ties camera motion to the narration subject, not just the narration length ([Wikipedia, Ken Burns effect](https://en.wikipedia.org/wiki/Ken_Burns_effect)).

## 4. Where generative video models fit, and why they are out of reach locally

**Fit.** Generative footage appears in exactly one pipeline slot: a per-scene B-roll slot. The platforms offer frontier video models (Seedance, Kling, Veo, Runway Gen, MiniMax, Pika-class) as hosted in-app models, not as local components. InVideo exposes Seedance 2.6, Kling 4.5, Veo 3.1 and Runway Gen 4.5 as cloud models behind its credit system ([invideo.io](https://invideo.io/)), Fliki lists Seedance 2.5, Gemini Omni Flash, Veo 3.1 and Kling 3 Pro as hosted models ([fliki.ai](https://fliki.ai/)), and HeyGen integrates Seedance and Veo alongside its own avatar models ([heygen.com](https://www.heygen.com/)). They are used to fill a few seconds of texture per scene, never to explain anything. Explanation stays with motion graphics, captions and narration.

**Out of reach locally.** The open-weight local models all require NVIDIA CUDA GPUs:

| Model | VRAM requirement | Source |
|-------|------------------|--------|
| CogVideoX-2B | 5 GB minimum with diffusers BF16, 4.4 GB with INT8. Runs on a GTX 1080TI | [github.com/zai-org/CogVideo](https://github.com/zai-org/CogVideo) |
| CogVideoX-5B | 10 GB minimum with diffusers BF16, 7 GB with INT8. Runs on an RTX 3060 | [github.com/zai-org/CogVideo](https://github.com/zai-org/CogVideo) |
| CogVideoX1.5-5B | 10 GB BF16, 7 GB INT8. About 1000 seconds on one A100 for a 5-second video | [github.com/zai-org/CogVideo](https://github.com/zai-org/CogVideo) |
| LTX-Video (13B) | "Requires more VRAM". Real-time generation is on an H100 | [github.com/Lightricks/LTX-Video](https://github.com/Lightricks/LTX-Video) |
| LTX-Video Q8 (community) | 720x480x121 frames in under a minute on an RTX 4060 with 8 GB VRAM | [github.com/Lightricks/LTX-Video](https://github.com/Lightricks/LTX-Video) |
| AnimateDiff (SDXL beta) | About 13 GB VRAM for inference. The main branch is a Stable Diffusion 1.5 add-on | [github.com/guoyww/AnimateDiff](https://github.com/guoyww/AnimateDiff) |

This box is CPU-only. It has no CUDA GPU at all, so every row of that table is unreachable, and the closed frontier models (Sora, Runway, Kling, Veo, Pika) ship as cloud APIs only, with no local weights. **Conclusion: generated footage is out of scope for the local provider.** The implementable category is everything in section 2 that does not need a diffusion model: narration-first timing, caption generation, Ken Burns motion, kinetic typography, animated diagrams, counters, progress bars, icon animation, gradient backgrounds and device mockups rendered by code.

## 5. Explainer patterns that need no generated footage, and the engines that render them

The motion-graphics explainer is a solved, code-renderable genre. The platforms themselves render this way: Synthesia ships an "AI Motion Graphics" tool for on-brand motion and visuals ([synthesia.io](https://www.synthesia.io/)), Fliki builds motion design films with kinetic visuals ([fliki.ai](https://fliki.ai/)), and the Video Agent of HeyGen composes "visual overlays, explanatory animations, and B-roll" ([heygen.com](https://www.heygen.com/)).

Scene vocabulary that carries an explainer with zero generated footage: kinetic typography captions and title cards ([Wikipedia, Ken Burns effect](https://en.wikipedia.org/wiki/Ken_Burns_effect) for the motion category, [kinetic typography](https://en.wikipedia.org/wiki/Kinetic_typography) for the definition), animated diagrams and flowcharts, counters and progress bars, icon slide-ins, gradient or mesh backgrounds, and device mockups for UI walkthroughs.

Open-source engines used for this genre:

- **Remotion.** Create videos and motion graphics with React. Frame-accurate rendering, captions, transitions, effects and color correction as code. Free for individuals and companies of up to three people. Ships agent skills for AI-driven video creation ([remotion.dev](https://www.remotion.dev/)).
- **Motion Canvas.** A TypeScript library for animated videos on the Canvas API. Generator functions describe animation step by step, and a web editor syncs the animation with audio ([motion-canvas.github.io](https://motion-canvas.github.io/)).
- **HyperFrames (HeyGen, open source).** The Apache-2.0 engine behind the editor of HeyGen: every video is HTML, rendered from HTML, CSS and GSAP to MP4 locally with Node.js 22.19 or newer, free with no watermark on your own computer. Over 110,000 GitHub stars, an animation catalog of blocks and transitions, animated captions, and agent skills for coding agents ([hyperframes.studio](https://hyperframes.studio/), [github.com/heygen-com/hyperframes](https://github.com/heygen-com/hyperframes)).
- **Manim.** The engine this project already wraps. It stays useful for math and diagram scenes, but it must stop owning the timeline.

The common property of all four: the video is code, so rendering is deterministic, frame-accurate and reproducible. That is exactly the property a local provider needs, and it is why the genre transfers to a CPU box: HTML or Canvas rendering burns CPU cycles, not VRAM.

## 6. Recommended pipeline for a deterministic local provider

Build a narration-first, transcript-timed motion-graphics pipeline with a code-based renderer. Segment the approved script into one-scene-per-line scene lines. Synthesize narration per line with per-word timestamps. Derive every scene duration, cut point and caption cue from the measured audio, so the audio is the clock and visuals wait for it. Select or build each scene visual from a local asset library of icons, images, diagrams, device mockups and screen captures, choosing scene types that rotate texture: title card, diagram build, icon slide-in, chart counter, Ken Burns still, screen recording. Render each scene as an HTML/CSS/JS composition with motion on every element. Burn the captions in, styled with one or two lines of under 32 characters, broken at phrase boundaries. Give the Ken Burns pans a rest point on the subject the narration names. Assemble with a deterministic frame-accurate renderer in the Remotion, Motion Canvas or HyperFrames family. All three run on CPU, and HyperFrames is Apache-2.0 and renders HTML to MP4 locally under Node. Mux the narration with a ducked music bed via FFmpeg, and export MP4 in 16:9, 9:16 and 1:1. Keep Manim only as an optional scene type for math content, cut to the same measured audio timeline. Keep the model in the proposal role: it drafts script, scene briefs and visual plans, while deterministic code decides timing, captions, motion and assembly.

## Sources fetched

- https://pictory.ai/
- https://invideo.io/
- https://www.synthesia.io/
- https://www.heygen.com/
- https://fliki.ai/
- https://lumen5.com/
- https://hyperframes.studio/
- https://github.com/heygen-com/hyperframes (linked from hyperframes.studio)
- https://www.remotion.dev/
- https://motion-canvas.github.io/
- https://en.wikipedia.org/wiki/Ken_Burns_effect
- https://en.wikipedia.org/wiki/Kinetic_typography
- https://www.w3.org/WAI/media/av/captions/
- https://www.w3.org/WAI/media/av/transcribing/
- https://github.com/zai-org/CogVideo
- https://github.com/Lightricks/LTX-Video
- https://github.com/guoyww/AnimateDiff

Not obtained: a directly citable seconds-per-cut statistic. The Wikipedia average-shot-length page and the Ofcom subtitle reading-speed PDF were rate-limited or refused during the research session. The cadence rule in section 2 is therefore derived from the caption and narration-length arithmetic, and it is labeled as derived there. Retrying those two URLs is cheap if a hard citation for cut cadence becomes load-bearing for a gate.
