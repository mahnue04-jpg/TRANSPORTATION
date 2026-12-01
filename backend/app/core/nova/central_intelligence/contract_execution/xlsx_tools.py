"""Editable spreadsheet helpers for inventories, budgets, and forecasts."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Sequence

from openpyxl import Workbook
from openpyxl.styles import Font


def write_workbook(
    path: Path,
    *,
    sheets: dict[str, dict[str, Any]],
    disclaimer: str,
) -> Path:
    """sheets: name -> {headers: [...], rows: [[...]], notes: [...]}"""
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    # remove default sheet after first real sheet is created
    default = wb.active
    first = True
    for name, payload in sheets.items():
        ws = default if first else wb.create_sheet(title=name[:31])
        if first:
            ws.title = name[:31]
            first = False
        ws["A1"] = disclaimer
        ws["A1"].font = Font(italic=True, size=9)
        headers: Sequence[str] = payload.get("headers") or []
        rows: Iterable[Sequence[Any]] = payload.get("rows") or []
        start = 3
        for col, header in enumerate(headers, start=1):
            cell = ws.cell(row=start, column=col, value=header)
            cell.font = Font(bold=True)
        for r_idx, row in enumerate(rows, start=start + 1):
            for c_idx, value in enumerate(row, start=1):
                ws.cell(row=r_idx, column=c_idx, value=value)
        notes = payload.get("notes") or []
        note_row = start + 2 + len(list(payload.get("rows") or []))
        for offset, note in enumerate(notes):
            ws.cell(row=note_row + offset, column=1, value=note)
    if first:
        default["A1"] = disclaimer
    wb.save(path)
    return path
