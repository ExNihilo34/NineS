"""NineS writes for Discord (a Markdown dialect). This turns that text into the small HTML subset Qt's own text
renderer draws. Everything is escaped first, so text from a web page or a model can never add markup of its own,
and only http(s), mailto and tel links survive. Standard library only."""
from __future__ import annotations

import html
import re

_LINK = re.compile(r"\[([^\]\n]{1,300})\]\(\s*&lt;?(https?://[^\s<>\"]+?|mailto:[^\s<>\"]+?|tel:[^\s<>\"]+?)&gt;?\s*\)"
                   r"|\[([^\]\n]{1,300})\]\(\s*(https?://[^\s<>\"]+?|mailto:[^\s<>\"]+?|tel:[^\s<>\"]+?)\s*\)")
_BARE = re.compile(r"(?<![\"'=>\w/])&lt;?(https?://(?:(?!&gt;|&quot;)[^\s<>\"])+)(?:&gt;)?|(?<![\"'=>\w/])(https?://(?:(?!&gt;|&quot;)[^\s<>\"])+)")
_HEAD = re.compile(r"^(#{1,4})\s+(.*)$")
_BULLET = re.compile(r"^(\s*)(?:[-*•◦▪]|\d{1,2}[.)])\s+(.*)$")
_NUMBER = re.compile(r"^\s*(\d{1,2})[.)]\s+")
_RULE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_CMD = re.compile(r"`(/[a-z][a-z ]*)`")


def _stash(store: list, piece: str) -> str:
    store.append(piece)
    return f"\x00{len(store) - 1}\x00"


def inline(text: str, accent: str, code_bg: str) -> str:
    """One line of text: links, bold, italic, underline, strike, code."""
    text = text.replace("\x00", "")
    out = html.escape(text, quote=True)
    kept: list[str] = []

    def link(m: re.Match) -> str:
        label, url = (m[1], m[2]) if m[1] is not None else (m[3], m[4])
        return _stash(kept, f'<a href="{url}" style="color:{accent};text-decoration:none">') + label + _stash(kept, "</a>")

    def bare(m: re.Match) -> str:
        url = m[1] or m[2]
        tail = ""
        while url and url[-1] in ".,;:!?)":
            url, tail = url[:-1], url[-1] + tail
        shown = re.sub(r"^https?://(www\.)?", "", url)
        shown = shown if len(shown) <= 44 else shown[:42] + "…"
        return _stash(kept, f'<a href="{url}" style="color:{accent};text-decoration:none">{shown}</a>') + tail

    out = re.sub(r"`([^`\n]+)`", lambda m: _stash(
        kept, f'<span style="font-family:Cascadia Mono,Consolas;background-color:{code_bg}">&nbsp;{m[1]}&nbsp;</span>'), out)
    out = _LINK.sub(link, out)
    out = _BARE.sub(bare, out)
    out = re.sub(r"\*\*\*(.+?)\*\*\*", r"<b><i>\1</i></b>", out)
    out = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", out)
    out = re.sub(r"__(.+?)__", r"<u>\1</u>", out)
    out = re.sub(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", out)
    out = re.sub(r"(?<!\w)_(?!\s)([^_\n]+?)(?<!\s)_(?!\w)", r"<i>\1</i>", out)
    out = re.sub(r"~~(.+?)~~", r"<s>\1</s>", out)
    return re.sub("\x00(\\d+)\x00", lambda m: kept[int(m[1])], out)


def to_html(text: str, accent: str = "#6ea8ff", muted: str = "#8fa0bd", code_bg: str = "#1c2740") -> str:
    """The whole text as paragraphs, headings and lists."""
    out: list[str] = []
    in_code = False
    gap = False
    for raw in (text or "").replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        if line.lstrip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            out.append(f'<p style="margin:0;font-family:Cascadia Mono,Consolas;color:{muted}">'
                       f'{html.escape(line).replace(" ", "&nbsp;") or "&nbsp;"}</p>')
            continue
        if not line.strip():
            gap = bool(out)
            continue
        top = 10 if gap else 3
        gap = False
        if _RULE.match(line):
            out.append(f'<p style="margin:8px 0;color:{muted}">·&nbsp;·&nbsp;·</p>')
            continue
        small = line.startswith("-# ")
        if small:
            line = line[3:]
        if m := _HEAD.match(line):
            size = {1: 125, 2: 115, 3: 108}.get(len(m[1]), 104)
            out.append(f'<p style="margin:{max(top, 12)}px 0 4px 0;font-size:{size}%;font-weight:600">'
                       f'{inline(m[2].replace("**", "").strip("* "), accent, code_bg)}</p>')
            continue
        if line.startswith("> "):
            out.append(f'<p style="margin:{top}px 0 0 14px;color:{muted}"><i>{inline(line[2:], accent, code_bg)}</i></p>')
            continue
        if (m := _BULLET.match(line)) and not line.lstrip().startswith("**"):
            depth = min(3, len(m[1].replace("\t", "  ")) // 2)
            number = _NUMBER.match(line)
            mark = f"{number[1]}." if number else ("•" if depth == 0 else "◦")
            out.append(f'<table style="margin-top:{top}px" cellspacing="0" cellpadding="0"><tr>'
                       f'<td width="{18 + depth * 16}" align="right" style="color:{accent}">{mark}&nbsp;&nbsp;</td>'
                       f'<td>{inline(m[2], accent, code_bg)}</td></tr></table>')
            continue
        style = f"margin:{top}px 0 0 0" + (f";color:{muted};font-size:88%" if small else "")
        out.append(f'<p style="{style}">{inline(line, accent, code_bg)}</p>')
    return "".join(out)


def preview(text: str) -> str:
    """One running line for a card: the sentences, without headings, list numbers and bullets."""
    out = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or re.match(r"^(#{1,4}\s|[-_*]{3,}$)", line):
            continue
        line = re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", line)
        if re.fullmatch(r"\W*\*\*[^*]+\*\*\W*", line):          # a bold line on its own is a heading
            continue
        said = plain(re.sub(r"^\*\*[^*]{2,40}:\*\*\s*", "", line))
        out.append(said[:1].upper() + said[1:] if line.startswith("**") else said)
    return "  ".join(x for x in out if x) or plain(text).replace("\n", "  ")


def plain(text: str) -> str:
    """For previews and the clipboard: the words without the marks."""
    text = re.sub(r"\[([^\]\n]+)\]\(<?[^)\s]+?>?\)", r"\1", text or "")
    text = re.sub(r"^\s*(?:#{1,4}|>|-#)\s+", "", text, flags=re.M)
    return re.sub(r"\*\*|__|~~|`|(?<!\w)\*(?=\S)|(?<=\S)\*(?!\w)", "", text).strip()
