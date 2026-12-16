# Instagram Reels project

Start with the [project handoff](HANDOFF.md) for the current pipeline and local checks. Use the [project roadmap](doc/ROADMAP.md) to track work.

- Use the original step numbers for the 10-step content roadmap.
- Use phase numbers for the six repository maintenance phases. Work on one phase at a time in the order the user requests.

1. Read the roadmap’s progress tracker and next checkpoint before starting a task. Check the current files and test results against the tracker.
2. After completing a roadmap task or maintenance phase, update the corresponding tracker with the date, what changed, what passed, and what remains unverified. Preserve the original plan and starting statuses.
3. Distinguish local checks from GitHub-hosted runs and live Instagram results. Mark work complete only when the evidence supports it.

## Project layout

- [The publishing workflow](.github/workflows/generate-video.yml) runs [reelbuilder.py](reelbuilder.py) and [reel_report.py](reel_report.py). The [V2 animation code](v2_moves/) supports story planning and rendering.
- [The compatibility workflow](.github/workflows/check-v2.yml) contains checks that run without rendering or publishing.
- Keep older workflows in [doc/reference](doc/reference/). Two legacy tests still import the archived asset workflow. Keep the Instagram and Drive setup helpers at the project root.

## Working constraints

- Keep additional spending at ₹0 and daily operation independent of the user’s laptop.
- Preserve the deterministic story fallback. Generate demos only when explicitly requested.
- Follow the user’s approval rules for changes, dependencies, credentials and publishing. Only run Git commands when explicitly requested. Never push.
