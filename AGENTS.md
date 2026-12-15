# Instagram Reels project

Use [the 10-step roadmap](doc/ROADMAP.md) to plan and track project work.

1. Read the roadmap’s progress tracker and next checkpoint before starting a task. Check the current files and test results against the tracker.
2. Use the original step numbers when discussing progress. Follow the user’s current request if it changes the order of work.
3. After completing a roadmap task, update the tracker with the date, what changed, what passed, and what remains unverified. Preserve the original plan and starting statuses.
4. Distinguish local checks from GitHub-hosted runs and live Instagram results. Mark a step complete only when the evidence supports it.

## Project layout

- [The publishing workflow](.github/workflows/generate-video.yml) runs [reelbuilder.py](reelbuilder.py) and [reel_report.py](reel_report.py). The [V2 animation code](v2_moves/) supports story planning and rendering.
- [The compatibility workflow](.github/workflows/check-v2.yml) contains checks that run without rendering or publishing.
- Keep older workflows in [doc/reference](doc/reference/). Two legacy tests still import the archived asset workflow. Keep the Instagram and Drive setup helpers at the project root.

## Working constraints

- Keep additional spending at ₹0 and daily operation independent of the user’s laptop.
- Preserve the deterministic story fallback. Generate demos only when explicitly requested.
- Follow the user’s approval rules for changes, dependencies, credentials and publishing. Only run Git commands when explicitly requested. Never push.
