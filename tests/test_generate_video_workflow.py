from pathlib import Path


WORKFLOW = Path(".github/workflows/generate-video.yml").read_text(encoding="utf-8")


def test_used_song_tracker_push_is_not_silenced():
    assert "git push ||" not in WORKFLOW


def test_history_rebase_failure_is_not_silenced():
    assert "--autostash origin \"${GITHUB_REF_NAME}\" || true" not in WORKFLOW
    assert "Music history was not pushed" in WORKFLOW


def test_unpushed_history_is_kept_as_an_artifact():
    step = WORKFLOW.split("Keep a copy of music history if it was not pushed", 1)[1]
    assert "if: always() && steps.history.outcome == 'failure'" in step
    assert "path: assets/music_history.json" in step


def test_write_token_is_not_saved_in_git_config():
    assert "persist-credentials: false" in WORKFLOW
    assert "git remote set-url" not in WORKFLOW
    assert "extraheader" in WORKFLOW.split("id: history", 1)[1]
