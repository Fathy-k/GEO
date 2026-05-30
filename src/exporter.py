"""
Export harvested businesses to CSV and Excel (XLSX) using pandas.

The public output schema is fixed to exactly the columns the project requires:

    Business Name | Category | Phone Number | Address | Website Exists | Google Maps Link

``Website Exists`` is a derived "Yes"/"No" flag (the raw URL is intentionally
not exported, since the use case is "businesses without a website").
"""

from __future__ import annotations

import os
from typing import Iterable, List

import pandas as pd

from .parser import Business
from .utils import get_logger

log = get_logger()

# Canonical, ordered output columns.
COLUMNS: List[str] = [
    "Business Name",
    "Category",
    "Phone Number",
    "Address",
    "Website Exists",
    "Google Maps Link",
]


def to_dataframe(businesses: Iterable[Business]) -> pd.DataFrame:
    """Convert :class:`Business` records into the canonical output DataFrame."""
    rows = [
        {
            "Business Name": b.name or "",
            "Category": b.category or "",
            "Phone Number": b.phone or "",          # blank when phone missing
            "Address": b.address or "",
            "Website Exists": "Yes" if b.has_website else "No",
            "Google Maps Link": b.maps_link or "",
        }
        for b in businesses
    ]
    return pd.DataFrame(rows, columns=COLUMNS)


def export(
    businesses: Iterable[Business],
    output_dir: str = "output",
    basename: str = "leads",
    write_csv: bool = True,
    write_xlsx: bool = True,
) -> List[str]:
    """Write the records to disk in the requested formats.

    Returns the list of file paths that were created.
    """
    businesses = list(businesses)
    os.makedirs(output_dir, exist_ok=True)
    frame = to_dataframe(businesses)

    written: List[str] = []

    if write_csv:
        csv_path = os.path.join(output_dir, f"{basename}.csv")
        # utf-8-sig keeps accents/emoji readable when opened in Excel.
        frame.to_csv(csv_path, index=False, encoding="utf-8-sig")
        written.append(csv_path)
        log.info("Wrote CSV  -> %s (%d rows)", csv_path, len(frame))

    if write_xlsx:
        xlsx_path = os.path.join(output_dir, f"{basename}.xlsx")
        with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
            frame.to_excel(writer, index=False, sheet_name="Leads")
            _autosize_columns(writer, frame, "Leads")
        written.append(xlsx_path)
        log.info("Wrote XLSX -> %s (%d rows)", xlsx_path, len(frame))

    return written


def _autosize_columns(writer: "pd.ExcelWriter", frame: pd.DataFrame, sheet: str) -> None:
    """Best-effort: widen Excel columns to fit their content."""
    try:
        worksheet = writer.sheets[sheet]
        for idx, column in enumerate(frame.columns, start=1):
            longest = max(
                [len(str(column))] + [len(str(v)) for v in frame[column].tolist()] or [10]
            )
            # openpyxl uses 1-based column letters.
            worksheet.column_dimensions[chr(64 + idx)].width = min(longest + 2, 60)
    except Exception:  # noqa: BLE001 - cosmetic only
        pass
