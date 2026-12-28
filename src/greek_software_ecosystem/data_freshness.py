"""Derive directory freshness dates from git history and snapshot YAML.

Dates are calendar days only. Contributors do not maintain ``added`` fields:
the first commit that introduced a record is the added day, and the last commit
that changed parsed curated data is the updated day.
"""

from __future__ import annotations

import json
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path
import yaml

from greek_software_ecosystem.github_stars import parse_github_repo_url

_MONTHS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)

_HISTORY_PATHS = (
    "data/companies.yaml",
    "data/queries.yaml",
    "_data/companies.yaml",
    "_data/companies",
    "_data/queries.yaml",
    "_data/podcasts.yaml",
    "_data/cafe_resources.yaml",
    "_data/open_source_projects.yaml",
    "_data/open_greek_data.yaml",
)

_SECTIONS = ("employers", "resources", "open_source", "podcasts", "workspaces")


def format_day(value: str | date | datetime | None) -> str:
    """``2026-12-28`` → ``28 Dec 2026``. Empty when the value is missing or invalid."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return f"{value.day} {_MONTHS[value.month - 1]} {value.year}"
    raw = str(value).strip()
    if not raw:
        return ""
    day = raw[:10]
    try:
        parsed = date.fromisoformat(day)
    except ValueError:
        return ""
    return format_day(parsed)


def company_key(name: str) -> str:
    return " ".join((name or "").split()).casefold()


def url_key(url: str) -> str:
    return (url or "").strip().rstrip("/").casefold()


def podcast_key(title: str) -> str:
    return " ".join((title or "").split()).casefold()


def repo_key(url: str) -> str:
    parsed = parse_github_repo_url(url)
    if parsed:
        return f"{parsed[0]}/{parsed[1]}".casefold()
    return url_key(url)


def load_data_freshness(repo_root: Path | None = None) -> dict:
    """Return display dates and per-record added days for the static site."""
    root = Path(repo_root) if repo_root is not None else Path.cwd()
    empty = _empty_freshness()
    snapshots = _snapshot_days(root)
    empty.update(snapshots)

    git_ok = _git_history_available(root)
    if not git_ok:
        return empty

    walked = _walk_history(root)
    if walked is None:
        return empty

    current = _load_working_tree(root)
    today = date.today().isoformat()
    added = {section: dict(walked["added"][section]) for section in _SECTIONS}
    updated = dict(walked["updated"])

    for section in _SECTIONS:
        current_ids = set(current["records"][section])
        previous_ids = set(walked["records"][section])
        if current["fingerprints"][section] != walked["fingerprints"][section]:
            updated[section] = today
        for ident in current_ids - previous_ids:
            added[section][ident] = today
        for ident in list(added[section]):
            if ident not in current_ids:
                added[section].pop(ident, None)

    site_updated = max((d for d in updated.values() if d), default="")
    return {
        "available": True,
        "site_updated": site_updated,
        "site_updated_display": format_day(site_updated),
        "updated": updated,
        "updated_display": {k: format_day(v) for k, v in updated.items()},
        "added": added,
        "added_display": {
            section: {ident: format_day(day) for ident, day in rows.items()}
            for section, rows in added.items()
        },
        **snapshots,
    }


def _empty_freshness() -> dict:
    return {
        "available": False,
        "site_updated": "",
        "site_updated_display": "",
        "updated": {section: "" for section in _SECTIONS},
        "updated_display": {section: "" for section in _SECTIONS},
        "added": {section: {} for section in _SECTIONS},
        "added_display": {section: {} for section in _SECTIONS},
        "stars_updated": "",
        "stars_updated_display": "",
        "workable_updated": "",
        "workable_updated_display": "",
    }


def _snapshot_days(root: Path) -> dict:
    stars = _yaml_generated_day(root / "_data" / "open_source_github_stats.yaml")
    workable = _yaml_generated_day(root / "_data" / "workable_counts.yaml")
    return {
        "stars_updated": stars,
        "stars_updated_display": format_day(stars),
        "workable_updated": workable,
        "workable_updated_display": format_day(workable),
    }


def _yaml_generated_day(path: Path) -> str:
    if not path.is_file():
        return ""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return ""
    if not isinstance(data, dict):
        return ""
    raw = data.get("generated_at")
    if isinstance(raw, datetime):
        if raw.tzinfo is None:
            raw = raw.replace(tzinfo=timezone.utc)
        return raw.astimezone(timezone.utc).date().isoformat()
    if isinstance(raw, date):
        return raw.isoformat()
    text = str(raw or "").strip()
    if len(text) >= 10:
        try:
            return date.fromisoformat(text[:10]).isoformat()
        except ValueError:
            return ""
    return ""


def _git(root: Path, *args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return result.stdout


def _git_history_available(root: Path) -> bool:
    inside = _git(root, "rev-parse", "--is-inside-work-tree")
    if (inside or "").strip() != "true":
        return False
    shallow = _git(root, "rev-parse", "--is-shallow-repository")
    if (shallow or "").strip() == "true":
        return False
    head = _git(root, "rev-parse", "HEAD")
    return bool(head and head.strip())


def _walk_history(root: Path) -> dict | None:
    log = _git(
        root,
        "log",
        "--first-parent",
        "--reverse",
        "--format=%H %cs",
        "--",
        *_HISTORY_PATHS,
    )
    if log is None:
        return None

    companies: dict[str, dict] = {}
    queries_doc: dict | list | None = None
    podcasts_doc: dict | None = None
    cafe_doc: dict | None = None
    oss_doc: dict | None = None
    open_data_doc: dict | None = None
    company_mode = ""

    added = {section: {} for section in _SECTIONS}
    updated = {section: "" for section in _SECTIONS}
    fingerprints = {section: "" for section in _SECTIONS}
    records = {section: {} for section in _SECTIONS}

    for line in log.splitlines():
        line = line.strip()
        if not line:
            continue
        commit, _, day = line.partition(" ")
        if not commit or not day:
            continue
        changed = _changed_paths(root, commit)
        if changed is None:
            return None

        if any(p in {"data/companies.yaml", "_data/companies.yaml"} for p in changed) or any(
            p.startswith("_data/companies/") for p in changed
        ):
            company_mode, companies = _load_companies_at(root, commit, changed, companies, company_mode)

        if "data/queries.yaml" in changed or "_data/queries.yaml" in changed:
            queries_doc = _load_yaml_at(root, commit, ("_data/queries.yaml", "data/queries.yaml"))
        if "_data/podcasts.yaml" in changed:
            podcasts_doc = _as_dict(_load_yaml_at(root, commit, ("_data/podcasts.yaml",)))
        if "_data/cafe_resources.yaml" in changed:
            cafe_doc = _as_dict(_load_yaml_at(root, commit, ("_data/cafe_resources.yaml",)))
        if "_data/open_source_projects.yaml" in changed:
            oss_doc = _as_dict(_load_yaml_at(root, commit, ("_data/open_source_projects.yaml",)))
        if "_data/open_greek_data.yaml" in changed:
            open_data_doc = _as_dict(_load_yaml_at(root, commit, ("_data/open_greek_data.yaml",)))

        snapshot = _snapshot_from_docs(
            companies=companies,
            queries_doc=queries_doc,
            podcasts_doc=podcasts_doc,
            cafe_doc=cafe_doc,
            oss_doc=oss_doc,
            open_data_doc=open_data_doc,
        )
        _apply_snapshot(snapshot, day, added, updated, fingerprints, records)

    return {
        "added": added,
        "updated": updated,
        "fingerprints": fingerprints,
        "records": records,
    }


def _changed_paths(root: Path, commit: str) -> set[str] | None:
    parent = _git(root, "rev-parse", f"{commit}^")
    if parent and parent.strip():
        out = _git(root, "diff", "--name-only", parent.strip(), commit)
    else:
        out = _git(root, "diff-tree", "--no-commit-id", "--name-only", "-r", "--root", commit)
    if out is None:
        return None
    return {line.strip() for line in out.splitlines() if line.strip()}


def _load_companies_at(
    root: Path,
    commit: str,
    changed: set[str],
    current: dict[str, dict],
    mode: str,
) -> tuple[str, dict[str, dict]]:
    dir_files = _list_company_files(root, commit)
    if dir_files:
        next_mode = "dir"
        companies = dict(current) if mode == "dir" else {}
        if mode != "dir":
            for path in dir_files:
                doc = _as_dict(_load_yaml_at(root, commit, (path,)))
                key = company_key(str((doc or {}).get("name") or ""))
                if key and doc:
                    companies[key] = doc
            return next_mode, companies
        for path in changed:
            if not path.startswith("_data/companies/") or not path.endswith(".yaml"):
                continue
            if path not in dir_files:
                # File removed: drop the company whose source path disappeared.
                companies = {
                    key: doc
                    for key, doc in companies.items()
                    if _company_source_path(doc) != path
                }
                # Source path is not stored; rebuild from remaining files.
                companies = {}
                for remain in dir_files:
                    doc = _as_dict(_load_yaml_at(root, commit, (remain,)))
                    key = company_key(str((doc or {}).get("name") or ""))
                    if key and doc:
                        companies[key] = doc
                return next_mode, companies
            doc = _as_dict(_load_yaml_at(root, commit, (path,)))
            # Drop any previous identity that lived in this file, then add current.
            companies = {
                key: row
                for key, row in companies.items()
                if _company_source_path(row) != path
            }
            key = company_key(str((doc or {}).get("name") or ""))
            if key and doc:
                doc = dict(doc)
                doc["_source_path"] = path
                companies[key] = doc
        return next_mode, companies

    blob = _load_yaml_at(root, commit, ("_data/companies.yaml", "data/companies.yaml"))
    companies = {}
    if isinstance(blob, list):
        for row in blob:
            if not isinstance(row, dict):
                continue
            key = company_key(str(row.get("name") or ""))
            if key:
                companies[key] = row
    return "list", companies


def _company_source_path(doc: dict) -> str:
    return str(doc.get("_source_path") or "")


def _list_company_files(root: Path, commit: str) -> list[str]:
    out = _git(root, "ls-tree", "-r", "--name-only", commit, "--", "_data/companies")
    if not out:
        return []
    return [line.strip() for line in out.splitlines() if line.strip().endswith(".yaml")]


def _load_yaml_at(root: Path, commit: str, paths: tuple[str, ...]):
    for path in paths:
        blob = _git(root, "show", f"{commit}:{path}")
        if blob is None:
            continue
        try:
            return yaml.safe_load(blob)
        except yaml.YAMLError:
            return None
    return None


def _as_dict(value) -> dict | None:
    return value if isinstance(value, dict) else None


def _load_working_tree(root: Path) -> dict:
    companies: dict[str, dict] = {}
    companies_dir = root / "_data" / "companies"
    if companies_dir.is_dir():
        for path in sorted(companies_dir.glob("*.yaml")):
            doc = _read_yaml(path)
            if isinstance(doc, dict):
                key = company_key(str(doc.get("name") or ""))
                if key:
                    companies[key] = doc
    else:
        blob = _read_yaml(root / "_data" / "companies.yaml")
        if isinstance(blob, list):
            for row in blob:
                if isinstance(row, dict):
                    key = company_key(str(row.get("name") or ""))
                    if key:
                        companies[key] = row
    snapshot = _snapshot_from_docs(
        companies=companies,
        queries_doc=_read_yaml(root / "_data" / "queries.yaml"),
        podcasts_doc=_as_dict(_read_yaml(root / "_data" / "podcasts.yaml")),
        cafe_doc=_as_dict(_read_yaml(root / "_data" / "cafe_resources.yaml")),
        oss_doc=_as_dict(_read_yaml(root / "_data" / "open_source_projects.yaml")),
        open_data_doc=_as_dict(_read_yaml(root / "_data" / "open_greek_data.yaml")),
    )
    return snapshot


def _read_yaml(path: Path):
    if not path.is_file():
        return None
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None


def _snapshot_from_docs(
    *,
    companies: dict[str, dict],
    queries_doc,
    podcasts_doc: dict | None,
    cafe_doc: dict | None,
    oss_doc: dict | None,
    open_data_doc: dict | None,
) -> dict:
    records = {
        "employers": _employer_records(companies),
        "resources": {},
        "open_source": _oss_records(oss_doc),
        "podcasts": _podcast_records(podcasts_doc),
        "workspaces": _workspace_records(cafe_doc),
    }
    records["resources"].update(_query_records(queries_doc))
    records["resources"].update(_open_data_records(open_data_doc))
    fingerprints = {
        section: json.dumps(records[section], sort_keys=True, ensure_ascii=False)
        for section in _SECTIONS
    }
    return {"records": records, "fingerprints": fingerprints}


def _employer_records(companies: dict[str, dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for key, doc in companies.items():
        out[key] = {
            "name": str(doc.get("name") or "").strip(),
            "url": str(doc.get("url") or "").strip(),
            "careers_url": str(doc.get("careers_url") or "").strip(),
            "work_policy": str(doc.get("work_policy") or "").strip(),
            "sectors": _str_list(doc.get("sectors")),
            "locations": _str_list(doc.get("locations")),
        }
    return out


def _query_records(doc) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not isinstance(doc, dict):
        return out
    for sec in doc.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        for query in sec.get("queries") or []:
            if not isinstance(query, dict):
                continue
            url = str(query.get("url") or "").strip()
            name = str(query.get("name") or "").strip()
            if not url or not name:
                continue
            out[url_key(url)] = {
                "name": name,
                "url": url,
                "description": str(query.get("description") or "").strip(),
            }
    return out


def _open_data_records(doc: dict | None) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not doc:
        return out
    for row in doc.get("entries") or []:
        if not isinstance(row, dict):
            continue
        url = str(row.get("url") or "").strip()
        name = str(row.get("name") or "").strip()
        if not url or not name:
            continue
        out[url_key(url)] = {
            "name": name,
            "url": url,
            "description": str(row.get("description") or "").strip(),
        }
    return out


def _podcast_records(doc: dict | None) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not doc:
        return out
    for row in doc.get("podcasts") or []:
        if not isinstance(row, dict):
            continue
        title = str(row.get("title") or "").strip()
        if not title:
            continue
        out[podcast_key(title)] = {
            "title": title,
            "website_url": str(row.get("website_url") or "").strip(),
            "description": str(row.get("description") or "").strip(),
        }
    return out


def _workspace_records(doc: dict | None) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not doc:
        return out
    for row in doc.get("entries") or []:
        if not isinstance(row, dict):
            continue
        title = str(row.get("title") or "").strip()
        url = str(row.get("url") or "").strip()
        if not title or not url:
            continue
        out[url_key(url)] = {
            "title": title,
            "url": url,
            "location": str(row.get("location") or "").strip(),
            "description": str(row.get("description") or "").strip(),
        }
    return out


def _oss_records(doc: dict | None) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not doc:
        return out
    for row in doc.get("projects") or []:
        if not isinstance(row, dict):
            continue
        title = str(row.get("title") or "").strip()
        url = str(row.get("url") or "").strip()
        if not title or not url:
            continue
        out[repo_key(url)] = {
            "title": title,
            "url": url,
            "description": str(row.get("description") or "").strip(),
        }
    return out


def _str_list(value) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _apply_snapshot(snapshot, day, added, updated, fingerprints, records) -> None:
    for section in _SECTIONS:
        current = snapshot["records"][section]
        if snapshot["fingerprints"][section] != fingerprints[section]:
            updated[section] = day
            fingerprints[section] = snapshot["fingerprints"][section]
        for ident in current:
            added[section].setdefault(ident, day)
        records[section] = current
