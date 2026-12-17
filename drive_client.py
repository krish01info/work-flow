"""Google Drive storage for rendered Reel videos."""

import os
from pathlib import Path

from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build as gdrive_build
from googleapiclient.http import MediaFileUpload


def build_drive_service():
    """Build a Drive v3 service using the configured refresh token."""
    creds = Credentials(
        token=None,
        refresh_token=os.getenv("DRIVE_REFRESH_TOKEN"),
        client_id=os.getenv("GOOGLE_CLIENT_ID"),
        client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
        token_uri="https://oauth2.googleapis.com/token",
        scopes=["https://www.googleapis.com/auth/drive.file"],
    )
    creds.refresh(GoogleRequest())
    return gdrive_build(
        "drive",
        "v3",
        credentials=creds,
        cache_discovery=False,
    )


class DriveClient:
    def __init__(self, service):
        self._service = service

    def upload_video(self, output: str) -> tuple[str, str]:
        """Upload an MP4, grant link-reader access, and return its ID and URL."""
        file_metadata = {"name": Path(output).name}
        print(f"Uploading {output} to Google Drive...")
        media = MediaFileUpload(output, mimetype="video/mp4", resumable=True)
        uploaded = self._service.files().create(
            body=file_metadata,
            media_body=media,
            fields="id,name",
        ).execute()
        file_id = uploaded.get("id")
        if not file_id:
            raise RuntimeError("Google Drive did not return a file ID.")

        print(f"Drive file ID: {file_id}")
        try:
            self._service.permissions().create(
                fileId=file_id,
                body={"type": "anyone", "role": "reader"},
            ).execute()
        except Exception:
            # The caller never receives this ID, so remove the file here.
            try:
                self.delete_file(file_id)
            except Exception as cleanup_error:
                print(f"[WARNING] Could not delete Drive file {file_id}: {cleanup_error}")
            raise

        # Keep the direct download URL for Instagram's fetch, including confirm=t.
        public_url = (
            "https://drive.usercontent.google.com/download"
            f"?id={file_id}&export=download&confirm=t"
        )
        return file_id, public_url

    def delete_file(self, file_id: str) -> None:
        self._service.files().delete(fileId=file_id).execute()
