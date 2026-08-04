"""Format parser adapters (one per format family)."""

from __future__ import annotations

from importdoctor.infrastructure.parsers.csv_parser import CsvParser
from importdoctor.infrastructure.parsers.json_parser import JsonParser
from importdoctor.infrastructure.parsers.xls_parser import XlsParser
from importdoctor.infrastructure.parsers.xlsx_parser import XlsxParser
from importdoctor.infrastructure.parsers.xml_parser import XmlParser

__all__ = ["CsvParser", "JsonParser", "XlsParser", "XlsxParser", "XmlParser"]
