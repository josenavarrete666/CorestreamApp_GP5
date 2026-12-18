"""Libro de Excel de la exportación de auditoría, generado sin dependencias externas."""

import io
import re
import zipfile
from xml.etree import ElementTree

from app import audit_csv, audit_xlsx
from tests.test_audit_csv import EVENT

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def sheet_rows(content: bytes) -> list[list[str]]:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        assert {"[Content_Types].xml", "xl/workbook.xml", "xl/styles.xml",
                "xl/worksheets/sheet1.xml"} <= set(archive.namelist())
        root = ElementTree.fromstring(archive.read("xl/worksheets/sheet1.xml"))
    return [["".join(cell.itertext()) for cell in row.findall("m:c", NS)]
            for row in root.find("m:sheetData", NS).findall("m:row", NS)]


def test_workbook_has_header_and_one_row_per_event():
    rows = sheet_rows(audit_xlsx.workbook([EVENT, EVENT]))
    assert rows[0] == [name for name, _ in audit_csv.COLUMNS]
    assert len(rows) == 3
    values = dict(zip(rows[0], rows[1], strict=True))
    assert values["accion"] == "http.login" and values["estado_http"] == "401"
    assert values["navegador"] == "Mozilla/5.0; Edge" and values["rol"] == ""
    assert len(audit_xlsx.WIDTHS) == len(audit_csv.COLUMNS)


def test_cells_are_inline_text_never_formulas_and_signature_is_absent():
    event = {**EVENT, "source": {"ip": "127.0.0.1", "user_agent": "=HYPERLINK(\"x\")\x01<b>&"}}
    content = audit_xlsx.workbook([event])
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        sheet = archive.read("xl/worksheets/sheet1.xml").decode()
    assert "<f>" not in sheet and 't="inlineStr"' in sheet and "firma" not in sheet
    # El texto se conserva tal cual (sin apóstrofo) y escapado como XML válido.
    assert sheet_rows(content)[1][audit_csv.COLUMNS.index(("navegador", ("source", "user_agent")))] == '=HYPERLINK("x")<b>&'


def test_header_is_frozen_and_filterable():
    with zipfile.ZipFile(io.BytesIO(audit_xlsx.workbook([EVENT]))) as archive:
        sheet = archive.read("xl/worksheets/sheet1.xml").decode()
    assert 'state="frozen"' in sheet
    assert re.search(r'<autoFilter ref="A1:Q2"/>', sheet)


def test_empty_export_is_still_a_valid_workbook():
    assert sheet_rows(audit_xlsx.workbook([])) == [[name for name, _ in audit_csv.COLUMNS]]
