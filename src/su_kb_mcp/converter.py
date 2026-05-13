"""Convert Confluence storage-format XHTML to Obsidian-flavored Markdown.

Storage format is a flavor of XHTML with custom Confluence elements:
- <ac:structured-macro> for info/note/warning panels, code blocks, etc.
- <ac:link>/<ri:page> for internal links
- <ac:image>/<ri:attachment> for images and embeds
- <ac:task-list> for checkboxes

We pre-process these into plain HTML elements (or placeholder strings), then
let markdownify do the bulk conversion, then post-process placeholders into
Obsidian conventions ([[wikilinks]], ![[embeds]], > [!callouts]).
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from bs4 import BeautifulSoup, Tag
from markdownify import markdownify as md_convert

log = logging.getLogger(__name__)

CALLOUT_KINDS = {"info", "note", "warning", "tip", "panel", "success", "error"}

# Macros we intentionally drop without warning. These are dynamic Confluence
# features (auto-generated lists / TOCs) that have no useful static rendering;
# Obsidian provides outline panels natively, so a TOC export is redundant.
SILENT_DROPS = {"toc", "livesearch", "recently-updated", "children", "pagetree"}


@dataclass
class ConvertResult:
    """Output of converting one page's storage XHTML."""

    markdown: str
    warnings: list[str] = field(default_factory=list)
    referenced_titles: list[str] = field(default_factory=list)
    """Page titles referenced via <ac:link> — useful for link-rewriting pass."""


def convert_storage_to_markdown(storage_xhtml: str) -> ConvertResult:
    """Top-level conversion entry point."""
    soup = BeautifulSoup(storage_xhtml or "", "html.parser")
    warnings: list[str] = []
    referenced_titles: list[str] = []

    _convert_code_macros(soup)
    _convert_callout_macros(soup)
    _convert_expand_macros(soup)
    _convert_internal_links(soup, referenced_titles)
    _convert_images_and_embeds(soup)
    _convert_task_lists(soup)
    _convert_user_mentions(soup)
    _drop_unhandled_macros(soup, warnings)
    _drop_layout_wrappers(soup)

    html = str(soup)
    md = md_convert(
        html,
        heading_style="ATX",
        bullets="-",
        strip=["script", "style"],
    )

    md = _postprocess_placeholders(md)
    md = re.sub(r"\n{3,}", "\n\n", md).strip() + "\n"

    return ConvertResult(
        markdown=md,
        warnings=warnings,
        referenced_titles=referenced_titles,
    )


# ── Element conversions ──────────────────────────────────────────────────────


def _convert_code_macros(soup: BeautifulSoup) -> None:
    """<ac:structured-macro ac:name='code'> → <pre><code class='language-X'>."""
    for macro in soup.find_all("ac:structured-macro"):
        if macro.get("ac:name") != "code":
            continue
        lang = ""
        for param in macro.find_all("ac:parameter"):
            if param.get("ac:name") == "language":
                lang = param.get_text(strip=True)
                break
        body = macro.find("ac:plain-text-body")
        code = body.get_text() if body else ""
        pre = soup.new_tag("pre")
        code_tag = soup.new_tag("code")
        if lang:
            code_tag["class"] = f"language-{lang}"
        code_tag.string = code
        pre.append(code_tag)
        macro.replace_with(pre)


def _convert_callout_macros(soup: BeautifulSoup) -> None:
    """Info/note/warning panels → Obsidian callouts.

    We render as <blockquote> with a placeholder marker that the post-processor
    turns into `> [!info]` syntax.
    """
    for macro in soup.find_all("ac:structured-macro"):
        name = macro.get("ac:name", "")
        if name not in CALLOUT_KINDS:
            continue
        kind = "note" if name == "panel" else name
        body = macro.find("ac:rich-text-body")
        wrapper = soup.new_tag("blockquote")
        marker = soup.new_tag("p")
        marker.string = f"@@CALLOUT_{kind.upper()}@@"
        wrapper.append(marker)
        if body:
            for child in list(body.children):
                if hasattr(child, "extract"):
                    wrapper.append(child.extract())
                else:
                    wrapper.append(child)
        macro.replace_with(wrapper)


def _convert_expand_macros(soup: BeautifulSoup) -> None:
    """Confluence 'expand' macro → HTML <details>/<summary>.

    Obsidian renders <details> as a collapsible block, preserving the
    intent of the original. Markdown viewers without HTML rendering will
    still show the content (not hidden).
    """
    for macro in soup.find_all("ac:structured-macro"):
        if macro.get("ac:name") != "expand":
            continue
        title = "Details"
        for param in macro.find_all("ac:parameter"):
            if param.get("ac:name") == "title":
                title = param.get_text(strip=True) or "Details"
                break
        body = macro.find("ac:rich-text-body")

        details = soup.new_tag("details")
        summary = soup.new_tag("summary")
        summary.string = title
        details.append(summary)
        if body:
            for child in list(body.children):
                if hasattr(child, "extract"):
                    details.append(child.extract())
                else:
                    details.append(child)
        macro.replace_with(details)


def _convert_internal_links(soup: BeautifulSoup, referenced_titles: list[str]) -> None:
    """<ac:link><ri:page ri:content-title='Other'/></ac:link> → @@WIKILINK::Other@@."""
    for link in soup.find_all("ac:link"):
        page_ref = link.find("ri:page")
        body_el = link.find("ac:link-body") or link.find("ac:plain-text-link-body")
        if page_ref:
            title = page_ref.get("ri:content-title", "")
            display = body_el.get_text(strip=True) if body_el else title
            if title:
                referenced_titles.append(title)
                placeholder = (
                    f"@@WIKILINK::{title}::{display}@@"
                    if display and display != title
                    else f"@@WIKILINK::{title}@@"
                )
                link.replace_with(soup.new_string(placeholder))
                continue
        link.unwrap()


def _convert_images_and_embeds(soup: BeautifulSoup) -> None:
    """<ac:image><ri:attachment ri:filename='x.png'/></ac:image> → @@EMBED::x.png@@."""
    for img in soup.find_all("ac:image"):
        att = img.find("ri:attachment")
        if att:
            filename = att.get("ri:filename", "")
            if filename:
                img.replace_with(soup.new_string(f"@@EMBED::{filename}@@"))
                continue
        url_ref = img.find("ri:url")
        if url_ref:
            tag = soup.new_tag("img", src=url_ref.get("ri:value", ""))
            img.replace_with(tag)
            continue
        img.decompose()


def _convert_task_lists(soup: BeautifulSoup) -> None:
    """Confluence task lists → Markdown checkboxes."""
    for tlist in soup.find_all("ac:task-list"):
        ul = soup.new_tag("ul")
        for task in tlist.find_all("ac:task"):
            status_el = task.find("ac:task-status")
            body_el = task.find("ac:task-body")
            status = status_el.get_text(strip=True) if status_el else "incomplete"
            mark = "x" if status == "complete" else " "
            text = body_el.decode_contents() if body_el else ""
            li = soup.new_tag("li")
            li.append(BeautifulSoup(f"[{mark}] {text}", "html.parser"))
            ul.append(li)
        tlist.replace_with(ul)


def _convert_user_mentions(soup: BeautifulSoup) -> None:
    """<ri:user/> → @username (plain text)."""
    for user in soup.find_all("ri:user"):
        username = user.get("ri:username") or user.get("ri:account-id") or "user"
        user.replace_with(soup.new_string(f"@{username}"))


def _drop_unhandled_macros(soup: BeautifulSoup, warnings: list[str]) -> None:
    """Anything we don't know about: keep the inner body if there is one, else drop.

    Macros in SILENT_DROPS are dropped without a warning (dynamic content like
    TOCs that Obsidian provides natively).
    """
    seen: set[str] = set()
    for macro in soup.find_all("ac:structured-macro"):
        name = macro.get("ac:name", "unknown")
        if name in SILENT_DROPS:
            macro.decompose()
            continue
        if name not in seen:
            warnings.append(f"unhandled-macro:{name}")
            seen.add(name)
        body = macro.find("ac:rich-text-body")
        if body:
            macro.replace_with(body)
            if isinstance(body, Tag):
                body.unwrap()
        else:
            macro.decompose()


def _drop_layout_wrappers(soup: BeautifulSoup) -> None:
    """Layout containers add Markdown noise; unwrap them."""
    for tag_name in ("ac:layout", "ac:layout-section", "ac:layout-cell"):
        for el in soup.find_all(tag_name):
            el.unwrap()
    for el in soup.find_all(("ac:placeholder", "ac:emoticon")):
        el.decompose()


# ── Placeholder post-processing ──────────────────────────────────────────────


def _postprocess_placeholders(md: str) -> str:
    # Step 1: undo markdownify's underscore escapes inside our @@...@@ placeholders
    # (markdownify escapes _ as \_ to prevent accidental italics; our placeholders
    # don't want that escape because they're not user-visible content.)
    md = re.sub(
        r"@@([A-Z]+)([^@]*?)@@",
        lambda m: "@@" + m.group(1) + m.group(2).replace(r"\_", "_") + "@@",
        md,
    )

    # Step 2: now run the actual placeholder substitutions
    md = re.sub(r"@@WIKILINK::(.+?)@@", _wikilink_sub, md)
    md = re.sub(r"@@EMBED::(.+?)@@", r"![[\1]]", md)
    md = re.sub(
        r"^>\s*@@CALLOUT_(\w+)@@\s*$",
        lambda m: f"> [!{m.group(1).lower()}]",
        md,
        flags=re.MULTILINE,
    )
    return md


def _wikilink_sub(m: re.Match[str]) -> str:
    parts = m.group(1).split("::", 1)
    if len(parts) == 2:
        return f"[[{parts[0]}|{parts[1]}]]"
    return f"[[{parts[0]}]]"


# ── Frontmatter helper (used by writer) ──────────────────────────────────────


def build_frontmatter(
    *,
    page_id: str,
    title: str,
    space: str,
    version: int,
    version_when: str,
    source_url: str,
    last_synced_iso: str,
    ancestors: list[str],
    children: list[str],
    labels: list[str],
) -> str:
    """Build YAML frontmatter for a synced page.

    Wikilinks-in-YAML are intentional: Obsidian recognizes them, Dataview can
    query them, and the visual cost is small. Title is single-quoted to handle
    embedded quotes without escaping pain.
    """
    safe_title = title.replace("'", "''")
    lines = [
        "---",
        "type: source/confluence",
        f'page_id: "{page_id}"',
        f"title: '{safe_title}'",
        f"space: {space}",
        f"version: {version}",
        f"version_when: {version_when}",
        f"last_synced: {last_synced_iso}",
        f"source_url: {source_url}",
    ]
    if ancestors:
        lines.append(f'parent: "[[{ancestors[-1]}]]"')
        lines.append("ancestors:")
        for a in ancestors:
            lines.append(f'  - "[[{a}]]"')
    if children:
        lines.append("children:")
        for c in children:
            lines.append(f'  - "[[{c}]]"')
    lines.append("tags:")
    lines.append("  - source/confluence")
    lines.append(f"  - confluence/{space.lower()}")
    for label in labels:
        lines.append(f"  - label/{label}")
    lines.append("---")
    return "\n".join(lines)