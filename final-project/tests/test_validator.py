import os
import sys

# Allows pytest to find validator.py inside the src/ folder
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../src")))

from validator import MAX_FILE_SIZE, validate_file


def test_valid_pdf(tmp_path):
    pdf_file = tmp_path / "homework.pdf"
    pdf_file.write_bytes(b"%PDF-1.4 sample valid pdf content")

    result = validate_file(str(pdf_file), known_hashes=set())

    assert result["valid"] is True
    assert result["reasons"] == []
    assert len(result["sha256"]) == 64


def test_empty_file(tmp_path):
    empty_file = tmp_path / "empty.txt"
    empty_file.write_bytes(b"")

    result = validate_file(str(empty_file), known_hashes=set())

    assert result["valid"] is False
    assert "File is empty (0 bytes) or corrupted." in result["reasons"]


def test_oversized_file(tmp_path):
    big_file = tmp_path / "huge.txt"
    big_file.write_bytes(b"A" * (MAX_FILE_SIZE + 1))

    result = validate_file(str(big_file), known_hashes=set())

    assert result["valid"] is False
    assert any("exceeds maximum size" in r for r in result["reasons"])


def test_duplicate_file(tmp_path):
    txt_file = tmp_path / "notes.txt"
    txt_file.write_text("Hello cloud class!", encoding="utf-8")

    # First run gets the hash
    first_run = validate_file(str(txt_file), known_hashes=set())
    existing_hashes = {first_run["sha256"]}

    # Second run checks against that hash
    second_run = validate_file(str(txt_file), known_hashes=existing_hashes)

    assert second_run["valid"] is False
    assert any("Duplicate file detected" in r for r in second_run["reasons"])


def test_spoofed_executable(tmp_path):
    fake_pdf = tmp_path / "totally_safe.pdf"
    # MZ is the magic byte header for a Windows .exe file
    fake_pdf.write_bytes(b"MZ\x90\x00\x03\x00\x00\x00")

    result = validate_file(str(fake_pdf), known_hashes=set())

    assert result["valid"] is False
    assert any("Windows executable" in r for r in result["reasons"])