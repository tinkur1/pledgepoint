"""CSV exports that are safe to open in Excel or Google Sheets.

A cell starting with = + - @ (or a tab/carriage return) can be run as a formula by spreadsheet apps.
Names and titles typed by users are prefixed with an apostrophe so they show as plain text.
Plain numbers such as -12.50 are left alone."""
import csv
import re

_NUMBER = re.compile(r"^-?\d+(\.\d+)?$")


def cell(value):
    if isinstance(value, str) and value and value[0] in "=+-@\t\r" and not _NUMBER.match(value):
        return "'" + value
    return value


class _SafeWriter:
    def __init__(self, f):
        self._w = csv.writer(f)

    def writerow(self, row):
        return self._w.writerow([cell(v) for v in row])

    def writerows(self, rows):
        for r in rows:
            self.writerow(r)


def writer(f):
    return _SafeWriter(f)
