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
