# podcast-curator

Curate podcast episodes into language-specific RSS feeds published via GitHub Pages.

## Feed URLs

- **English (`Curated · English`, `<language>en</language>`)**: https://0hickenduck.github.io/podcast-curator/curated-en.xml
- **日本語 (`Curated · 日本語`, `<language>ja</language>`)**: https://0hickenduck.github.io/podcast-curator/curated-ja.xml
- **Legacy combined feed (deprecated, kept empty for compatibility)**: https://0hickenduck.github.io/podcast-curator/curated.xml

Splitting feeds by `<channel><language>` allows downstream tools (such as `language-pipeline`) to route English and Japanese episodes accurately.

## Item Contract

Every `<item>` in `curated-en.xml` and `curated-ja.xml` preserves:
- Original `<guid>`, `<enclosure url="..." type="..." length="..."/>`, `<link>`, `<pubDate>`, and `<itunes:duration>`
- RSS 2.0 `<source url="original_feed_url">Original Show Name</source>` for preserving the source show name
- Original `<podcast:transcript .../>` elements when present in the publisher feed

## Workflow

1. **Direct publish (default)**: After `fetch_candidates.py`, selected episodes are written directly into `curated-en.xml` and `curated-ja.xml` via `--ids` (or `--body-file ... --include-unchecked`) and pushed to `main` together with `candidates.json`. No manual GitHub checkbox ticking is required.
2. **GitHub Issues (show notes, feedback & optional extra picks)**: Issues labelled `recommendation` record show notes, listening tips, and feedback. Checking any unchecked `- [ ] \`<id>\` Show — Title` box still triggers `.github/workflows/sync_curated.yml` to append that episode to `curated-en.xml` or `curated-ja.xml`.

## Local Usage

Install requirements:
```bash
pip install pyyaml
```

1. Fetch candidate episodes (records `language` from `sources.yaml` or `<channel><language>`, plus `<podcast:transcript>`):
```bash
python scripts/fetch_candidates.py
```

2. Directly publish selected candidate IDs into `curated-en.xml` / `curated-ja.xml`:
```bash
python scripts/sync_issue_to_rss.py --ids c743adbe98 bd74f11acf
```

3. Or sync from a markdown issue body (checked only by default; add `--include-unchecked` to publish all listed items):
```bash
python scripts/sync_issue_to_rss.py --body-file path/to/issue_body.md
```

4. Run verification tests (uses isolated temporary directories; does not touch committed feeds):
```bash
python tests/test_verification.py
```
