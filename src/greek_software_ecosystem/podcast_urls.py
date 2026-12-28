"""Map ``_data/podcasts.yaml`` URL fields to UI chips and Markdown tables."""

from __future__ import annotations

from html import escape
from urllib.parse import urlparse

# CSV order: YAML key, short label for summary-table columns, HTML chip label, icon ``kind``.
_PODCAST_URL_SPECS: tuple[tuple[str, str, str, str], ...] = (
    ("website_url", "Web", "Website", "site"),
    ("spotify_url", "Spotify", "Spotify", "spotify"),
    ("youtube_url", "YouTube", "YouTube", "youtube"),
    ("apple_podcasts_url", "Apple", "Apple Podcasts", "apple"),
    ("google_podcasts_url", "Google", "Google Podcasts", "google_podcasts"),
    ("simplecast_url", "Simplecast", "Simplecast", "other"),
    ("podlist_url", "Podlist", "Podlist", "other"),
)


def _anchor_for_chip(yaml_key: str, chip_label: str, url: str) -> str:
    if yaml_key == "website_url":
        parsed = urlparse(url.strip())
        host = (parsed.netloc or "").lower()
        if host.startswith("www."):
            host = host[4:]
        return host or chip_label
    return chip_label


def podcast_links_from_entry(pod: dict) -> list[dict]:
    """
    Build ``links`` for ``page_podcasts.html`` - ``label``, ``url``, ``anchor``, ``kind``.
    """
    out: list[dict] = []
    for yaml_key, _short, chip_label, kind in _PODCAST_URL_SPECS:
        url = (pod.get(yaml_key) or "").strip()
        if not url:
            continue
        anchor = _anchor_for_chip(yaml_key, chip_label, url)
        out.append(
            {
                "label": chip_label,
                "url": url,
                "anchor": anchor,
                "kind": kind,
            }
        )
    return out


def podcast_summary_table_columns() -> list[tuple[str, str]]:
    """(YAML key, column header) for the wide **availability** table."""
    return [(spec[0], spec[1]) for spec in _PODCAST_URL_SPECS]


def podcast_summary_markdown_cell(pod: dict, yaml_key: str) -> str:
    """One table cell: ``[●](url)`` if present, else ``-``."""
    url = (pod.get(yaml_key) or "").strip()
    if not url:
        return "-"
    return f"[●]({url})"


def podcast_summary_matrix_markdown_lines(podcasts: list[dict]) -> list[str]:
    """GitHub-flavored Markdown rows for the all-shows × platforms table."""
    cols = podcast_summary_table_columns()
    lines: list[str] = [
        "| Podcast | " + " | ".join(h for _, h in cols) + " |",
        "| :--- | " + " | ".join(":---:" for _ in cols) + " |",
    ]
    for pod in podcasts:
        if not isinstance(pod, dict):
            continue
        title = (pod.get("title") or "").strip()
        if not title:
            continue
        cells = [podcast_summary_markdown_cell(pod, k) for k, _ in cols]
        safe = title.replace("|", "\\|")
        lines.append(f"| **{safe}** | " + " | ".join(cells) + " |")
    return lines


def podcast_summary_table_html(podcasts: list[dict]) -> str:
    """Semantic HTML table for the podcasts page (platform availability)."""
    cols = podcast_summary_table_columns()
    parts: list[str] = [
        '<div class="pod-scroll" role="region" aria-label="Podcasts by platform" tabindex="0">',
        '<table class="oc-table pod-table"><thead><tr><th scope="col">Podcast</th>',
    ]
    parts.extend(f'<th scope="col">{escape(h)}</th>' for _, h in cols)
    parts.append("</tr></thead><tbody>")
    for pod in podcasts:
        if not isinstance(pod, dict):
            continue
        title = (pod.get("title") or "").strip()
        if not title:
            continue
        added = (pod.get("added_display") or "").strip()
        title_html = escape(title)
        if added:
            title_html += f'<div class="oc-added">Added {escape(added)}</div>'
        parts.append(f'<tr><th scope="row">{title_html}</th>')
        for key, h in cols:
            url = (pod.get(key) or "").strip()
            if url:
                aria = escape(f"{title} - {h}")
                parts.append(
                    f'<td><a href="{escape(url)}" target="_blank" rel="noopener noreferrer" '
                    f'aria-label="{aria}">{escape(h)}</a></td>'
                )
            else:
                parts.append('<td class="is-muted pod-empty">-</td>')
        parts.append("</tr>")
    parts.append("</tbody></table></div>")
    return "".join(parts)
