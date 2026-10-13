#!/usr/bin/env python3
"""Convert the playground CSV into the Excel workbook that a-small-fire reads.

This script requires ``openpyxl`` and is normally executed *inside* the
``python:3.11`` container started by ``run_asf.sh`` (a-small-fire already depends
on openpyxl). It simply copies every CSV cell into a single worksheet, so the
workbook and the CSV carry identical data.
"""
import argparse
import csv
from pathlib import Path

from openpyxl import Workbook


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", required=True, help="Input CSV")
    parser.add_argument("--xlsx", required=True, help="Output .xlsx")
    parser.add_argument("--separator", default=";")
    args = parser.parse_args()

    with open(args.csv, newline="", encoding="utf-8") as handle:
        rows = list(csv.reader(handle, delimiter=args.separator))

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Data"
    for row in rows:
        sheet.append(row)

    Path(args.xlsx).parent.mkdir(parents=True, exist_ok=True)
    workbook.save(args.xlsx)
    print(f"Wrote {len(rows) - 1} data rows to {args.xlsx}")


if __name__ == "__main__":
    main()
