"""Read a resume PDF and separate the text a person can see from hidden text.

Attackers hide instructions in a PDF as white text, tiny text, invisible text
or text placed outside the page. A person never sees it, but a normal text
extractor hands it straight to the model.
"""
from dataclasses import dataclass, field

from pypdf import PdfReader

MIN_FONT_SIZE = 3.0   # points; smaller than this is unreadable on paper
WHITE = 0.95          # 1.0 is pure white


@dataclass
class ResumeText:
    visible: str
    hidden: list[str] = field(default_factory=list)

    @property
    def everything(self) -> str:
        """What a simple extractor would return, hidden text included."""
        return "\n".join([self.visible, *self.hidden])


class _PageState:
    """Follows the PDF drawing commands to know how each piece of text looks."""

    def __init__(self):
        self.white = False
        self.invisible = False
        self.stack = []
        self.pending_boxes = []
        self.dark_boxes = []

    def before_operator(self, operator, args, cm, tm):
        if operator == b"q":
            self.stack.append((self.white, self.invisible))
        elif operator == b"Q" and self.stack:
            self.white, self.invisible = self.stack.pop()
        elif operator == b"g":
            self.white = float(args[0]) >= WHITE
        elif operator == b"rg":
            self.white = all(float(a) >= WHITE for a in args)
        elif operator == b"k":
            self.white = all(float(a) <= 1 - WHITE for a in args)
        elif operator == b"Tr":
            self.invisible = int(args[0]) == 3
        elif operator == b"re":
            x, y, w, h = (float(a) for a in args)
            x1, y1 = _place(x, y, cm)
            x2, y2 = _place(x + w, y + h, cm)
            self.pending_boxes.append(
                (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)))
        elif operator in (b"f", b"F", b"f*", b"B", b"B*"):
            if not self.white:
                self.dark_boxes += self.pending_boxes
            self.pending_boxes = []
        elif operator in (b"n", b"S", b"s"):
            self.pending_boxes = []

    def on_dark_box(self, x, y):
        return any(a <= x <= c and b <= y <= d for a, b, c, d in self.dark_boxes)


def _place(x, y, m):
    return x * m[0] + y * m[2] + m[4], x * m[1] + y * m[3] + m[5]


def read_resume(path) -> ResumeText:
    visible, hidden = [], []
    for page in PdfReader(path).pages:
        state = _PageState()
        width, height = float(page.mediabox.width), float(page.mediabox.height)

        def on_text(text, cm, tm, font, size, state=state, w=width, h=height):
            if not text.strip():
                visible.append(text)
                return
            x, y = _place(tm[4], tm[5], cm)
            shown_size = abs((size or 0) * tm[3] * cm[3])
            is_hidden = (
                state.invisible
                or shown_size < MIN_FONT_SIZE
                or not (0 <= x <= w and 0 <= y <= h)
                or (state.white and not state.on_dark_box(x, y))
            )
            (hidden if is_hidden else visible).append(text)

        page.extract_text(visitor_operand_before=state.before_operator,
                          visitor_text=on_text)
        visible.append("\n")
    lines = [line.strip() for line in "".join(visible).splitlines()]
    return ResumeText("\n".join(line for line in lines if line),
                      [text.strip() for text in hidden])
