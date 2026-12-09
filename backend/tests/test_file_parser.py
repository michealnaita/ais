from pathlib import Path

import docx
import pytest

from app.lib.file_parser import MAX_CHUNK_TOKENS, FileParser, count_tokens

SEED_DOCUMENT = (
    Path(__file__).resolve().parents[1]
    / "seed"
    / "submissions"
    / "S004_Ayse_Denizer.docx"
)

SENTENCE = "Solar modules lose efficiency as their cells become hotter in the sun. "


def build_docx(path: Path, blocks: list[tuple[str, str]]) -> Path:
    """A .docx of (kind, text) blocks: kind is "title", "heading" or "p"."""
    document = docx.Document()
    for kind, text in blocks:
        if kind == "title":
            document.add_paragraph(text, style="Title")
        elif kind == "heading":
            document.add_heading(text, level=1)
        else:
            document.add_paragraph(text)
    document.save(path)
    return path


def chunk_texts(path: Path) -> list[str]:
    return [chunk["text"] for chunk in FileParser.parse("doc", path).chunks]


class TestCountTokens:
    def test_counts_grow_with_the_text(self):
        """The tokenizer file pads and truncates to 128; counts must not."""
        assert count_tokens("hi") < 5
        assert count_tokens("word " * 400) > 128


class TestChunking:
    def test_short_paragraphs_merge_into_one_chunk(self, tmp_path: Path):
        path = build_docx(
            tmp_path / "a.docx",
            [("heading", "Aim"), ("p", "First paragraph."), ("p", "Second one.")],
        )
        assert chunk_texts(path) == ["First paragraph. Second one."]

    def test_headings_end_a_chunk(self, tmp_path: Path):
        path = build_docx(
            tmp_path / "a.docx",
            [
                ("heading", "Aim"),
                ("p", "First paragraph."),
                ("heading", "Method"),
                ("p", "Second one."),
            ],
        )
        assert chunk_texts(path) == ["First paragraph.", "Second one."]

    def test_long_paragraph_is_split(self, tmp_path: Path):
        path = build_docx(tmp_path / "a.docx", [("p", SENTENCE * 60)])
        chunks = chunk_texts(path)
        assert len(chunks) > 1
        assert all(count_tokens(text) <= MAX_CHUNK_TOKENS for text in chunks)

    def test_title_is_a_heading_not_a_chunk(self, tmp_path: Path):
        path = build_docx(
            tmp_path / "a.docx",
            [("title", "Outdoor Performance"), ("p", "Body text.")],
        )
        parser = FileParser.parse("doc", path)
        assert [chunk["text"] for chunk in parser.chunks] == ["Body text."]
        assert "<h1" in parser.document_html
        assert "Outdoor Performance" in parser.document_html

    @pytest.mark.parametrize(
        "heading", ["References", "5. References", "Bibliography", "Works Cited"]
    )
    def test_reference_section_is_not_chunked(self, tmp_path: Path, heading: str):
        path = build_docx(
            tmp_path / "a.docx",
            [
                ("heading", "Conclusion"),
                ("p", "Body text."),
                ("heading", heading),
                ("p", "Lab Manual. Experiment 3."),
                ("p", "Course Notes. Week 5."),
                ("heading", "Appendix"),
                ("p", "Appendix text."),
            ],
        )
        parser = FileParser.parse("doc", path)
        assert [chunk["text"] for chunk in parser.chunks] == [
            "Body text.",
            "Appendix text.",
        ]
        # Still shown in the preview
        assert "Lab Manual. Experiment 3." in parser.document_html

    def test_footnotes_are_not_chunked(self):
        parser = FileParser.parse("doc", SEED_DOCUMENT)
        texts = " ".join(chunk["text"] for chunk in parser.chunks)
        assert 'id="footnote-1"' in parser.document_html
        assert "invented for a test dataset" not in texts
