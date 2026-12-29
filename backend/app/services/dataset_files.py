import csv
import codecs
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from app.services.errors import DatasetRowLimitError, DatasetValidationError, WorksheetSelectionRequired


_SAMPLE_SIZE = 256 * 1024
_CSV_DELIMITERS = [",", ";", "\t", "|"]


@dataclass(frozen=True)
class TabularData:
    data: pd.DataFrame
    column_names: list[str]
    encoding: str | None = None
    delimiter: str | None = None
    worksheet_name: str | None = None
    sheet_names: list[str] | None = None


def get_xlsx_sheet_names(path: Path) -> list[str]:
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        return list(workbook.sheetnames)
    finally:
        workbook.close()


def read_tabular_data(
    path: Path,
    file_format: str,
    *,
    worksheet_name: str | None = None,
    encoding: str | None = None,
    delimiter: str | None = None,
    max_data_rows: int | None = None,
) -> TabularData:
    if file_format == "csv":
        return _read_csv(path, encoding=encoding, delimiter=delimiter, max_data_rows=max_data_rows)
    if file_format == "xlsx":
        return _read_xlsx(path, worksheet_name=worksheet_name, max_data_rows=max_data_rows)
    raise DatasetValidationError(f"Unsupported dataset format: {file_format}")


def _read_csv(path: Path, *, encoding: str | None, delimiter: str | None, max_data_rows: int | None) -> TabularData:
    detected_encoding = encoding or _detect_encoding(path)
    detected_delimiter = delimiter or _detect_delimiter(path, detected_encoding)
    nrows = max_data_rows + 2 if max_data_rows is not None else None

    try:
        raw = pd.read_csv(
            path,
            sep=detected_delimiter,
            encoding=detected_encoding,
            header=None,
            dtype=str,
            keep_default_na=False,
            skipinitialspace=False,
            on_bad_lines="error",
            nrows=nrows,
        )
    except pd.errors.EmptyDataError as exc:
        raise DatasetValidationError("The CSV file is empty or does not contain a header row.") from exc
    except Exception as exc:
        raise DatasetValidationError(f"Could not parse CSV file: {exc}") from exc

    return _tabular_from_raw(raw, detected_encoding, detected_delimiter, max_data_rows)


def _read_xlsx(path: Path, *, worksheet_name: str | None, max_data_rows: int | None) -> TabularData:
    try:
        sheet_names = get_xlsx_sheet_names(path)
    except Exception as exc:
        raise DatasetValidationError(f"Could not open XLSX workbook: {exc}") from exc

    if not sheet_names:
        raise DatasetValidationError("The XLSX workbook does not contain any worksheets.")

    selected_sheet = worksheet_name
    if selected_sheet is None:
        if len(sheet_names) == 1:
            selected_sheet = sheet_names[0]
        else:
            raise WorksheetSelectionRequired(sheet_names)
    elif selected_sheet not in sheet_names:
        raise DatasetValidationError(f"Worksheet '{selected_sheet}' was not found in the workbook.")

    nrows = max_data_rows + 2 if max_data_rows is not None else None
    try:
        raw = pd.read_excel(
            path,
            sheet_name=selected_sheet,
            header=None,
            dtype=str,
            keep_default_na=False,
            nrows=nrows,
            engine="openpyxl",
        )
    except Exception as exc:
        raise DatasetValidationError(f"Could not parse XLSX worksheet '{selected_sheet}': {exc}") from exc

    return _tabular_from_raw(raw, None, None, max_data_rows, worksheet_name=selected_sheet, sheet_names=sheet_names)


def _tabular_from_raw(
    raw: pd.DataFrame,
    encoding: str | None,
    delimiter: str | None,
    max_data_rows: int | None,
    *,
    worksheet_name: str | None = None,
    sheet_names: list[str] | None = None,
) -> TabularData:
    if raw.empty:
        raise DatasetValidationError("The file does not contain a header row.")

    header_values = raw.iloc[0].tolist()
    data = raw.iloc[1:].reset_index(drop=True)
    data.columns = pd.RangeIndex(len(header_values))
    column_names = [_clean_column_name(value, index) for index, value in enumerate(header_values)]

    if max_data_rows is not None and len(data) > max_data_rows:
        raise DatasetRowLimitError(f"Dataset exceeds the maximum of {max_data_rows:,} rows.")

    return TabularData(
        data=data,
        column_names=column_names,
        encoding=encoding,
        delimiter=delimiter,
        worksheet_name=worksheet_name,
        sheet_names=sheet_names,
    )


def _clean_column_name(value: object, index: int) -> str:
    if value is None or (not isinstance(value, (list, tuple, dict)) and pd.isna(value)):
        return f"Column {index + 1}"
    text = str(value)
    return text if text.strip() else f"Column {index + 1}"


def _detect_encoding(path: Path) -> str:
    sample = path.read_bytes()[:_SAMPLE_SIZE]
    if sample.startswith(codecs.BOM_UTF8):
        return "utf-8-sig"
    if sample.startswith(codecs.BOM_UTF16_LE):
        return "utf-16"
    if sample.startswith(codecs.BOM_UTF16_BE):
        return "utf-16"

    for encoding in ("utf-8", "cp1252", "latin-1"):
        try:
            sample.decode(encoding)
            return encoding
        except UnicodeDecodeError:
            continue
    return "latin-1"


def _detect_delimiter(path: Path, encoding: str) -> str:
    sample = path.read_bytes()[:_SAMPLE_SIZE]
    text = sample.decode(encoding, errors="replace")
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return ","

    try:
        dialect = csv.Sniffer().sniff("\n".join(lines[:20]), delimiters="".join(_CSV_DELIMITERS))
        if dialect.delimiter in _CSV_DELIMITERS:
            return dialect.delimiter
    except csv.Error:
        pass

    header = lines[0]
    return max(_CSV_DELIMITERS, key=lambda delimiter: header.count(delimiter))
