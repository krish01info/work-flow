# Instagram Reels project handoff

Updated on 16 December 2026. Start with the [roadmap](doc/ROADMAP.md) for content progress and the next hosted checks.

## Publishing and analytics

- The [publishing workflow](.github/workflows/generate-video.yml) is scheduled once daily at 13:17 UTC (18:47 IST). Its manual trigger supports automatic song selection or manual selection with an Instagram audio ID. Both modes can publish.
- [Reel Builder](reelbuilder.py) checks older reels for insights, selects or resolves a song, prepares the video and caption, and uploads the video to Drive. It creates and publishes the Instagram container, attempts the first comment, cleans up Drive, and records the reel. The workflow persists [music and reel history](assets/music_history.json).
- [Reel Report](reel_report.py) reports 24-hour and 72-hour results separately. Confirm watch-time availability and collect comparable readings from new reels before evaluating performance.

## Video renderers

- GitHub Actions defaults to V2. For both music routes, [Reel Builder](reelbuilder.py) requests 8–15 whole seconds based on catalog length and the configured cap. [The V2 worker](v2_moves/production.py) keeps the eight-second dialogue timeline, adds animated reactions for any remaining time, and checks both streams, dimensions, frame count and duration. Standalone planning defaults to eight seconds.
- Instagram attaches the song to a silent video. The [Audio API](https://developers.facebook.com/docs/instagram-platform/content-publishing/audio-api/) documents track ID and volume controls. The pipeline has no verified song start offset or chorus timing. Check published playback before judging sync.
- [OpenRouter story writing](v2_moves/ai_stories.py) is optional during rendering. The [local story catalog](v2_moves/stories.py) supplies the deterministic fallback. Compatibility checks use offline planning and mocked OpenRouter responses.
- The workflow also supports the stock-clip renderer with `REEL_RENDERER=clips`. The [clip manifest](assets/clips/clips.json) defines the mood, framing, timing, and audio boost for each clip.

## Local development checks

Use the Python interpreter from your project environment. The examples assume it is active in PowerShell. Install the tools if they are missing. They are separate from the [publishing dependencies](requirements.txt).

```powershell
python -m pip install ruff pytest 'Pillow>=11.3,<14'
python check_project.py lint
python check_project.py test
python check_project.py check
```

The [command runner](check_project.py) uses the active interpreter and runs tests with UTF-8 and dotenv loading disabled. `lint` runs Ruff with the Python 3.11 target. `test` runs the active pytest suite. `check` runs both, then checks FFmpeg's `libx264` and `aac` encoders, font loading, and the offline V2 scripts. It needs FFmpeg on PATH. The active suite exercises both music routes without rendering or publishing. The existing [GitHub compatibility workflow](.github/workflows/check-v2.yml) is manually triggered.

Use `python check_project.py test-legacy` to run the two test files that import the [archived asset workflow](doc/reference/asset_video_workflow.py). They require the [legacy dependencies](requirements-workflow.txt). Two music-license tests currently fail because an unverified source raises `ValueError` where the tests expect the workflow to drop the rejected track.

## AI-assisted development and review

Use the implementation prompt to scope and verify a change. For an independent review, use the review prompt in a fresh chat. After you push, you can run the [manual GitHub compatibility check](.github/workflows/check-v2.yml) for hosted verification.

### Implementation prompt

```text
Task: [describe the change and the expected result]

Read AGENTS.md and doc/ROADMAP.md. Verify the current project state and
propose the smallest change that meets the request. Wait for my approval
before editing.

After approval, implement the change and run python check_project.py check.
Report what changed, what passed or failed, and what remains unverified.
Update the roadmap when the task completes a roadmap item.
Follow the repository rules for Git, credentials, and publishing.
```

### Review prompt

```text
Review this change against the goal below. Keep the review read-only.
Goal: [describe the intended behavior]
Changes to review: [paste the diff or list the changed files]

Read AGENTS.md and doc/ROADMAP.md. Look for regressions, missing edge cases,
and gaps in test coverage. Report concrete findings first, with file and
line references and an explanation of what could break. If you find no
issues, say so and identify anything you could not verify. Keep local
test results separate from GitHub-hosted and live publishing results.
```

## Verification still due

- **Step 7 remains open.** On the next published V2 Reel, compare the saved `video_duration_s` with playback. The history field `duration_s` is the full catalog track length. Record when the main musical phrase starts, whether it finishes before replay, and whether the picture or audio jumps at the loop. Use the [roadmap checklist](doc/ROADMAP.md#next-checkpoint).
- Run the compatibility workflow on GitHub after the changes reach the repository. Confirm that unattended hosting fits the ₹0 budget.
- Verify live OpenRouter responses, Instagram playback, and watch-time collection. Review the expanded V2 animation library when a demo is requested.
- See the [implementation guide](IMPLEMENTATION.md) and [tech stack guide](TECHSTACK.md) for historical background on the earlier stock-clip pipeline.
