"""Test verification for scanned report extraction and rasterization.

Verifies the resolution of the bug: 'can't extract anything from scanned reports'.
Confirms that:
1. Scanned / image-only PDFs rasterize at ~300 DPI, eliminating raw PDF bytecode leakage
   and cleanly extracting clinical parameters.
2. Multi-page image-only PDFs extract all pages correctly.
3. Extracted output satisfies schema validation:
   {test_name, value, unit, ref_low, ref_high, flag, source_page, source_location, confidence}.
4. Flags are computed deterministically in pure code from printed reference ranges.
"""

from pathlib import Path

from src.extraction.schema import FlagStatus
from src.stages.extract import ExtractValuesStage
from src.stages.ocr import OCRParseStage
from src.stages.schemas import ExtractValuesInput, OCRParseInput

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "scanned"


def test_scanned_pdf_rasterization_fixes_raw_binary_leak():
    """Confirms that OCRParseStage rasterizes scanned PDFs and extracts clean text without %PDF- leaks."""
    pdf_path = FIXTURES_DIR / "scanned_clean.pdf"
    assert pdf_path.exists(), "Synthetic scanned PDF fixture must exist"

    file_bytes = pdf_path.read_bytes()
    stage = OCRParseStage()
    parsed = stage.parse(OCRParseInput(file_bytes=file_bytes, filename="scanned_clean.pdf"))

    # Verify no raw bytecode leakage
    assert "%PDF-" not in parsed.full_text, (
        "Raw binary bytecode must not leak into OCR text output!"
    )
    # Verify clinical parameters extracted
    assert "Hemoglobin" in parsed.full_text
    assert "Platelets" in parsed.full_text
    assert parsed.confidence >= 0.70
    assert parsed.needs_clearer_image is False


def test_scanned_multipage_pdf_extracts_both_pages():
    """Confirms that multi-page image-only PDFs rasterize and parse both pages."""
    pdf_path = FIXTURES_DIR / "scanned_multipage.pdf"
    assert pdf_path.exists(), "Multi-page synthetic scanned PDF fixture must exist"

    file_bytes = pdf_path.read_bytes()
    stage = OCRParseStage()
    parsed = stage.parse(OCRParseInput(file_bytes=file_bytes, filename="scanned_multipage.pdf"))

    assert parsed.total_pages == 2
    assert len(parsed.pages) == 2
    # Verify Page 1 parameter and Page 2 parameter are present
    assert "Hemoglobin" in parsed.full_text
    assert "Serum Calcium" in parsed.full_text


def test_scanned_extraction_schema_validation_and_deterministic_flags():
    """Confirms that extracted output conforms to strict schema and computes deterministic flags."""
    pdf_path = FIXTURES_DIR / "scanned_clean.pdf"
    file_bytes = pdf_path.read_bytes()

    stage_ocr = OCRParseStage()
    stage_extract = ExtractValuesStage()

    parsed = stage_ocr.parse(OCRParseInput(file_bytes=file_bytes, filename="scanned_clean.pdf"))
    ext_out = stage_extract.extract(ExtractValuesInput(parsed_doc=parsed, raw_bytes=file_bytes))

    assert len(ext_out.items) == 4, f"Expected 4 tests, got {len(ext_out.items)}"

    tests_by_name = {item.test_name.lower(): item for item in ext_out.items}

    # Hemoglobin: 14.2 g/dL, ref 13.0 - 17.0 -> NORMAL
    hb = tests_by_name.get("hemoglobin")
    assert hb is not None
    assert hb.value == 14.2
    assert "g/dl" in hb.unit.lower()
    assert hb.ref_low == 13.0
    assert hb.ref_high == 17.0
    assert hb.flag == FlagStatus.NORMAL
    assert hb.source_page == 1
    assert hb.source_location is not None
    assert hb.confidence >= 0.80

    # White Blood Cell Count: 11.5, ref 4.0 - 10.0 -> HIGH
    wbc_key = next((k for k in tests_by_name if "white" in k or "wbc" in k), None)
    assert wbc_key is not None
    wbc = tests_by_name[wbc_key]
    assert wbc.value == 11.5
    assert wbc.flag == FlagStatus.HIGH

    # Platelets: 130.0, ref 150.0 - 450.0 -> LOW
    plt = tests_by_name.get("platelets")
    assert plt is not None
    assert plt.value == 130.0
    assert plt.flag == FlagStatus.LOW

    # Glucose: 105.0, ref 70.0 - 99.0 -> HIGH
    glu_key = next((k for k in tests_by_name if "glucose" in k), None)
    assert glu_key is not None
    glu = tests_by_name[glu_key]
    assert glu.value == 105.0
    assert glu.flag == FlagStatus.HIGH


def test_scanned_tesseract_spatial_row_extraction_offline(monkeypatch):
    """Verify Tesseract spatial row clustering and regex fallback extract tabular rows offline."""
    import sys
    import types

    pdf_path = FIXTURES_DIR / "scanned_clean.pdf"
    file_bytes = pdf_path.read_bytes()

    # Simulated multi-block Tesseract image_to_data output for scanned_clean.pdf
    mock_rows = [
        # y=280: header
        (280, 80, 20, "INVESTIGATION", 95),
        (280, 550, 20, "RESULT", 95),
        (280, 720, 20, "UNIT", 95),
        (280, 870, 20, "REFERENCE RANGE", 95),
        # y=330: Hemoglobin
        (330, 80, 20, "Hemoglobin", 96),
        (330, 550, 20, "14.2", 95),
        (330, 720, 20, "g/dL", 94),
        (330, 870, 20, "13.0", 95),
        (330, 915, 20, "-", 95),
        (330, 935, 20, "17.0", 95),
        # y=375: WBC
        (375, 80, 20, "White", 96),
        (375, 135, 20, "Blood", 96),
        (375, 195, 20, "Cell", 96),
        (375, 235, 20, "Count", 96),
        (375, 550, 20, "11.5", 95),
        (375, 720, 20, "10^3/uL", 93),
        (375, 870, 20, "4.0", 95),
        (375, 905, 20, "-", 95),
        (375, 925, 20, "10.0", 95),
        (375, 1100, 20, "HIGH", 96),
        # y=420: Platelets
        (420, 80, 20, "Platelets", 95),
        (420, 550, 20, "130.0", 94),
        (420, 720, 20, "10^3/uL", 92),
        (420, 870, 20, "150.0", 94),
        (420, 925, 20, "-", 94),
        (420, 945, 20, "450.0", 94),
        (420, 1100, 20, "LOW", 95),
        # y=465: Fasting Blood Glucose
        (465, 80, 20, "Fasting", 96),
        (465, 155, 20, "Blood", 96),
        (465, 220, 20, "Glucose", 96),
        (465, 550, 20, "105.0", 95),
        (465, 720, 20, "mg/dL", 94),
        (465, 870, 20, "70.0", 95),
        (465, 915, 20, "-", 95),
        (465, 935, 20, "99.0", 95),
        (465, 1100, 20, "HIGH", 96),
    ]
    fake_data = {
        "top": [r[0] for r in mock_rows],
        "left": [r[1] for r in mock_rows],
        "height": [r[2] for r in mock_rows],
        "width": [len(r[3]) * 10 for r in mock_rows],
        "text": [r[3] for r in mock_rows],
        "conf": [r[4] for r in mock_rows],
    }

    fake_pytesseract = types.ModuleType("pytesseract")
    fake_pytesseract.Output = types.SimpleNamespace(DICT="dict")
    fake_pytesseract.image_to_data = lambda img, output_type=None: fake_data

    monkeypatch.setitem(sys.modules, "pytesseract", fake_pytesseract)
    monkeypatch.setattr("shutil.which", lambda cmd: "/usr/bin/tesseract" if cmd == "tesseract" else None)

    stage_ocr = OCRParseStage()
    stage_extract = ExtractValuesStage()
    monkeypatch.setattr(
        stage_extract.router.tier3,
        "extract",
        lambda _b: (_ for _ in ()).throw(ValueError("Offline mode")),
    )

    parsed = stage_ocr.parse(OCRParseInput(file_bytes=file_bytes, filename="scanned_clean.pdf"))
    assert parsed.confidence >= 0.90
    assert "Hemoglobin  14.2  g/dL" in parsed.full_text

    ext_out = stage_extract.extract(ExtractValuesInput(parsed_doc=parsed, raw_bytes=file_bytes))
    assert len(ext_out.items) == 4
    by_name = {i.test_name.lower(): i for i in ext_out.items}
    assert by_name["hemoglobin"].flag == FlagStatus.NORMAL
    assert by_name["white blood cell count"].flag == FlagStatus.HIGH
    assert by_name["white blood cell count"].unit == "x10³/µL"
    assert by_name["platelets"].flag == FlagStatus.LOW
    assert by_name["fasting blood glucose"].flag == FlagStatus.HIGH
