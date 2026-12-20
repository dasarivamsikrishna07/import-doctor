"""Generate files designed to break the importer, not to exercise it.

The odd characters and over-long literals below are the fixtures themselves -- smart quotes,
mojibake and a formula-injection payload have to appear verbatim to be worth generating.
"""

# ruff: noqa: RUF001, E501

from __future__ import annotations

import struct
import sys
import zipfile
from pathlib import Path

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)


def w(name: str, data: bytes) -> None:
    (OUT / name).write_bytes(data)
    print(f"  {name:34} {len(data):>10,} bytes")


# --- structural degenerates -------------------------------------------------------------
w("empty.csv", b"")
w("only_newlines.csv", b"\n\n\n\n")
w("headers_only.csv", b"id,name,email\n")
w("one_column.csv", b"id\n1\n2\n3\n")
w("no_header_just_data.csv", b"1,Ada,a@b.com\n2,Grace,g@h.com\n")

# Duplicate + blank header names.
w("duplicate_headers.csv", b"id,name,name,email,email\n1,Ada,Lovelace,a@b.com,alt@b.com\n")
w("blank_headers.csv", b"id,,name,,\n1,x,Ada,y,z\n")
w("whitespace_headers.csv", b"  id  ,  name  ,\temail\t\n1,Ada,a@b.com\n")

# Ragged rows: too few and too many fields.
w("ragged_rows.csv", b"id,name,email\n1,Ada\n2,Grace,g@h.com,EXTRA,MORE\n3,Alan,a@t.com\n")

# Delimiter confusion: header uses comma, body uses semicolon.
w("mixed_delimiters.csv", b"id,name,email\n1;Ada;a@b.com\n2;Grace;g@h.com\n")
w("tabs_in_csv.csv", b"id\tname\temail\n1\tAda\ta@b.com\n")

# Quoting hell: unbalanced quotes, embedded newlines and delimiters.
w("unbalanced_quotes.csv", b'id,name\n1,"Ada Lovelace\n2,Grace\n')
w("embedded_newlines.csv", b'id,note\n1,"line one\nline two"\n2,"has, comma"\n')
w("escaped_quotes.csv", b'id,quote\n1,"she said ""hello"""\n')

# --- encodings --------------------------------------------------------------------------
w("utf8_bom.csv", b"\xef\xbb\xbfid,name\n1,Ada\n")
w("utf16le.csv", "id,name\n1,Ada\n2,Grace\n".encode("utf-16-le"))
w("utf16_bom.csv", "id,name\n1,Ada\n2,Grace\n".encode("utf-16"))
w("latin1.csv", "id,name\n1,Renée\n2,Müller\n3,Ångström\n".encode("latin-1"))
w("cp1252_smart_quotes.csv", "id,note\n1,“smart quotes”\n2,it’s\n".encode("cp1252"))
w("mojibake.csv", "id,name\n1,RenÃ©e\n2,MÃ¼ller\n".encode())
w("null_bytes.csv", b"id,name\n1,Ada\x00Lovelace\n")

# --- content attacks --------------------------------------------------------------------
w(
    "formula_injection.csv",
    b"id,payload\n1,=cmd|' /C calc'!A0\n2,+1 (555) 123-4567\n3,-150.00\n4,@SUM(A1:A9)\n5,\ttabbed\n",
)
w("huge_cell.csv", b"id,blob\n1," + b"x" * 2_000_000 + b"\n")
w(
    "many_columns.csv",
    (
        ",".join(f"c{i}" for i in range(2000)) + "\n" + ",".join("v" for _ in range(2000)) + "\n"
    ).encode(),
)
w("very_long_header.csv", ("a" * 100_000 + ",b\n1,2\n").encode())

# --- wrong format, right extension ------------------------------------------------------
w("actually_binary.csv", struct.pack("<1000I", *range(1000)))
w("actually_html.csv", b"<!doctype html><html><body><h1>Not a CSV</h1></body></html>\n")
w("pdf_masquerading.csv", b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<< /Type /Catalog >>\n")

# A corrupt xlsx: valid zip, no workbook inside.
buf = OUT / "corrupt.xlsx"
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("nothing/useful.txt", "this is not a workbook")
print(f"  {'corrupt.xlsx':34} {buf.stat().st_size:>10,} bytes")

# Not even a zip.
w("truncated.xlsx", b"PK\x03\x04 truncated garbage that stops abruptly")

# Malformed JSON / XML.
w("broken.json", b'[{"id": 1, "name": "Ada"}, {"id": 2, ')
w("not_array.json", b'{"id": 1, "name": "Ada"}')
w("broken.xml", b"<rows><row><id>1</id><name>Ada</name></row><row><id>2</id>")
w("empty_root.xml", b"<rows></rows>")

print(f"\n{len(list(OUT.iterdir()))} files in {OUT}")
