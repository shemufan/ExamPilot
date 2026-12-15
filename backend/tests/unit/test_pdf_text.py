import pymupdf

from app.infrastructure.storage import pdf_text


def test_selectable_page_skips_inference(monkeypatch):
    def unexpected(_):
        raise AssertionError("OCR should not run")

    monkeypatch.setattr(pdf_text, "_recognize", unexpected)
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((30, 60), "TCP 2026")
        assert pdf_text.extract_page_text(page) == "TCP 2026"


def test_local_ocr_reads_scan_even_with_native_footer(monkeypatch):
    def no_fallback(*args, **kwargs):
        raise AssertionError("The packaged ONNX models must work offline")

    monkeypatch.setattr(pymupdf.Page, "get_textpage_ocr", no_fallback)
    with pymupdf.open() as doc:
        source = doc.new_page(width=500, height=400)
        source.insert_text((32, 80), "计算机网络", fontname="china-s", fontsize=24)
        source.insert_text((32, 135), "TCP 2026", fontsize=22)
        image = source.get_pixmap().tobytes()
        scan = doc.new_page(width=500, height=400)
        scan.insert_image(scan.rect, stream=image)
        scan.insert_text((420, 370), "12")
        text = "".join(pdf_text.extract_page_text(scan).split())
        assert "计算机网络" in text and "TCP2026" in text


def test_damaged_encoding_and_empty_result(monkeypatch):
    monkeypatch.setattr(pdf_text, "_recognize", lambda _: "修复的文字")
    with pymupdf.open() as doc:
        page = doc.new_page()
        monkeypatch.setattr(page, "get_text", lambda **kwargs: "\ufffd\ufffd\ue001")
        assert pdf_text.extract_page_text(page) == "修复的文字"
        monkeypatch.setattr(pdf_text, "_recognize", lambda _: "")
        assert pdf_text.extract_page_text(page) == ""
