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

**Last reviewed on 16 December 2026.** The statuses reflect the local project. GitHub-hosted execution, live OpenRouter responses and Instagram playback remain unverified.

| Step | Current status | Evidence and remaining work |
| ---: | --- | --- |
| 1 | Built locally | [Mood and clip selection](../reelbuilder.py) rotates visuals for unknown moods. Consecutive repeats fell from 10 to 2 in a replay of 19 posts. |
| 2 | Built locally | [Analytics](../reel_report.py) separates 24-hour and 72-hour readings. Verify watch time and collect comparable samples from new posts. |
| 3 | Design chosen | Keep the approved V2 cartoon characters recognizable through Dad’s hat and glasses and the son’s orange headphones and teal hoodie. |
| 4 | Approach adapted | [V2](../v2_moves/) uses reusable movements and eight environments. Prompts guide story writing. Python draws the animation. The expanded library still needs visual review. |
| 5 | Built locally | [Story selection](../v2_moves/stories.py) supports 72 scripted combinations and checks past openings. [Optional AI writing](../v2_moves/ai_stories.py) falls back to the local catalog. |
| 6 | In progress | Timed dialogue and camera moves exist. Check subtitle readability on a phone and compare opening hooks. |
| 7 | Pending | Check whether the Instagram song lands on the visual reveal and whether the last frame flows into the first. |
| 8 | In progress | [Output checks](../v2_moves/production.py) cover streams, dimensions, frame count and duration. Add checks for unintended black or frozen frames. |
| 9 | In progress | Song ranking considers prior engagement. Use comparable results to evaluate story, hook and movement choices once enough data exists. |
| 10 | Pending | Record a baseline, run the experiment for 30 days and document which changes to keep. |

## Next checkpoint

- [ ] Run the [GitHub compatibility checks](../.github/workflows/check-v2.yml) after the changes reach GitHub. This workflow runs without rendering or publishing.
- [ ] Confirm that the planned daily use fits the hosting terms and ₹0 budget before relying on unattended runs.
- [ ] Record what passed, what failed and the verification date in this tracker. Generate a demo only when requested.

## 30-day experiment

Keep the posting schedule stable and change one creative element at a time. Compare median views, reach, average watch time as a percentage of video length, and shares per account reached. Report the number of Reels in each group. Compare 24-hour results separately from 72-hour results and exclude late readings.

## Repository maintenance phases

| Phase | Task | Starting status | Current status |
| ---: | --- | --- | --- |
| 1 | Documentation and AGENTS.md cleanup | Partial | Complete locally |
| 2 | Ruff, testing configuration and command runner | Pending | Complete locally |
| 3 | Automatic GitHub Actions CI | Partial | Deferred |
| 4 | Legacy test separation and regression testing | Partial | Active tests complete locally. Legacy work deferred. |
| 5 | Modularize `reelbuilder.py` | Pending | Complete locally |
| 6 | AI-assisted development and review workflows | Pending | Complete locally |

**Phase 1, 16 December 2026.** Updated the [handoff](../HANDOFF.md) and [repository instructions](../AGENTS.md) and labeled the earlier implementation and tech stack guides as historical. Local verification covered documentation links, FFmpeg encoders, font loading, and 37 compatibility tests, including checks across all 72 offline story plans. GitHub-hosted checks, live OpenRouter responses, and Instagram playback remain unverified.

**Phase 2, 16 December 2026.** Configured [Ruff and pytest](../pyproject.toml), added the [local command runner](../check_project.py), and documented tool installation in the handoff. Ruff, 31 active tests, 32 standalone V2 checks, FFmpeg encoder checks, and font loading passed on local Windows with Python 3.13. The separate legacy run passed 3 tests and exposed 2 existing music-license failures. Legacy test separation and regression work remain in Phase 4. GitHub-hosted execution remains unverified.

**Phase 3, 16 December 2026.** Deferred automatic CI by decision. The [manual GitHub compatibility check](../.github/workflows/check-v2.yml) remains available for hosted verification. No workflow changes were made. The hosted run remains pending. Phase 4 is next.

**Phase 4, 16 December 2026.** Expanded the [active V2 pipeline regression tests](../tests/test_v2_pipeline.py) to exercise the publishing sequence with simulated Instagram responses. Covered successful publishing and history recording for both music routes, failed or expired containers, a missing published media ID, and dry-run behavior. The local runner passed Ruff, 34 active tests, 32 standalone V2 checks, FFmpeg encoder checks, and font loading. No active checks failed. The legacy suite was skipped and archived files were left unchanged. GitHub-hosted execution and live Instagram behavior remain unverified.

**Phase 5, 16 December 2026.** Extracted mood classification, artist metadata, track identity, library-track detection, and chart matching into [song_metadata.py](../song_metadata.py). The entry point, scoring weights, stored song-key formats, and published pipeline calls are unchanged. Added four [metadata regression tests](../tests/test_song_metadata.py). The local runner passed Ruff, 38 active tests, 32 standalone V2 checks, FFmpeg encoder checks, and font loading. The legacy suite was skipped. GitHub-hosted execution and live Instagram behavior remain unverified. Further modularization is pending.

**Phase 5 continued, 16 December 2026.** Extracted shared Instagram GET and POST handling into [instagram_graph.py](../instagram_graph.py). Retained the existing wrappers, query and form encoding, 60-second timeout, response parsing, and exception behavior. Request fields are copied before attaching the token. Ruff and all 48 active tests passed locally, including 10 [HTTP regression cases](../tests/test_instagram_graph.py), with live HTTP blocked during the test run. The legacy suite was skipped. GitHub-hosted execution and live Instagram behavior remain unverified.

**Phase 5 continued, 16 December 2026.** Extracted the publisher's JSON storage and first-run migration into [reel_history.py](../reel_history.py). The publisher retains its existing wrappers, file paths, JSON format, song-key migration, and temporary-file replacement. The report and V2 worker keep their own read behavior. Ruff and all 53 active tests passed locally, including five [history regression cases](../tests/test_reel_history.py), with live HTTP blocked during the test run. The legacy suite was skipped. GitHub-hosted execution remains unverified.

**Phase 5 continued, 16 December 2026.** Extracted Drive service setup, resumable MP4 upload, link-reader sharing, download URL construction, and file deletion into [drive_client.py](../drive_client.py). The pipeline retains the same upload and cleanup steps, public URL fallback, and error handling. Ruff and all 60 active tests passed locally, including seven [Drive regression tests](../tests/test_drive_client.py), with live HTTP blocked during the test run. The legacy suite was skipped. Live Drive behavior and GitHub-hosted execution remain unverified.

**Phase 5 continued, 16 December 2026.** Extracted Reel metric fetching, response parsing, and snapshot collection into [reel_insights.py](../reel_insights.py). The pipeline still loads and saves history through the existing wrappers. The 24-hour and 72-hour windows, retry limits, late flags, reporting, and song-ranking behavior are unchanged. Two [boundary tests](../tests/test_reel_insights.py) passed before and after the extraction. Ruff and all 62 active tests passed locally with live HTTP blocked. The legacy suite was skipped. Live insights and GitHub-hosted execution remain unverified.

**Phase 5 completed locally, 16 December 2026.** Extracted shared catalog pagination, duration parsing, and used-song checks into [song_selection.py](../song_selection.py). Automatic ranking, manual matching, candidate-history write order, and each path's ID precedence are unchanged. [Reel Builder](../reelbuilder.py) remains the pipeline entry point. Six new selection cases passed against the original code, and all nine [selection regression tests](../tests/test_song_selection.py) passed after extraction. The final local checks passed Ruff, 71 active tests with live HTTP blocked, 32 standalone V2 checks, FFmpeg encoder checks, and font loading. The legacy suite was skipped. GitHub-hosted and live publishing verification remain pending.

**Phase 6, 16 December 2026.** Added an implementation prompt and a read-only review prompt to the [handoff](../HANDOFF.md#ai-assisted-development-and-review). The manual GitHub workflow file is unchanged. Both prompts and the handoff links were verified. The local command runner passed Ruff, 71 active tests, 32 standalone V2 checks, FFmpeg encoder checks, and font loading. The hosted compatibility run remains pending.
