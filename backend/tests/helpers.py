from io import BytesIO
from pathlib import Path

from openpyxl import Workbook


def csv_content(rows: list[list[object]]) -> bytes:
    return "\n".join(",".join("" if value is None else str(value) for value in row) for row in rows).encode("utf-8") + b"\n"


def xlsx_content(sheets: dict[str, list[list[object]]]) -> bytes:
    workbook = Workbook()
    first = True
    for sheet_name, rows in sheets.items():
        worksheet = workbook.active if first else workbook.create_sheet()
        worksheet.title = sheet_name
        for row in rows:
            worksheet.append(row)
        first = False
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def write_temp_file(directory: Path, filename: str, content: bytes) -> Path:
    path = directory / filename
    path.write_bytes(content)
    return path


def post_upload(client, content: bytes, filename: str = "data.csv", sheet_name: str | None = None):
    data = {"sheet_name": sheet_name} if sheet_name is not None else None
    return client.post(
        "/api/datasets",
        files={"file": (filename, content, "application/octet-stream")},
        data=data,
    )
