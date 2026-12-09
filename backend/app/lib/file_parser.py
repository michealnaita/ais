import itertools
import math
import re
import uuid

import mammoth
from bs4 import BeautifulSoup, NavigableString, Tag

from app.services.vector_database import MAX_EMBEDDING_TOKENS, get_tokenizer

# Largest chunk the merge step builds: as much as the embedding model reads,
# so no part of a chunk is left out of its embedding
MAX_CHUNK_TOKENS = MAX_EMBEDDING_TOKENS

# Text in different blocks (paragraphs, list items) is joined with a space
TEXT_BLOCKS = ["p", "li"]

STYLE_MAP = """
p[style-name='Caption'] => figcaption:fresh
p[style-name='Title'] => h1.title:fresh
p[style-name='Subtitle'] => h2.subtitle:fresh
"""

HEADINGS = ["h1", "h2", "h3", "h4", "h5", "h6"]

# Sections, by heading, whose paragraphs and lists are not chunked: the
# reference list is shared boilerplate, not the student's writing
REFERENCE_HEADINGS = {
    "references",
    "reference list",
    "bibliography",
    "works cited",
    "sources",
}

# Leading section numbering on a heading, such as "5." or "5.1 "
HEADING_NUMBER = re.compile(r"^\d+(\.\d+)*\.?\s+")

# Ids mammoth gives the items of the footnote and endnote lists it appends
NOTE_ID_PREFIXES = ("footnote-", "endnote-")


# A sentence ends at . ! or ? (and any closing quote or bracket), followed by
# whitespace and the start of the next sentence: a capital, digit or opener.
SENTENCE_END = re.compile(r"[.!?][\"'”’)\]]*\s+(?=[\"'“‘(\[]?[A-Z0-9])")

# Words that end in a full stop without ending the sentence
ABBREVIATIONS = {
    "al",
    "approx",
    "dept",
    "dr",
    "e.g",
    "eg",
    "etc",
    "fig",
    "figs",
    "i.e",
    "ie",
    "jr",
    "mr",
    "mrs",
    "ms",
    "no",
    "nos",
    "p",
    "pp",
    "prof",
    "sr",
    "st",
    "vol",
    "vs",
}


def count_tokens(text: str) -> int:
    """Tokens in the text as the embedding model counts them, leaving out the
    [CLS] and [SEP] markers (MAX_EMBEDDING_TOKENS already allows for them)."""
    return len(get_tokenizer().encode(text, add_special_tokens=False).ids)


def sentence_starts(text: str) -> list[int]:
    """Offsets in the text where a sentence other than the first begins."""
    starts = []
    for match in SENTENCE_END.finditer(text):
        if text[match.start()] == ".":
            words = text[: match.start()].split()
            word = words[-1].lstrip("\"'“‘([").lower() if words else ""
            # "Dr. Smith", "e.g. This", "J. Smith": not the end of a sentence
            if word in ABBREVIATIONS or (len(word) == 1 and word.isalpha()):
                continue
        starts.append(match.end())
    return starts


def plan_cuts(counts: list[int]) -> list[int]:
    """Where to cut a run of pieces (sentences or list items) with these token
    counts so the groups are about the same size and, where the pieces allow,
    no larger than MAX_CHUNK_TOKENS. Returns the index of the first piece of
    each group after the first. A piece over the limit is never cut."""
    total = sum(counts)
    target = total / max(1, math.ceil(total / MAX_CHUNK_TOKENS))
    cuts = []
    current = 0
    for index, count in enumerate(counts):
        if current and current + count > target:
            overshoot = current + count - target
            undershoot = target - current
            if overshoot <= undershoot and current + count <= MAX_CHUNK_TOKENS:
                # Closer to the target with this piece than without it
                cuts.append(index + 1)
                current = 0
                continue
            cuts.append(index)
            current = 0
        current += count
    return [cut for cut in cuts if cut < len(counts)]


class FileParser:
    chunks: list[any]
    document_html: str

    def __init__(self, document_id: str, file_path: str):
        self.chunks = []
        self.file_path = file_path
        self._doc = self._convert_to_html()
        self.document_id = document_id

    def _convert_to_html(self):
        with open(self.file_path, "rb") as docx_file:
            result = mammoth.convert_to_html(docx_file, style_map=STYLE_MAP)
            html = result.value  # The generated HTML
            return BeautifulSoup(html)

    @staticmethod
    def parse(document_id: str, file_path: str):
        parser = FileParser(document_id, file_path)
        parser._parse_chunks()
        parser._register_chunks()
        parser._save_html()
        return parser

    def _save_html(self):
        self.document_html = str(self._doc)

    def _register_chunks(self):
        chunks = self._doc.find_all("div", attrs={"data-chunk-id": True})
        for chunk in chunks:
            self.chunks.append(
                {
                    "chunk_id": chunk["data-chunk-id"],
                    "text": self._chunk_text(chunk),
                    "document_id": self.document_id,
                }
            )

    @staticmethod
    def _chunk_text(chunk: Tag) -> str:
        """The chunk's text, with a space wherever one block ends and the next
        begins and at each <br>. Inline tags such as <strong> add no space, so
        a word split across them stays whole."""
        parts = []
        previous_block = None
        for node in chunk.descendants:
            if isinstance(node, Tag):
                if node.name == "br":
                    parts.append(" ")
                continue
            if not isinstance(node, NavigableString):
                continue
            block = node.find_parent(TEXT_BLOCKS)
            if previous_block is not None and block is not previous_block:
                parts.append(" ")
            parts.append(str(node))
            previous_block = block
        return "".join(parts)

    def _copy_tag(self, tag: Tag) -> Tag:
        """An empty tag with the same name and attributes."""
        attrs = {
            key: list(value) if isinstance(value, list) else value
            for key, value in tag.attrs.items()
        }
        return self._doc.new_tag(tag.name, attrs=attrs)

    def _split_at(self, container: Tag, offset: int) -> Tag:
        """Split container at this offset in its text: everything from there on
        moves to a copy of container placed right after it. Inline tags that
        straddle the split, such as <strong>, are copied too, so both halves
        keep their formatting. Returns the copy."""
        strings = [s for s in container.descendants if isinstance(s, NavigableString)]
        position = 0
        for string in strings:
            if position + len(string) > offset:
                break
            position += len(string)
        index = offset - position

        node = string
        if index > 0:
            before = NavigableString(string[:index])
            node = NavigableString(string[index:])
            string.replace_with(before)
            before.insert_after(node)
        else:
            # Split before whole tags rather than leave an empty copy behind
            while node.parent is not container and node.previous_sibling is None:
                node = node.parent

        # Move node and everything after it into copies of each ancestor, from
        # the innermost up to container.
        while True:
            parent = node.parent
            copy = self._copy_tag(parent)
            moving = [node, *node.next_siblings]
            parent.insert_after(copy)
            for sibling in moving:
                copy.append(sibling)
            if parent is container:
                return copy
            node = copy

    def _split_paragraph(self, paragraph: Tag):
        """Split a paragraph over MAX_CHUNK_TOKENS into several <p> elements at
        sentence ends. Every piece after the first is marked data-continued,
        so the page can style it to read as part of the same paragraph."""
        text = "".join(
            s for s in paragraph.descendants if isinstance(s, NavigableString)
        )
        bounds = [0, *sentence_starts(text), len(text)]
        counts = [count_tokens(text[a:b]) for a, b in itertools.pairwise(bounds)]
        offsets = [bounds[cut] for cut in plan_cuts(counts)]
        # From the last cut back, so earlier offsets still point at the same text
        for offset in reversed(offsets):
            self._split_at(paragraph, offset)["data-continued"] = ""

    def _split_list(self, list_tag: Tag):
        """Split a list over MAX_CHUNK_TOKENS into several lists of whole items.
        A numbered list's later parts carry on its numbering."""
        items = list_tag.find_all("li", recursive=False)
        counts = [count_tokens(self._chunk_text(item)) for item in items]
        cuts = plan_cuts(counts)
        first_number = int(list_tag.get("start", 1))
        previous = list_tag
        for group_start, group_end in zip(cuts, [*cuts[1:], len(items)]):
            part = self._copy_tag(list_tag)
            part["data-continued"] = ""
            if list_tag.name == "ol":
                part["start"] = str(first_number + group_start)
            for item in items[group_start:group_end]:
                part.append(item)
            previous.insert_after(part)
            previous = part

    def _parse_chunks(self):
        body = self._doc.find("body")
        if body is None:  # an empty document has nothing to chunk
            return
        first_child = body.find()

        current_node = first_child

        def is_chunk_container(node):
            return node.name == "div"

        def is_image_paragraph(node):
            return node.name == "p" and node.find("img") is not None

        def is_empty_paragraph(node):
            return (
                node.name == "p"
                and not is_image_paragraph(node)
                and not node.get_text().strip()
            )

        def is_paragraph(node):
            return (
                node.name == "p"
                and not is_image_paragraph(node)
                and not is_empty_paragraph(node)
            )

        def is_caption(node):
            return node is not None and node.name == "figcaption"

        def is_list(node):
            return node.name in ("ul", "ol")

        def is_heading(node):
            return node.name in HEADINGS

        def is_reference_heading(node):
            title = HEADING_NUMBER.sub("", node.get_text().strip())
            return title.strip().rstrip(":").lower() in REFERENCE_HEADINGS

        def is_notes_list(node):
            """The footnotes or endnotes mammoth appends to the document."""
            items = node.find_all("li", recursive=False) if is_list(node) else []
            return bool(items) and all(
                item.get("id", "").startswith(NOTE_ID_PREFIXES) for item in items
            )

        def create_chunk_container():
            chunk = self._doc.new_tag("div")
            chunk["data-chunk-id"] = uuid.uuid4().hex
            return chunk

        # Whether the loop is inside a reference section, whose paragraphs
        # and lists are left out of the chunks
        in_references = False

        # create chunks
        while current_node != None:
            if is_heading(current_node):  # never a chunk; may open references
                in_references = is_reference_heading(current_node)
                current_node = current_node.find_next_sibling()
                continue

            if is_image_paragraph(current_node):  # move the images into a <figure>
                images = current_node.find_all("img")
                # A caption may sit above or below the image in Word
                caption_above = current_node.find_previous_sibling()
                figure_tag = self._doc.new_tag("figure")
                for image in images:
                    # Leave a space so the text either side doesn't run together
                    image.replace_with(" ")
                    figure_tag.append(image)
                has_text = bool(current_node.get_text().strip())
                if has_text:
                    # Keep the paragraph's text where it is; the figure follows it
                    current_node.insert_after(figure_tag)
                else:
                    current_node.replace_with(figure_tag)
                    current_node = figure_tag
                caption_below = figure_tag.find_next_sibling()
                if is_caption(caption_below):
                    figure_tag.append(caption_below)
                elif is_caption(caption_above):
                    figure_tag.insert(0, caption_above)
                # Text left in the paragraph is chunked next time round; a
                # figure is not a chunk, so the loop moves past it.
                continue

            if is_empty_paragraph(current_node):  # blank line: drop it
                next_node = current_node.find_next_sibling()
                current_node.decompose()
                current_node = next_node
                continue

            # References and footnotes stay in the HTML but are not chunks, so
            # they are never compared
            if is_notes_list(current_node) or (
                in_references and (is_paragraph(current_node) or is_list(current_node))
            ):
                current_node = current_node.find_next_sibling()
                continue

            if is_paragraph(current_node):  # wrap paragraph tag in chuck container
                if count_tokens(self._chunk_text(current_node)) > MAX_CHUNK_TOKENS:
                    # The later pieces are wrapped when the loop reaches them
                    self._split_paragraph(current_node)
                container_tag = create_chunk_container()
                current_node.insert_before(container_tag)
                container_tag.append(current_node)
                current_node = container_tag
                continue

            if is_chunk_container(current_node):  # append all procceding paragraphs
                _next_node = current_node.find_next_sibling()
                next_node = (
                    _next_node if _next_node and is_paragraph(_next_node) else None
                )
                next_node_tokens = (
                    count_tokens(self._chunk_text(next_node)) if next_node else 0
                )
                chunk_tokens = count_tokens(self._chunk_text(current_node))
                if next_node and chunk_tokens + next_node_tokens <= MAX_CHUNK_TOKENS:
                    current_node.append(next_node)
                    continue

            # if current node is list  then wrap list in chunk container
            if is_list(current_node):
                if count_tokens(self._chunk_text(current_node)) > MAX_CHUNK_TOKENS:
                    self._split_list(current_node)
                container_tag = create_chunk_container()
                current_node.insert_before(container_tag)
                container_tag.append(current_node)
                # A list is a chunk of its own: following paragraphs start a
                # new chunk rather than being merged into it.
                current_node = container_tag

            current_node = current_node.find_next_sibling()
