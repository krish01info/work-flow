# Instagram Reels roadmap

Our goal is to make each father-and-son Reel feel like a new episode and measure whether more people watch, finish, and share it. Keep the additional budget at ₹0 and daily runs independent of a personal laptop.

## Original 10-step plan

These are the starting statuses. Use the step numbers below when planning work and update the [progress tracker](#progress-tracker) as we go.

| Step | Task | Starting status |
| ---: | --- | --- |
| 1 | Fix mood detection and clip selection | 🟡 Next |
| 2 | Improve Instagram analytics and performance tracking | ⏳ Pending |
| 3 | Design a consistent visual style and characters | ⏳ Pending |
| 4 | Generate new animations using detailed prompts | ⏳ Pending |
| 5 | Add story-based video selection | ⏳ Pending |
| 6 | Improve hooks, subtitles and transitions | ⏳ Pending |
| 7 | Improve music synchronization and looping | ⏳ Pending |
| 8 | Add automated video quality checks | ⏳ Pending |
| 9 | Implement performance-based content selection | ⏳ Pending |
| 10 | Run a 30-day growth experiment | ⏳ Pending |

## Progress tracker

**Last reviewed on 17 December 2026.** The statuses reflect the local project. GitHub-hosted execution, live OpenRouter responses and Instagram playback remain unverified.

| Step | Current status | Evidence and remaining work |
| ---: | --- | --- |
| 1 | Built locally | [Mood and clip selection](../reelbuilder.py) rotates visuals for unknown moods. Consecutive repeats fell from 10 to 2 in a replay of 19 posts. |
| 2 | Built locally | [Analytics](../reel_report.py) separates 24-hour and 72-hour readings. Verify watch time and collect comparable samples from new posts. |
| 3 | Design chosen | Keep the approved V2 cartoon characters recognizable through Dad’s hat and glasses and the son’s orange headphones and teal hoodie. |
| 4 | Approach adapted | [V2](../v2_moves/) uses reusable movements and eight environments. Prompts guide story writing. Python draws the animation. The expanded library still needs visual review. |
| 5 | Built locally | [Story selection](../v2_moves/stories.py) supports 72 scripted combinations and checks past openings. [Optional AI writing](../v2_moves/ai_stories.py) falls back to the local catalog. |
| 6 | In progress | Steps 6.1–6.3 implemented and checked locally. Verify hook framing, subtitle readability on a phone and camera transitions in playback. |
| 7 | In progress | Daily selection now tries a short original-sound clip of an international chart hit first and falls back to catalog music. Clip Reels run 8–30 seconds to match the clip. Check the first clip Reel on Instagram: excerpt, reveal timing, loop and song credit. |
| 8 | Built locally | [Output checks](../v2_moves/production.py) cover streams, dimensions, frame count, duration, black frames and whole-frame freezes. Verify on a hosted V2 render. |
| 9 | In progress | Steps 9.1–9.4 built locally. [Readiness report](../reel_report.py) shows zero comparable V2 results at both ages. Step 9.5 remains pending. |
| 10 | Pending | Record a baseline, run the experiment for 30 days and document which changes to keep. |

### Step 6 local checks, 16 December 2026

- **6.1 Opening hooks.** Updated 27 of 36 scripted openings and revised the optional AI writing prompt. All 36 setups have distinct opening lines across 72 story combinations. Live AI output and audience response remain unverified.
- **6.2 Subtitles.** Enlarged speaker labels and added wrapping for wide lines. All 144 scripted lines fit one row in local font measurements. Check placement against the Instagram interface on a phone.
- **6.3 Transitions.** Smoothed the camera movement between freeze and tap poses. In the freeze-dance example, the largest vertical crop change during the transition fell from about 67 to 20 pixels at 1080×1920. Check playback and whether phone close-ups obscure Dad’s opening reactions.
- Ruff, 73 active tests (9 warnings), 36 offline V2 checks, FFmpeg encoder checks and font loading passed locally. No demo, hosted run or live publishing test was performed.

### Step 7 local checks, 16 December 2026

- Automatic and manual V2 selection use the shorter of the catalog duration and configured cap, rounded down to whole seconds and bounded to 8–15 seconds. Tracks under eight seconds keep the full story with a warning. Longer videos continue with mood-specific reactions after the original four lines.
- Gesture changes now center on the scripted cues. The camera, poses and lighting ease toward the opening in the last half-second. These timings follow the animation clock. Instagram attaches the music, and the API provides no documented way to select a chorus timestamp.
- Ruff, 76 active tests (9 warnings), 42 offline V2 checks, FFmpeg encoder checks and font loading passed. Loop controls covered 72 scripts at eight durations. Stream and frame-count validation used simulated probe results. No demo, hosted run or live publishing test was performed.
- Verify that the published excerpt reaches the main musical phrase before the Reel ends. Compare its timing with the three-second reveal and later reactions, and inspect the replay transition. Track-specific beat matching and audience impact remain unverified.

### Step 7 song-excerpt research, 17 December 2026

- **Finding.** API-attached music plays from the start of the track, according to Later, Sprout Social and Kontentino. Meta documents no start offset. Catalog songs are 2–5 minutes long, so 8–15 second Reels mostly play intros.
- **Original sounds.** `GET /ig_audio` also accepts `audio_type=original_sound`. Licensed international hits are not in the `music` catalog, but searching original sounds by song and artist returns short clips of them. In a live read-only run, 17 of 30 US, UK, Canadian and Australian chart hits had an 8–30 second clip with a clean "song – artist" title. The user listened to several picked clips and confirmed that each was the song and started at its catchy part.
- **Built.** Shared clip-matching rules in [song selection](../song_selection.py): chart order across countries, holiday and repeat filtering, version-label rejection, and separate song and artist credits. The [audio check](../audio_catalog_probe.py) has an `--international` mode, and its [manual workflow](../.github/workflows/check-trending-audio.yml) is read-only. The publishing pipeline does not use these rules yet.
- Ruff and 204 active tests passed locally. The live run made read-only Apple and Meta requests only. Daily selection, clip-length Reels, attribution on Instagram and audience impact remain unverified.

### Step 7 daily clip selection, 17 December 2026

- **Selection.** [The pipeline](../reelbuilder.py) walks the US, UK, Canadian and Australian Apple charts in rank order and searches original sounds for each unposted, non-holiday hit. It uses the first clip that passes the matching rules, pacing searches two seconds apart within 30 searches and three minutes. A failed search skips that song. A rate limit, any other failure or no usable clip falls back to catalog music. Clips need the V2 renderer; the stock renderer keeps catalog music. The repository variable `INTL_CLIPS=false` switches clips off.
- **Length.** Clip Reels last the clip's whole seconds, 8–30. Music Reels keep the 8–15 second cap. The V2 story supports up to 30 seconds.
- **Records and report.** Each Reel records its audio type, source, chart country and rank, and clip title. Posted clip IDs and chart songs are blocked from repeats. The [report](../reel_report.py) groups V2 results by audio source and by 8–15, 16–22 and 23–30 second lengths.
- **Manual song box.** Audio ID lookups now send the required `user_id`, which the earlier lookup omitted. An original-sound ID is used as a clip; clips under eight seconds are refused.
- After review fixes (MBID repeat check, normalized chart keys, uploader name removed from manual clips), Ruff, 241 tests (58 subtests) and the offline V2 checks passed locally, including a 30-second story frame check. No render, hosted run or live publish was performed. The live clip search, Instagram song credit on clip Reels, 30-second playback and audience impact remain unverified.

### Step 8 local checks, 17 December 2026

- FFmpeg scans the encoded V2 candidate before it replaces the previous file. Three consecutive frames with at least 99% near-black pixels block upload. Shorter runs produce timestamped warnings.
- Whole-frame stillness of at least 0.5 seconds blocks upload only when it spans a planned subtitle change, extended reaction change or return to a different opening pose. Ambiguous pauses warn and continue. A single frozen actor can escape detection if the picture keeps changing.
- Ruff, 82 active tests (9 warnings), 42 offline V2 checks, FFmpeg encoder checks and font loading passed locally. All nine temporary synthetic video cases behaved as expected. The existing 16-second V2 sample produced no warnings or failures. No new demo or production Reel was rendered.
- Hosted compatibility, scan runtime and false positives on newly rendered production stories remain unverified. The compatibility workflow exercises mocked scan results. Check the next scheduled V2 render separately.

### Step 9 local checks, 17 December 2026

- **9.1 Analytics reliability.** Reporting and historical song scoring share the 23–30h and 71–78h eligibility checks. Song scoring uses only comparable 24h results with positive reach and complete engagement counts. It stays neutral until at least five eligible Reels match the candidate's tags.
- **9.2 Readiness.** Of 83 saved Reels, 12 had comparable 24h readings and one had a comparable 72h reading. The only V2 Reel had neither. No 24h reading had complete engagement data for song scoring.
- **9.3 Creative reporting.** Each window shows V2 medians and usable counts for views, reach, watch percentage and shares per reach. Groups cover premise, opening line, movement pairs, location, shot, lighting and palette. Extended reactions are recorded separately on new longer stories. Repeated pairs count once per Reel within a group. Groups can overlap. AI dialogue hashes are excluded from premise comparisons.
- **9.4 Evidence thresholds.** Count Reels with at least one usable V2 metric separately in each window. Collect below 10, show preliminary observations at 10, compare at 20 with at least five usable readings per metric in each of two groups, and review evidence at 30. These are descriptive thresholds. No threshold activates creative ranking.
- **9.5 Pending.** Keep current V2 rotation and repetition safeguards. Review metric coverage, group overlap and meaningful differences before considering performance-based selection.
- Ruff, 94 active tests (9 warnings), 43 offline V2 checks, FFmpeg encoder checks and font loading passed locally. Changing analytics and adding extended reactions in memory left story choices unchanged across all six moods. GitHub-hosted execution, new Instagram readings and audience impact remain unverified.

## Next checkpoint

- [ ] Run the [GitHub compatibility checks](../.github/workflows/check-v2.yml) after the changes reach GitHub. This workflow runs without rendering or publishing.
- [ ] For Step 8, review the scheduled V2 worker logs for scan errors or warnings and compare flagged timestamps with the intended pauses when playback is available.
- [ ] For Step 9, check the first comparable V2 readings at 24h and 72h in the scheduled report. Confirm watch percentage uses the published video length and check shares and reach coverage. Keep Step 9.5 pending until the evidence supports it.
- [ ] For Step 7, review the next scheduled V2 Reel on Instagram. Record the Reel date, playback length, timing of the main musical phrase and whether the phrase was cut off or missing. Note which visual reaction coincided with it.
- [ ] Watch through replay and record any jump in the picture or interruption in the music separately. Keep Step 7 open if the main phrase is missing or the transition needs work.
- [ ] Confirm that the planned daily use fits the hosting terms and ₹0 budget before relying on unattended runs.
- [ ] Record what passed, what failed and the verification date in this tracker. Generate a demo only when requested.

## 30-day experiment

Keep the posting schedule stable and change one creative element at a time. Compare median views, reach, average watch time as a percentage of video length, and shares per account reached. Report the number of Reels in each group. Compare 24-hour results separately from 72-hour results and exclude late readings.
