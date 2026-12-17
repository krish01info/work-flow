import pytest

import reelbuilder as rb


@pytest.fixture(autouse=True)
def _catalog_music_by_default(monkeypatch):
    """Tests written for catalog music don't reach Apple or Meta for clips.
    Tests of the international clip route switch it back on themselves."""
    monkeypatch.setattr(rb, "INTL_CLIPS_ENABLED", False)
