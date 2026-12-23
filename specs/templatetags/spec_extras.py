"""Template helpers, incl. a small, safe Markdown-subset renderer.

We render a deliberately limited subset of Markdown (headings, bold, ordered and
unordered lists, paragraphs) so we don't need a third-party dependency. All text
is HTML-escaped first, so model output cannot inject markup.
"""

from __future__ import annotations

import re

from django import template
from django.utils.html import conditional_escape
from django.utils.safestring import mark_safe

register = template.Library()


def _inline(text: str) -> str:
    """Escape, then apply inline formatting (bold, italic, code)."""
    text = conditional_escape(text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"`(.+?)`", r"<code>\1</code>", text)
    text = re.sub(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)", r"<em>\1</em>", text)
    return text


@register.filter(name="markdown")
def markdown(value: str) -> str:
    if not value:
        return ""

    lines = value.replace("\r\n", "\n").split("\n")
    html: list[str] = []
    list_type: str | None = None  # "ul" or "ol"
    para: list[str] = []

    def flush_para():
        if para:
            html.append("<p>" + _inline(" ".join(para)) + "</p>")
            para.clear()

    def close_list():
        nonlocal list_type
        if list_type:
            html.append(f"</{list_type}>")
            list_type = None

    for raw in lines:
        line = raw.rstrip()
        stripped = line.strip()

        if not stripped:
            flush_para()
            close_list()
            continue

        heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading:
            flush_para()
            close_list()
            level = min(len(heading.group(1)) + 1, 6)  # shift so ## -> h3 visually
            html.append(f"<h{level}>{_inline(heading.group(2))}</h{level}>")
            continue

        ol = re.match(r"^\d+[.)]\s+(.*)$", stripped)
        ul = re.match(r"^[-*+]\s+(.*)$", stripped)
        if ol:
            flush_para()
            if list_type != "ol":
                close_list()
                html.append("<ol>")
                list_type = "ol"
            html.append("<li>" + _inline(ol.group(1)) + "</li>")
            continue
        if ul:
            flush_para()
            if list_type != "ul":
                close_list()
                html.append("<ul>")
                list_type = "ul"
            html.append("<li>" + _inline(ul.group(1)) + "</li>")
            continue

        close_list()
        para.append(stripped)

    flush_para()
    close_list()
    return mark_safe("\n".join(html))


@register.filter(name="money")
def money(value, currency="USD") -> str:
    """Format a decimal as currency, e.g. 1234.5 -> '$1,234.50' (USD)."""
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return str(value)
    symbol = {"USD": "$", "EUR": "€", "GBP": "£"}.get(currency, "")
    sep = f"{symbol}{amount:,.2f}"
    return sep if symbol else f"{amount:,.2f} {currency}"


@register.simple_tag(takes_context=True)
def can_delete(context, product):
    from accounts.permissions import can_delete_product

    return can_delete_product(context["request"].user, product)
