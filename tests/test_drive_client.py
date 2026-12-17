from unittest.mock import Mock, call

import pytest

import drive_client
import reelbuilder as rb


@pytest.fixture
def drive_service(monkeypatch):
    service = Mock()
    factory = Mock(return_value=service)
    monkeypatch.setattr(rb, "_drive_service", factory)
    return service, factory


@pytest.fixture
def media_upload(monkeypatch):
    upload = Mock()
    monkeypatch.setattr(drive_client, "MediaFileUpload", upload)
    return upload


def test_upload_sets_reel_state_after_sharing_the_file(drive_service, media_upload):
    service, factory = drive_service
    service.files.return_value.create.return_value.execute.return_value = {"id": "test-file"}
    state = {"output_video": "output/reel.mp4", "song_mood": "party"}

    result = rb.upload_to_drive(state)

    factory.assert_called_once_with()
    media_upload.assert_called_once_with("output/reel.mp4", mimetype="video/mp4", resumable=True)
    assert service.mock_calls == [
        call.files(),
        call.files().create(
            body={"name": "reel.mp4"}, media_body=media_upload.return_value, fields="id,name"
        ),
        call.files().create().execute(),
        call.permissions(),
        call.permissions().create(fileId="test-file", body={"type": "anyone", "role": "reader"}),
        call.permissions().create().execute(),
    ]
    assert result == {
        "output_video": "output/reel.mp4",
        "song_mood": "party",
        "drive_file_id": "test-file",
        "video_public_url": "https://drive.usercontent.google.com/download?id=test-file&export=download&confirm=t",
    }
    assert state == {"output_video": "output/reel.mp4", "song_mood": "party"}


def test_upload_without_file_id_stops_before_sharing(drive_service, media_upload):
    service, _ = drive_service
    service.files.return_value.create.return_value.execute.return_value = {}

    with pytest.raises(RuntimeError, match="Google Drive did not return a file ID"):
        rb.upload_to_drive({"output_video": "reel.mp4"})

    service.permissions.assert_not_called()


def test_upload_error_stops_before_sharing(drive_service, media_upload):
    service, _ = drive_service
    error = OSError("upload failed")
    service.files.return_value.create.return_value.execute.side_effect = error

    with pytest.raises(OSError) as raised:
        rb.upload_to_drive({"output_video": "reel.mp4"})

    assert raised.value is error
    service.permissions.assert_not_called()


def test_sharing_error_stops_upload_step(drive_service, media_upload):
    service, _ = drive_service
    service.files.return_value.create.return_value.execute.return_value = {"id": "test-file"}
    error = OSError("sharing failed")
    service.permissions.return_value.create.return_value.execute.side_effect = error

    with pytest.raises(OSError) as raised:
        rb.upload_to_drive({"output_video": "reel.mp4"})

    assert raised.value is error


def test_cleanup_without_file_id_skips_drive(drive_service):
    _, factory = drive_service
    state = {"output_video": "reel.mp4"}

    assert rb.cleanup_drive(state) is state
    factory.assert_not_called()


def test_cleanup_deletes_the_uploaded_file(drive_service):
    service, factory = drive_service
    state = {"drive_file_id": "test-file"}

    assert rb.cleanup_drive(state) is state
    factory.assert_called_once_with()
    assert service.mock_calls == [
        call.files(),
        call.files().delete(fileId="test-file"),
        call.files().delete().execute(),
    ]


def test_cleanup_failure_warns_without_stopping_the_run(drive_service, capsys):
    service, _ = drive_service
    service.files.return_value.delete.return_value.execute.side_effect = OSError("delete failed")
    state = {"drive_file_id": "test-file"}

    assert rb.cleanup_drive(state) is state
    assert "[WARNING] Could not delete Drive file test-file: delete failed" in capsys.readouterr().out


def test_sharing_error_deletes_the_unshared_file(drive_service, media_upload):
    service, _ = drive_service
    service.files.return_value.create.return_value.execute.return_value = {"id": "test-file"}
    error = OSError("sharing failed")
    service.permissions.return_value.create.return_value.execute.side_effect = error

    with pytest.raises(OSError) as raised:
        rb.upload_to_drive({"output_video": "reel.mp4"})

    assert raised.value is error
    service.files.return_value.delete.assert_called_once_with(fileId="test-file")


def test_sharing_error_keeps_original_error_when_delete_also_fails(drive_service, media_upload):
    service, _ = drive_service
    service.files.return_value.create.return_value.execute.return_value = {"id": "test-file"}
    error = OSError("sharing failed")
    service.permissions.return_value.create.return_value.execute.side_effect = error
    service.files.return_value.delete.return_value.execute.side_effect = OSError("delete failed")

    with pytest.raises(OSError) as raised:
        rb.upload_to_drive({"output_video": "reel.mp4"})

    assert raised.value is error


def test_failed_run_after_upload_still_deletes_the_drive_file(drive_service, media_upload, monkeypatch):
    service, _ = drive_service
    service.files.return_value.create.return_value.execute.return_value = {"id": "test-file"}
    error = RuntimeError("Instagram container failed")

    class FailingGraph:
        def invoke(self, state):
            rb.upload_to_drive({"output_video": "reel.mp4"})
            raise error

    monkeypatch.setattr(rb, "validate_environment", lambda: None)
    monkeypatch.setattr(rb, "REEL_RENDERER", "v2")
    monkeypatch.setattr(rb, "build_graph", FailingGraph)

    with pytest.raises(RuntimeError) as raised:
        rb.main()

    assert raised.value is error
    service.files.return_value.delete.assert_called_once_with(fileId="test-file")
    assert rb._pending_drive_file_id is None


def test_successful_cleanup_is_not_repeated_after_the_run(drive_service, media_upload, monkeypatch):
    service, _ = drive_service
    service.files.return_value.create.return_value.execute.return_value = {"id": "test-file"}

    class PublishingGraph:
        def invoke(self, state):
            uploaded = rb.upload_to_drive({"output_video": "reel.mp4"})
            return rb.cleanup_drive(uploaded)

    monkeypatch.setattr(rb, "validate_environment", lambda: None)
    monkeypatch.setattr(rb, "REEL_RENDERER", "v2")
    monkeypatch.setattr(rb, "build_graph", PublishingGraph)

    rb.main()

    service.files.return_value.delete.assert_called_once_with(fileId="test-file")
