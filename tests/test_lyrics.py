from app.services.lyrics import LyricsProcessor, normalize_text


def test_normalize_text_removes_invisible_characters() -> None:
    assert normalize_text("\ufeffฉัน\u200b  รักเธอ ") == "ฉัน รักเธอ"


def test_process_preserves_lines_and_code_switching() -> None:
    document = LyricsProcessor().process("ฉันรักเธอ\nHello VIORA")
    assert len(document.lines) == 2
    assert document.lines[0].display_text == "ฉันรักเธอ"
    assert any(unit.language == "th" for unit in document.lines[0].syllables)
    assert [unit.text for unit in document.lines[1].syllables] == ["Hello", "VIORA"]
    assert all(unit.language == "en" for unit in document.lines[1].syllables)
