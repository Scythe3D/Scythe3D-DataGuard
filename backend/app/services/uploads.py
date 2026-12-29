import tempfile
from pathlib import Path

from fastapi import UploadFile

from app.services.errors import EmptyUploadError, UploadTooLargeError

_CHUNK_SIZE = 1024 * 1024


async def save_upload(file: UploadFile, directory: Path, max_bytes: int) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename or "upload").suffix.lower()
    temp_file = tempfile.NamedTemporaryFile(delete=False, dir=directory, suffix=suffix)
    temp_path = Path(temp_file.name)
    size = 0

    try:
        with temp_file:
            while chunk := await file.read(_CHUNK_SIZE):
                size += len(chunk)
                if size > max_bytes:
                    raise UploadTooLargeError(
                        f"File exceeds the maximum upload size of {max_bytes:,} bytes."
                    )
                temp_file.write(chunk)
        if size == 0:
            raise EmptyUploadError("The uploaded file is empty.")
        return temp_path
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
