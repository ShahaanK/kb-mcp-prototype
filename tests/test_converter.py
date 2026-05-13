"""Converter tests — pure function, no network."""
from __future__ import annotations

from su_kb_mcp.converter import build_frontmatter, convert_storage_to_markdown


def test_plain_paragraph_converts():
    out = convert_storage_to_markdown("<p>Hello <strong>world</strong>.</p>")
    assert "Hello **world**." in out.markdown


def test_heading_levels():
    out = convert_storage_to_markdown(
        "<h1>One</h1><h2>Two</h2><h3>Three</h3>"
    )
    assert "# One" in out.markdown
    assert "## Two" in out.markdown
    assert "### Three" in out.markdown


def test_code_macro_preserves_language():
    storage = """
    <ac:structured-macro ac:name="code">
      <ac:parameter ac:name="language">python</ac:parameter>
      <ac:plain-text-body><![CDATA[print("hello")]]></ac:plain-text-body>
    </ac:structured-macro>
    """
    out = convert_storage_to_markdown(storage)
    assert "```python" in out.markdown
    assert 'print("hello")' in out.markdown


def test_info_panel_becomes_obsidian_callout():
    storage = """
    <ac:structured-macro ac:name="info">
      <ac:rich-text-body><p>Heads up.</p></ac:rich-text-body>
    </ac:structured-macro>
    """
    out = convert_storage_to_markdown(storage)
    assert "> [!info]" in out.markdown
    assert "Heads up." in out.markdown


def test_warning_panel_becomes_warning_callout():
    storage = """
    <ac:structured-macro ac:name="warning">
      <ac:rich-text-body><p>Careful.</p></ac:rich-text-body>
    </ac:structured-macro>
    """
    out = convert_storage_to_markdown(storage)
    assert "> [!warning]" in out.markdown


def test_internal_link_becomes_wikilink():
    storage = '<ac:link><ri:page ri:content-title="Other Page"/></ac:link>'
    out = convert_storage_to_markdown(storage)
    assert "[[Other Page]]" in out.markdown
    assert "Other Page" in out.referenced_titles


def test_internal_link_with_alias():
    storage = (
        '<ac:link><ri:page ri:content-title="Other Page"/>'
        '<ac:link-body>click here</ac:link-body></ac:link>'
    )
    out = convert_storage_to_markdown(storage)
    assert "[[Other Page|click here]]" in out.markdown


def test_image_attachment_becomes_embed():
    storage = '<ac:image><ri:attachment ri:filename="diagram.png"/></ac:image>'
    out = convert_storage_to_markdown(storage)
    assert "![[diagram.png]]" in out.markdown


def test_task_list_renders_checkboxes():
    storage = """
    <ac:task-list>
      <ac:task>
        <ac:task-status>complete</ac:task-status>
        <ac:task-body>Done</ac:task-body>
      </ac:task>
      <ac:task>
        <ac:task-status>incomplete</ac:task-status>
        <ac:task-body>Todo</ac:task-body>
      </ac:task>
    </ac:task-list>
    """
    out = convert_storage_to_markdown(storage)
    assert "[x] Done" in out.markdown
    assert "[ ] Todo" in out.markdown


def test_unknown_macro_keeps_body_and_warns():
    storage = """
    <ac:structured-macro ac:name="someunknown">
      <ac:rich-text-body><p>kept</p></ac:rich-text-body>
    </ac:structured-macro>
    """
    out = convert_storage_to_markdown(storage)
    assert "kept" in out.markdown
    assert any("someunknown" in w for w in out.warnings)


def test_empty_input_is_safe():
    out = convert_storage_to_markdown("")
    assert out.markdown.strip() == ""


def test_frontmatter_includes_required_fields():
    fm = build_frontmatter(
        page_id="123",
        title="Claude FAQ",
        space="ITSAI",
        version=5,
        version_when="2026-05-10T19:22:11Z",
        source_url="https://x/wiki/spaces/ITSAI/pages/123",
        last_synced_iso="2026-05-12T14:00:00Z",
        ancestors=["AI", "Claude"],
        children=["Setup"],
        labels=["faq", "claude"],
    )
    assert "type: source/confluence" in fm
    assert 'page_id: "123"' in fm
    assert "title: 'Claude FAQ'" in fm
    assert "version: 5" in fm
    assert '  - "[[AI]]"' in fm
    assert '  - "[[Claude]]"' in fm
    assert '  - "[[Setup]]"' in fm
    assert "  - label/faq" in fm


def test_frontmatter_escapes_single_quotes_in_title():
    fm = build_frontmatter(
        page_id="1",
        title="What's up",
        space="ITSAI",
        version=1,
        version_when="",
        source_url="",
        last_synced_iso="",
        ancestors=[],
        children=[],
        labels=[],
    )
    assert "title: 'What''s up'" in fm
