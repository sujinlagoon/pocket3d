from functools import lru_cache
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlparse


ALLOWED_TAGS = {
    "p",
    "br",
    "strong",
    "b",
    "em",
    "i",
    "u",
    "ul",
    "ol",
    "li",
    "h2",
    "h3",
    "h4",
    "blockquote",
    "hr",
    "a",
}

VOID_TAGS = {"br", "hr"}

DROP_CONTENT_TAGS = {
    "script",
    "style",
    "iframe",
    "object",
    "embed",
    "svg",
    "math",
    "form",
    "noscript",
}


def is_safe_href(value):
    if not value:
        return False
    href = value.strip()
    lower = href.lower().replace("\x00", "")
    if lower.startswith(("javascript:", "data:", "vbscript:")):
        return False
    if href.startswith("/") and not href.startswith("//"):
        return True
    if href.startswith("#"):
        return True
    if lower.startswith(("mailto:", "tel:")):
        return True
    parsed = urlparse(href)
    return parsed.scheme in {"https", "http"} and bool(parsed.netloc)


class _SafeCmsHtmlParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self._drop_depth = 0
        self._open_stack = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in DROP_CONTENT_TAGS:
            self._drop_depth += 1
            return
        if self._drop_depth > 0:
            return
        if tag not in ALLOWED_TAGS:
            return
        if tag in VOID_TAGS:
            self.parts.append(f"<{tag}>")
            return
        attr_str = ""
        if tag == "a":
            href = ""
            for key, val in attrs:
                if key.lower() == "href" and val:
                    href = val.strip()
                    break
            if is_safe_href(href):
                safe_href = escape(href, quote=True)
                if href.startswith("http"):
                    attr_str = f' href="{safe_href}" rel="noopener noreferrer" target="_blank"'
                else:
                    attr_str = f' href="{safe_href}"'
        self._open_stack.append(tag)
        self.parts.append(f"<{tag}{attr_str}>")

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        if tag in VOID_TAGS and self._drop_depth == 0:
            self.parts.append(f"<{tag}>")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in DROP_CONTENT_TAGS:
            if self._drop_depth > 0:
                self._drop_depth -= 1
            return
        if self._drop_depth > 0 or tag not in ALLOWED_TAGS or tag in VOID_TAGS:
            return
        if tag in self._open_stack:
            while self._open_stack:
                top = self._open_stack.pop()
                self.parts.append(f"</{top}>")
                if top == tag:
                    break

    def handle_data(self, data):
        if self._drop_depth > 0:
            return
        self.parts.append(escape(data, quote=False))

    def get_html(self):
        while self._open_stack:
            self.parts.append(f"</{self._open_stack.pop()}>")
        return "".join(self.parts).strip()


def sanitize_cms_html(raw_html):
    if not raw_html:
        return ""
    parser = _SafeCmsHtmlParser()
    parser.feed(str(raw_html))
    parser.close()
    return parser.get_html()


@lru_cache(maxsize=16)
def _cached_public_content(raw_html):
    # Pure content only; no user, session, request or publication state.
    return sanitize_cms_html(raw_html)


def get_cached_sanitized_cms_html(raw_html):
    content = str(raw_html or "")
    # Bound per-worker memory; very large content is sanitized without caching.
    if len(content.encode("utf-8")) > 64 * 1024:
        return sanitize_cms_html(content)
    return _cached_public_content(content)
