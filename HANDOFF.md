# Instagram Reels project handoff

Updated on 17 December 2026. Start with the [roadmap](doc/ROADMAP.md) for content progress and the next hosted checks.

## Publishing and analytics

- The [publishing workflow](.github/workflows/generate-video.yml) is scheduled once daily at 13:17 UTC (18:47 IST). A manual run (**Actions → Run workflow**) shows one optional **song** box. Enter an Instagram audio ID or a song title to use that song. Leave it empty to pick a song automatically, as on scheduled runs. Manual runs publish right away. A title must match closely, and a song that was already published is refused. An audio ID is the most reliable choice.
- [Reel Builder](reelbuilder.py) checks older reels for insights, selects or resolves a song, prepares the video and caption, and uploads the video to Drive. It creates and publishes the Instagram container, attempts the first comment, cleans up Drive, and records the reel. The workflow persists [music and reel history](assets/music_history.json).
- [Reel Report](reel_report.py) reports 24-hour and 72-hour results separately. Confirm watch-time availability and collect comparable readings from new reels before evaluating performance.

## Video renderers

- GitHub Actions defaults to V2. For both music routes, [Reel Builder](reelbuilder.py) requests 8–15 whole seconds based on catalog length and the configured cap. [The V2 worker](v2_moves/production.py) keeps the eight-second dialogue timeline, adds animated reactions for any remaining time, and checks both streams, dimensions, frame count and duration. Standalone planning defaults to eight seconds.
- Instagram attaches the song to a silent video. The [Audio API](https://developers.facebook.com/docs/instagram-platform/content-publishing/audio-api/) documents track ID and volume controls. The pipeline has no verified song start offset or chorus timing. Check published playback before judging sync.
- Third-party schedulers report that API-attached music plays from the start of the track, so short Reels miss the main part of long songs. Short original-sound clips of international chart hits start at the catchy part (checked by ear on 17 December). Run `python audio_catalog_probe.py --international` locally, or the manual [audio check](.github/workflows/check-trending-audio.yml), to see which clip each chart hit would use. Daily selection now tries these clips first and falls back to catalog music; clip Reels match the clip length (8–30 s). Set the repository variable `INTL_CLIPS` to `false` to turn clips off. The song box also accepts a clip's audio ID. See Step 7 in the [roadmap](doc/ROADMAP.md).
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

## Reliability fixes, 17 December 2026

A read-only audit by Codex and Claude led to these local changes. Ruff, 148 tests (1 warning), FFmpeg encoder checks, font loading and the offline V2 scripts passed locally. No GitHub-hosted run, render or live publish was performed.

- **Publishing:** a failed run now deletes its shared Drive video, including when sharing fails. A status check that hits a brief network error is retried; three failures in a row stop the run. Each check is limited to the time left in the 15-minute wait. A ready video that is reported just after the limit is still published.
- **History:** the push step rebases and retries three times. If it still fails, the job fails and saves `assets/music_history.json` as a `music-history-<run id>` artifact. Commit that file before the next run. Only this step receives the write token.
- **Song selection:** tracks without a usable duration are dropped before ranking. Later catalog pages that fail no longer stop automatic selection. Manual title search ranks closer titles first, ignores untitled entries, and refuses a partial match when part of the catalog was not read. Last.fm lookups share a 180-second budget, and malformed Last.fm or watch-time replies no longer stop the run.
- **Duplicates:** text keys now include the catalog's `display_artist`. Older keys saved with a blank artist no longer block same-titled songs by named artists. Repeated songs are acceptable.
- **Setup and dependencies:** [the Instagram helper](get_instagram_id.py) uses `META_ACCESS_TOKEN` and `INSTAGRAM_USER_ID`. [The Drive helper](refresh_drive_token.py) explains its separate `google-auth-oauthlib` install. [Publishing dependencies](requirements.txt) now have tested version ranges. Errors no longer include request URLs that carry credentials. The legacy tests and `test-legacy` command were removed.
- **Left unchanged:** the Reel is still recorded after the first comment and Drive cleanup. Queued runs can start from older history. Drive links and Meta error bodies still appear in logs. Catalog titles are printed without sanitizing. The roadmap's V2 check count (42 now) and [the privacy policy](PRIVACY.md) are not updated.
- **Check on GitHub:** the history push with its new authentication, a clean install with the version ranges, and the compatibility workflow.

## Verification still due

- **Step 7 remains open.** On the next published V2 Reel, compare the saved `video_duration_s` with playback. The history field `duration_s` is the full catalog track length. Record when the main musical phrase starts, whether it finishes before replay, and whether the picture or audio jumps at the loop. Use the [roadmap checklist](doc/ROADMAP.md#next-checkpoint).
- Run the compatibility workflow on GitHub after the changes reach the repository. Confirm that unattended hosting fits the ₹0 budget.
- Verify live OpenRouter responses, Instagram playback, and watch-time collection. Review the expanded V2 animation library when a demo is requested.
- See the [implementation guide](IMPLEMENTATION.md) and [tech stack guide](TECHSTACK.md) for historical background on the earlier stock-clip pipeline.
