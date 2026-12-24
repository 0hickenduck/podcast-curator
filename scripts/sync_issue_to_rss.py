#!/usr/bin/env python3
"""Publish curated episodes into language-specific RSS feeds (curated-en.xml / curated-ja.xml).

Supports direct publishing by candidate IDs (--ids / --ids-file / --body-file --include-unchecked)
as well as optional GitHub Issue checkbox sync (used by .github/workflows/sync_curated.yml).

AntennaPod auto-download compatibility:
- New items receive a fresh publish-time <pubDate> strictly later than the feed's existing maximum
  <pubDate>, incrementing by 1 minute in the requested listening order (first item in batch =
  earliest pubDate so Date-ascending queues play series in order).
- Original publication date is prepended to <description> as "原发布：YYYY-MM-DD".
- Existing items in the feed are left completely untouched.
"""

import argparse
import datetime
import email.utils
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET

try:
    import yaml
except ImportError:  # Optional: only needed if falling back to sources.yaml for language
    yaml = None

ITUNES_NS = "http://www.itunes.com/dtds/podcast-1.0.dtd"
PODCAST_NS = "https://podcastindex.org/namespace/1.0"
REPO_URL = "https://github.com/0hickenduck/podcast-curator"

CHANNEL_DEFAULTS = {
    "en": {
        "title": "Curated · English",
        "description": "Hand-picked English podcast episodes curated from followed feeds. Audio links point to the original publishers.",
        "language": "en",
    },
    "ja": {
        "title": "Curated · 日本語",
        "description": "厳選した日本語ポッドキャストエピソード。音声リンクは元の配信元を参照します。",
        "language": "ja",
    },
}


def normalize_language(lang: str | None) -> str:
    if not lang:
        return ""
    cleaned = lang.strip().lower().replace("_", "-")
    if not cleaned:
        return ""
    return cleaned.split("-", 1)[0]


def load_source_languages(sources_path: str) -> dict[str, str]:
    if not sources_path or not os.path.exists(sources_path) or yaml is None:
        return {}
    with open(sources_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    mapping: dict[str, str] = {}
    for entry in data.get("feeds") or []:
        if isinstance(entry, dict):
            url = (entry.get("url") or "").strip()
            lang = normalize_language(entry.get("language"))
            if url and lang:
                mapping[url] = lang
    return mapping


def get_issue_bodies(body_file: str | None) -> list[str]:
    if body_file:
        with open(body_file, "r", encoding="utf-8") as f:
            return [f.read()]

    event_path = os.environ.get("GITHUB_EVENT_PATH")
    if event_path and os.path.exists(event_path):
        with open(event_path, "r", encoding="utf-8") as f:
            event = json.load(f)

        if "issue" in event and event["issue"]:
            body = event["issue"].get("body") or ""
            return [body]

        # workflow_dispatch: fetch open issues with label recommendation
        token = os.environ.get("GITHUB_TOKEN")
        repo = os.environ.get("GITHUB_REPOSITORY")
        if not token or not repo:
            print("Error: GITHUB_TOKEN and GITHUB_REPOSITORY required for API fetch", file=sys.stderr)
            sys.exit(1)

        api_url = f"https://api.github.com/repos/{repo}/issues?state=open&labels=recommendation&per_page=100"
        req = urllib.request.Request(
            api_url,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "podcast-curator/1.0",
            },
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            issues = json.load(resp)
        return [iss["body"] for iss in issues if iss.get("body")]

    print("Error: Provide --ids, --ids-file, --body-file, or run with GITHUB_EVENT_PATH.", file=sys.stderr)
    sys.exit(1)


def parse_checked_ids(bodies: list[str], include_unchecked: bool = False) -> list[str]:
    if include_unchecked:
        pattern = re.compile(r"^\s*[-*]\s+\[[xX ]\]\s+.*?\b([0-9a-f]{10})\b")
    else:
        pattern = re.compile(r"^\s*[-*]\s+\[[xX]\]\s+.*?\b([0-9a-f]{10})\b")
    ids = []
    seen = set()
    for body in bodies:
        for line in body.splitlines():
            m = pattern.match(line)
            if m:
                ep_id = m.group(1).lower()
                if ep_id not in seen:
                    seen.add(ep_id)
                    ids.append(ep_id)
    return ids


def parse_direct_ids(raw_ids: list[str] | None, ids_file: str | None) -> list[str]:
    tokens: list[str] = []
    if raw_ids:
        for item in raw_ids:
            tokens.extend(re.findall(r"\b[0-9a-fA-F]{10}\b", item))
    if ids_file:
        with open(ids_file, "r", encoding="utf-8") as f:
            tokens.extend(re.findall(r"\b[0-9a-fA-F]{10}\b", f.read()))
    ids = []
    seen = set()
    for tok in tokens:
        ep_id = tok.lower()
        if ep_id not in seen:
            seen.add(ep_id)
            ids.append(ep_id)
    return ids


def parse_rfc822_utc(raw: str | None) -> datetime.datetime | None:
    if not raw or not raw.strip():
        return None
    try:
        dt = email.utils.parsedate_to_datetime(raw.strip())
    except Exception:
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def extract_original_date_ymd(ep: dict) -> str:
    published = (ep.get("published") or "").strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}", published):
        return published[:10]
    dt = parse_rfc822_utc(ep.get("pub_date"))
    if dt is not None:
        return dt.strftime("%Y-%m-%d")
    return ""


def build_description(ep: dict) -> str:
    notes = (ep.get("notes") or "").strip()
    orig_ymd = extract_original_date_ymd(ep)
    if not orig_ymd:
        return notes
    prefix = f"原发布：{orig_ymd}"
    if not notes:
        return prefix
    if notes.startswith("原发布："):
        return notes
    return f"{prefix}\n\n{notes}"


def create_empty_rss_tree(lang: str) -> ET.ElementTree:
    meta = CHANNEL_DEFAULTS.get(lang, CHANNEL_DEFAULTS["en"])
    root = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(root, "channel")
    ET.SubElement(channel, "title").text = meta["title"]
    ET.SubElement(channel, "link").text = REPO_URL
    ET.SubElement(channel, "description").text = meta["description"]
    ET.SubElement(channel, "language").text = meta["language"]
    ET.SubElement(channel, f"{{{ITUNES_NS}}}author").text = "podcast-curator"
    return ET.ElementTree(root)


def create_item_element(ep: dict, pub_dt: datetime.datetime) -> ET.Element:
    item = ET.Element("item")

    show = (ep.get("show") or "").strip()
    title = (ep.get("title") or "").strip()
    full_title = f"{show} — {title}" if show and title else (title or show)

    title_elem = ET.SubElement(item, "title")
    title_elem.text = full_title

    guid_elem = ET.SubElement(item, "guid", {"isPermaLink": "false"})
    guid_elem.text = (ep.get("guid") or "").strip()

    enclosure_attrs = {
        "url": (ep.get("enclosure_url") or "").strip(),
        "type": (ep.get("enclosure_type") or "").strip() or "audio/mpeg",
        "length": str(ep.get("enclosure_length") or "").strip() or "0",
    }
    ET.SubElement(item, "enclosure", enclosure_attrs)

    pub_date_elem = ET.SubElement(item, "pubDate")
    pub_date_elem.text = email.utils.format_datetime(pub_dt)

    link_elem = ET.SubElement(item, "link")
    link_elem.text = (ep.get("link") or "").strip()

    desc_elem = ET.SubElement(item, "description")
    desc_elem.text = build_description(ep)

    feed_url = (ep.get("feed_url") or "").strip()
    if show or feed_url:
        source_attrs = {"url": feed_url} if feed_url else {}
        source_elem = ET.SubElement(item, "source", source_attrs)
        source_elem.text = show or feed_url

    duration = str(ep.get("duration") or "").strip()
    if duration:
        dur_elem = ET.SubElement(item, f"{{{ITUNES_NS}}}duration")
        dur_elem.text = duration

    for tr in ep.get("transcripts") or []:
        if not isinstance(tr, dict):
            continue
        url = (tr.get("url") or "").strip()
        if not url:
            continue
        tr_attrs = {"url": url}
        for attr in ("type", "language", "rel"):
            val = (tr.get(attr) or "").strip()
            if val:
                tr_attrs[attr] = val
        ET.SubElement(item, f"{{{PODCAST_NS}}}transcript", tr_attrs)

    return item


def write_episodes_to_rss(
    rss_path: str,
    episodes: list[dict],
    default_lang: str = "en",
    now: datetime.datetime | None = None,
) -> int:
    ET.register_namespace("itunes", ITUNES_NS)
    ET.register_namespace("podcast", PODCAST_NS)

    if os.path.exists(rss_path):
        tree = ET.parse(rss_path)
    else:
        tree = create_empty_rss_tree(default_lang)

    root = tree.getroot()
    channel = root.find("channel")
    if channel is None:
        print(f"Error: No <channel> found in '{rss_path}'", file=sys.stderr)
        sys.exit(1)

    existing_guids = set()
    max_existing_dt: datetime.datetime | None = None
    for item in channel.findall("item"):
        guid_elem = item.find("guid")
        if guid_elem is not None and guid_elem.text:
            existing_guids.add(guid_elem.text.strip())
        item_dt = parse_rfc822_utc(item.findtext("pubDate"))
        if item_dt is not None and (max_existing_dt is None or item_dt > max_existing_dt):
            max_existing_dt = item_dt

    # Preserve exact input (listening) order; skip duplicates already in feed
    episodes_to_add = []
    for ep in episodes:
        guid = (ep.get("guid") or "").strip()
        if not guid or guid in existing_guids:
            continue
        episodes_to_add.append(ep)
        existing_guids.add(guid)

    if not episodes_to_add:
        return 0

    # Base pubDate: current UTC publish time, strictly later than existing max pubDate
    if now is None:
        now_utc = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    elif now.tzinfo is None:
        now_utc = now.replace(tzinfo=datetime.timezone.utc, microsecond=0)
    else:
        now_utc = now.astimezone(datetime.timezone.utc).replace(microsecond=0)

    if max_existing_dt is not None and now_utc <= max_existing_dt:
        base_dt = max_existing_dt + datetime.timedelta(minutes=1)
    else:
        base_dt = now_utc

    # Assign monotonically increasing pubDate (+1 min per episode) in listening order:
    # first episode in batch gets earliest pubDate, last gets latest.
    stamped = [
        (ep, base_dt + datetime.timedelta(minutes=idx))
        for idx, ep in enumerate(episodes_to_add)
    ]

    # Update or add channel <lastBuildDate>
    lbd_dt = max(now_utc, stamped[-1][1])
    rfc822_date = email.utils.format_datetime(lbd_dt)
    lbd = channel.find("lastBuildDate")
    if lbd is not None:
        lbd.text = rfc822_date
    else:
        lbd = ET.Element("lastBuildDate")
        lbd.text = rfc822_date
        first_item_idx = None
        for idx, child in enumerate(list(channel)):
            if child.tag == "item":
                first_item_idx = idx
                break
        if first_item_idx is not None:
            channel.insert(first_item_idx, lbd)
        else:
            channel.append(lbd)

    # Insert items at the top of the item list, newest pubDate first,
    # keeping existing older items untouched below.
    first_item_idx = None
    for idx, child in enumerate(list(channel)):
        if child.tag == "item":
            first_item_idx = idx
            break

    for offset, (ep, pub_dt) in enumerate(reversed(stamped)):
        item_elem = create_item_element(ep, pub_dt)
        if first_item_idx is None:
            channel.append(item_elem)
        else:
            channel.insert(first_item_idx + offset, item_elem)

    for ep, pub_dt in stamped:
        show = (ep.get("show") or "").strip()
        title = (ep.get("title") or "").strip()
        print(f"Added to {rss_path}: [{email.utils.format_datetime(pub_dt)}] {show} — {title} ({ep['id']})")

    ET.indent(tree, space="  ")
    out_dir = os.path.dirname(rss_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(rss_path, "wb") as f:
        tree.write(f, encoding="utf-8", xml_declaration=True)
        f.write(b"\n")

    return len(episodes_to_add)


def main():
    parser = argparse.ArgumentParser(
        description="Publish curated episodes to language-specific RSS feeds (curated-en.xml / curated-ja.xml)"
    )
    parser.add_argument("--ids", nargs="+", help="Direct candidate episode IDs in desired listening order")
    parser.add_argument("--ids-file", help="Path to file containing candidate episode IDs in listening order")
    parser.add_argument("--body-file", help="Path to markdown issue body file")
    parser.add_argument(
        "--include-unchecked",
        action="store_true",
        help="With --body-file, include both unchecked (- [ ]) and checked (- [x]) episode IDs",
    )
    parser.add_argument("--candidates", default="candidates.json", help="Path to candidates.json")
    parser.add_argument("--sources", default="sources.yaml", help="Path to sources.yaml (fallback language map)")
    parser.add_argument("--rss-en", default="curated-en.xml", help="Path to English curated RSS feed")
    parser.add_argument("--rss-ja", default="curated-ja.xml", help="Path to Japanese curated RSS feed")
    parser.add_argument(
        "--rss",
        default=None,
        help="Optional single RSS path override (bypasses en/ja routing; primarily for custom tests)",
    )
    parser.add_argument(
        "--now",
        default=None,
        help="Optional ISO-8601 UTC timestamp override for deterministic testing",
    )
    args = parser.parse_args()

    now_override = None
    if args.now:
        now_override = datetime.datetime.fromisoformat(args.now.replace("Z", "+00:00"))

    selected_ids: list[str] = []
    if args.ids or args.ids_file:
        selected_ids.extend(parse_direct_ids(args.ids, args.ids_file))
    if args.body_file or (not args.ids and not args.ids_file):
        bodies = get_issue_bodies(args.body_file)
        for ep_id in parse_checked_ids(bodies, include_unchecked=args.include_unchecked):
            if ep_id not in selected_ids:
                selected_ids.append(ep_id)

    if not selected_ids:
        print("No episode IDs selected.")
        sys.exit(0)

    if not os.path.exists(args.candidates):
        print(f"Error: Candidates file '{args.candidates}' not found.", file=sys.stderr)
        sys.exit(1)

    with open(args.candidates, "r", encoding="utf-8") as f:
        candidates_data = json.load(f)
    candidates_by_id = {ep["id"]: ep for ep in candidates_data.get("episodes", []) if "id" in ep}
    source_langs = load_source_languages(args.sources)

    rss_by_lang = {
        "en": args.rss_en,
        "ja": args.rss_ja,
    }

    buckets: dict[tuple[str, str], list[dict]] = {}
    for ep_id in selected_ids:
        if ep_id not in candidates_by_id:
            print(f"Warning: Episode ID '{ep_id}' not found in {args.candidates}", file=sys.stderr)
            continue
        ep = candidates_by_id[ep_id]
        lang = normalize_language(ep.get("language")) or source_langs.get((ep.get("feed_url") or "").strip(), "")

        if args.rss:
            target_path = args.rss
            target_lang = lang or "en"
        else:
            if lang not in rss_by_lang:
                print(
                    f"Warning: Episode '{ep_id}' ({ep.get('show', '')}) has unsupported or missing language "
                    f"'{lang}'; skipped (expected one of {sorted(rss_by_lang)}).",
                    file=sys.stderr,
                )
                continue
            target_path = rss_by_lang[lang]
            target_lang = lang

        buckets.setdefault((target_path, target_lang), []).append(ep)

    total_added = 0
    for (target_path, target_lang), eps in buckets.items():
        total_added += write_episodes_to_rss(target_path, eps, default_lang=target_lang, now=now_override)

    if total_added == 0:
        print("No new episodes to add.")
    else:
        print(f"Total added: {total_added} episode(s).")


if __name__ == "__main__":
    main()
