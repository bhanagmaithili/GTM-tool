"""What a pasted link is and how to show it: Google Docs, Slides, Sheets and Forms, Drive files and
folders, YouTube, Loom, Vimeo and PDFs. Anything else is a plain link that may or may not embed.

People paste whatever their browser shows (an edit link, a share link, an old preview link), so
the stored link is kept as given for opening and sharing, and the embeddable form is worked out here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

GOOGLE = re.compile(r"^https://docs\.google\.com/(document|presentation|spreadsheets|forms)/d/(e/)?([\w-]{10,})")
DRIVE_FILE = re.compile(r"^https://drive\.google\.com/file/d/([\w-]{10,})")
DRIVE_FOLDER = re.compile(r"^https://drive\.google\.com/drive/(?:u/\d+/)?folders/([\w-]{10,})")
YOUTUBE = re.compile(r"^https://(?:www\.|m\.)?(?:youtube\.com/(?:watch\?(?:.*&)?v=|embed/|shorts/|live/)|youtu\.be/)([\w-]{11})")
LOOM = re.compile(r"^https://(?:www\.)?loom\.com/(?:share|embed)/([0-9a-f]{32})")
VIMEO = re.compile(r"^https://(?:www\.)?vimeo\.com/(\d+)")
KINDS = {"document": "doc", "presentation": "slides", "spreadsheets": "sheet", "forms": "form"}
# The default category each kind belongs in; the form only uses it when the workspace still has it.
CATEGORY = {"slides": "decks", "video": "videos", "doc": "documentation", "sheet": "documentation", "pdf": "documentation", "form": "documentation"}


@dataclass(frozen=True)
class Link:
    kind: str  # doc, slides, sheet, form, pdf, video, folder, file or link
    preview_url: str | None  # what an iframe can show
    thumbnail_url: str | None  # a picture of it, when one can be worked out

    @property
    def category(self) -> str | None:
        return CATEGORY.get(self.kind)


def _drive_thumbnail(file_id: str) -> str:
    # Shows only to people whose Google account can open the file; the page falls back to an icon.
    return f"https://drive.google.com/thumbnail?id={file_id}&sz=w640"


def web(url: str | None) -> bool:
    return bool(url) and urlparse(url).scheme in ("http", "https") and bool(urlparse(url).netloc)


def inspect(url: str) -> Link:
    url = url.strip()
    if found := GOOGLE.match(url):
        doc, published, file_id = found.groups()
        kind = KINDS[doc]
        if published:  # "Publish to the web" pages are already made for embedding
            return Link(kind, url, None)
        preview = f"https://docs.google.com/forms/d/{file_id}/viewform?embedded=true" if kind == "form" else f"https://docs.google.com/{doc}/d/{file_id}/preview"
        return Link(kind, preview, _drive_thumbnail(file_id))
    parsed = urlparse(url)
    drive_id = (parse_qs(parsed.query).get("id") or [None])[0] if parsed.netloc == "drive.google.com" and parsed.path in ("/open", "/uc") else None
    if found := DRIVE_FILE.match(url):
        drive_id = found[1]
    if drive_id:
        return Link("file", f"https://drive.google.com/file/d/{drive_id}/preview", _drive_thumbnail(drive_id))
    if found := DRIVE_FOLDER.match(url):
        return Link("folder", f"https://drive.google.com/embeddedfolderview?id={found[1]}#grid", None)
    if found := YOUTUBE.match(url):
        return Link("video", f"https://www.youtube-nocookie.com/embed/{found[1]}", f"https://i.ytimg.com/vi/{found[1]}/hqdefault.jpg")
    if found := LOOM.match(url):
        return Link("video", f"https://www.loom.com/embed/{found[1]}", None)
    if found := VIMEO.match(url):
        return Link("video", f"https://player.vimeo.com/video/{found[1]}", None)
    if parsed.path.lower().endswith(".pdf"):
        return Link("pdf", url, None)
    return Link("link", url if web(url) else None, None)
