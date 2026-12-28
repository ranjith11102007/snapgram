"""Small presentation filters shared by feed, comment, and story templates."""

import re

from django import template
from django.urls import reverse
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe

register = template.Library()

# Usernames may contain letters, digits, _, ., +, and - (Django's default
# validator plus the SNAPGRAM story mention validator).
MENTION_RE = re.compile(r"(?<![\w@])@([A-Za-z0-9_][A-Za-z0-9_.+-]*)")


def _escape_with_breaks(text):
    return escape(text).replace("\n", "<br>")


@register.filter
def mentionize(value):
    """Escape text and turn ``@username`` tokens into profile links.

    Newlines are converted to ``<br>`` so the output matches the previous
    ``linebreaksbr`` rendering while keeping user text escaped.
    """
    if not value:
        return ""
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    pieces = []
    last = 0
    for match in MENTION_RE.finditer(text):
        start, end = match.span()
        username = match.group(1)
        trailing = ""
        # Do not swallow sentence punctuation such as "@alice." or "@bob!".
        while username and username[-1] in ".-+":
            trailing = username[-1] + trailing
            username = username[:-1]
        if not username:
            continue
        if start > last:
            pieces.append(_escape_with_breaks(text[last:start]))
        url = reverse("accounts:profile_detail", args=[username])
        pieces.append(
            format_html(
                '<a class="mention-link" href="{}">@{}</a>',
                url,
                username,
            )
        )
        if trailing:
            pieces.append(escape(trailing))
        last = end
    if last < len(text):
        pieces.append(_escape_with_breaks(text[last:]))
    if not pieces:
        return _escape_with_breaks(text)
    return mark_safe("".join(pieces))
