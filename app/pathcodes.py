"""Screens ask for coded paths, so the app's route names are not written in what the browser receives.

``/api/sales/7/return`` is requested as ``/q/<code of sales>/7/<code of return>``. Each code is the first 12 characters
of a hash of the word; vite.config.js makes the same codes at build time. This hides names only: every route is still
protected by sign-in and role checks, which is what keeps people out.
"""
import base64
import hashlib
import re

PREFIX = "/q/"


def code(word: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(f"upos:{word}".encode()).digest()).decode()[:12]


def encode(path: str) -> str:
    """"/api/a/b" -> "/q/<a>/<b>"; used for the phone screen, which is not built."""
    return PREFIX + "/".join(code(part) for part in path.removeprefix("/api/").split("/"))


def encode_script(text: str) -> str:
    def swap(found):
        quote, rest = found[1], found[2]
        parts = []
        for part in rest.split("/"):
            word = re.match(r"[A-Za-z0-9_.-]*", part)[0]
            parts.append((code(word) if word else "") + part[len(word):])
        return quote + PREFIX + "/".join(parts)
    return re.sub(r"""(["'`])/api/([^"'`\s]*)""", swap, text)


class PathCodes:
    """Turns a coded path back into the real one before anything else looks at it."""

    def __init__(self, app, routes):
        self.app, self.routes, self.words = app, routes, None

    def _words(self) -> dict:
        if self.words is None:
            names = {part for path in self.routes() for part in path.split("/") if part and "{" not in part}
            # a route such as /{kind}.csv has a fixed ending inside one part; it arrives uncoded
            self.words = {code(name): name for name in names}
        return self.words

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith(PREFIX):
            words = self._words()
            real = "/api/" + "/".join(words.get(part, part) for part in scope["path"][len(PREFIX):].split("/"))
            scope = {**scope, "path": real, "raw_path": real.encode()}
        await self.app(scope, receive, send)
