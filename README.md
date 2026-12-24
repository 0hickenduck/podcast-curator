# podcast-curator

Curate podcast episodes into language-specific RSS feeds published via GitHub Pages.

## Feed URLs

- **English (`Curated · English`, `<language>en</language>`)**: https://0hickenduck.github.io/podcast-curator/curated-en.xml
- **日本語 (`Curated · 日本語`, `<language>ja</language>`)**: https://0hickenduck.github.io/podcast-curator/curated-ja.xml
- **Legacy combined feed (deprecated, kept empty for compatibility)**: https://0hickenduck.github.io/podcast-curator/curated.xml

Splitting feeds by `<channel><language>` allows downstream tools (such as `language-pipeline`) to route English and Japanese episodes accurately.

## Item Contract

Every `<item>` in `curated-en.xml` and `curated-ja.xml` follows these guarantees:
- **Unchanged identity & media fields**: Original `<guid>`, `<enclosure url="..." type="..." length="..."/>`, `<link>`, and `<itunes:duration>` are preserved verbatim.
- **Original show attribution**: RSS 2.0 `<source url="original_feed_url">Original Show Name</source>`.
- **Transcripts**: Original `<podcast:transcript .../>` elements are preserved when present in the publisher feed.
- **Auto-download compatible `<pubDate>`**: Newly published items receive a fresh UTC publish timestamp strictly later than the feed's existing maximum `<pubDate>`, stepping `+1 min` per item in listening order (series Part 1 earliest) so AntennaPod's `priorMostRecentDate` check automatically downloads archive picks and Date-ascending queues play series in order. The original release date is prepended to `<description>` as `原发布：YYYY-MM-DD`. Existing items in the feed are never modified.

## Archive Mining (`sources.yaml`)

Each feed in `sources.yaml` declares `title`, `url`, `language` (`en` / `ja`), and optional `targets` (list of episode title substrings). Any archive episode matching `targets` is included in `candidates.json` regardless of `--days` age and is protected from 180-day pruning.

## Workflow

1. **Direct publish (default)**: After `fetch_candidates.py`, selected episodes are written directly into `curated-en.xml` and `curated-ja.xml` via `--ids` in desired listening order and pushed to `main` together with `candidates.json`. No manual GitHub checkbox ticking is required.
2. **GitHub Issues (show notes, feedback & optional extra picks)**: Issues labelled `recommendation` record show notes and listening tips. Checking any unchecked `- [ ] \`<id>\` Show — Title` box still triggers `.github/workflows/sync_curated.yml` to append that episode to `curated-en.xml` or `curated-ja.xml`.

## Local Usage

Install requirements:
```bash
pip install pyyaml
```

1. Fetch candidate episodes (records `language`, `<podcast:transcript>`, and archive `targets` from `sources.yaml`):
```bash
python scripts/fetch_candidates.py
```

2. Directly publish selected candidate IDs in listening order into `curated-en.xml` / `curated-ja.xml`:
```bash
python scripts/sync_issue_to_rss.py --ids ep1_id ep2_id ep3_id
```

3. Or sync from a markdown issue body (checked only by default; add `--include-unchecked` to publish all listed items):
```bash
python scripts/sync_issue_to_rss.py --body-file path/to/issue_body.md
```

4. Run verification tests (uses isolated temporary directories; does not touch committed feeds):
```bash
python tests/test_verification.py
```
