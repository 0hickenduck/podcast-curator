import json
import pathlib
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import yaml

ITUNES_NS = "http://www.itunes.com/dtds/podcast-1.0.dtd"
PODCAST_NS = "https://podcastindex.org/namespace/1.0"
NS = {"itunes": ITUNES_NS, "podcast": PODCAST_NS}

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
FETCH_SCRIPT = str(REPO_ROOT / "scripts" / "fetch_candidates.py")
SYNC_SCRIPT = str(REPO_ROOT / "scripts" / "sync_issue_to_rss.py")
EN_FIXTURE = REPO_ROOT / "tests" / "fixtures" / "sample_feed.xml"

JA_FEED_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:podcast="https://podcastindex.org/namespace/1.0">
  <channel>
    <title>サンプル日本語ラジオ</title>
    <link>https://example.jp/podcast</link>
    <description>日本語テストフィード</description>
    <language>ja-JP</language>
    <item>
      <title>第1回 テスト対談</title>
      <link>https://example.jp/ep1</link>
      <guid>fixture-ja-guid-1</guid>
      <pubDate>Tue, 01 Dec 2026 10:00:00 +0000</pubDate>
      <enclosure url="https://example.jp/audio/ja1.mp3" type="audio/mpeg" length="22222222" />
      <itunes:duration>00:35:10</itunes:duration>
      <podcast:transcript url="https://example.jp/transcripts/ja1.srt" type="application/srt" language="ja" />
      <description>日本語のテストエピソードです。</description>
    </item>
  </channel>
</rss>
"""


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        print("CMD FAILED:", cmd)
        print("STDOUT:", proc.stdout)
        print("STDERR:", proc.stderr)
        sys.exit(proc.returncode)
    return proc


def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = pathlib.Path(tmp)
        ja_fixture = tmp_dir / "sample_feed_ja.xml"
        ja_fixture.write_text(JA_FEED_XML, encoding="utf-8")

        en_uri = EN_FIXTURE.resolve().as_uri()
        ja_uri = ja_fixture.resolve().as_uri()

        sources_path = tmp_dir / "sources.yaml"
        sources_path.write_text(
            yaml.safe_dump(
                {
                    "feeds": [
                        {"title": "Sample Podcast Show", "url": en_uri, "language": "en"},
                        {"title": "サンプル日本語ラジオ", "url": ja_uri, "language": "ja"},
                    ]
                },
                allow_unicode=True,
            ),
            encoding="utf-8",
        )

        candidates_path = tmp_dir / "candidates.json"
        rss_en_path = tmp_dir / "curated-en.xml"
        rss_ja_path = tmp_dir / "curated-ja.xml"

        # 1. Fetch bilingual fixture feeds
        print("--- 1. Testing fetch_candidates.py on en + ja fixtures ---")
        run([
            sys.executable,
            FETCH_SCRIPT,
            "--sources", str(sources_path),
            "--out", str(candidates_path),
            "--days", "365",
        ])

        cands = json.loads(candidates_path.read_text(encoding="utf-8"))["episodes"]
        by_guid = {ep["guid"]: ep for ep in cands}
        assert "fixture-guid-ep1" in by_guid, "Missing en ep1"
        assert "fixture-guid-ep2" in by_guid, "Missing en ep2"
        assert "fixture-ja-guid-1" in by_guid, "Missing ja ep1"
        assert "fixture-guid-ep3" not in by_guid, "Ancient ep3 should be filtered"

        en_ep1 = by_guid["fixture-guid-ep1"]
        en_ep2 = by_guid["fixture-guid-ep2"]
        ja_ep1 = by_guid["fixture-ja-guid-1"]

        assert en_ep1["language"] == "en", f"Expected en, got {en_ep1['language']}"
        assert ja_ep1["language"] == "ja", f"Expected ja, got {ja_ep1['language']}"
        assert en_ep1.get("transcripts") == [
            {"url": "https://example.com/transcripts/ep1.vtt", "type": "text/vtt", "language": "en"}
        ], f"Unexpected en transcripts: {en_ep1.get('transcripts')}"
        assert ja_ep1.get("transcripts") == [
            {"url": "https://example.jp/transcripts/ja1.srt", "type": "application/srt", "language": "ja"}
        ], f"Unexpected ja transcripts: {ja_ep1.get('transcripts')}"

        # 2. Direct publish by --ids (no manual checkboxes needed)
        print("--- 2. Testing direct publish via --ids to bilingual feeds ---")
        p1 = run([
            sys.executable,
            SYNC_SCRIPT,
            "--ids", en_ep1["id"], ja_ep1["id"],
            "--candidates", str(candidates_path),
            "--sources", str(sources_path),
            "--rss-en", str(rss_en_path),
            "--rss-ja", str(rss_ja_path),
        ])
        assert "Total added: 2 episode(s)." in p1.stdout, p1.stdout

        # Validate curated-en.xml
        en_tree = ET.parse(rss_en_path)
        en_ch = en_tree.find("channel")
        assert en_ch.findtext("language") == "en"
        assert en_ch.findtext("title") == "Curated · English"
        en_items = en_ch.findall("item")
        assert len(en_items) == 1
        item = en_items[0]
        assert item.findtext("guid") == "fixture-guid-ep1"
        assert item.findtext("link") == "https://example.com/ep1"
        assert item.find("enclosure").get("url") == "https://example.com/audio/ep1.mp3"
        assert item.findtext("itunes:duration", namespaces=NS) == "42:15"
        src = item.find("source")
        assert src is not None and src.text == "Sample Podcast Show" and src.get("url") == en_uri
        trs = item.findall("podcast:transcript", NS)
        assert len(trs) == 1
        assert trs[0].get("url") == "https://example.com/transcripts/ep1.vtt"
        assert trs[0].get("type") == "text/vtt"
        assert trs[0].get("language") == "en"

        # Validate curated-ja.xml
        ja_tree = ET.parse(rss_ja_path)
        ja_ch = ja_tree.find("channel")
        assert ja_ch.findtext("language") == "ja"
        assert ja_ch.findtext("title") == "Curated · 日本語"
        ja_items = ja_ch.findall("item")
        assert len(ja_items) == 1
        jitem = ja_items[0]
        assert jitem.findtext("guid") == "fixture-ja-guid-1"
        assert jitem.findtext("link") == "https://example.jp/ep1"
        assert jitem.find("enclosure").get("url") == "https://example.jp/audio/ja1.mp3"
        assert jitem.findtext("itunes:duration", namespaces=NS) == "00:35:10"
        jsrc = jitem.find("source")
        assert jsrc is not None and jsrc.text == "サンプル日本語ラジオ" and jsrc.get("url") == ja_uri
        jtrs = jitem.findall("podcast:transcript", NS)
        assert len(jtrs) == 1 and jtrs[0].get("url") == "https://example.jp/transcripts/ja1.srt"

        # 3. Idempotency check
        print("--- 3. Testing idempotency on re-run ---")
        p2 = run([
            sys.executable,
            SYNC_SCRIPT,
            "--ids", en_ep1["id"], ja_ep1["id"],
            "--candidates", str(candidates_path),
            "--sources", str(sources_path),
            "--rss-en", str(rss_en_path),
            "--rss-ja", str(rss_ja_path),
        ])
        assert "No new episodes to add." in p2.stdout, p2.stdout
        assert len(ET.parse(rss_en_path).findall(".//item")) == 1
        assert len(ET.parse(rss_ja_path).findall(".//item")) == 1

        # 4. Issue body checkbox mode (and --include-unchecked)
        print("--- 4. Testing issue body checkbox sync & --include-unchecked ---")
        body_path = tmp_dir / "issue.md"
        body_path.write_text(
            f"- [x] `{en_ep1['id']}` Sample Podcast Show — Recent Episode One\n"
            f"- [ ] `{en_ep2['id']}` Sample Podcast Show — Recent Episode Two\n",
            encoding="utf-8",
        )
        p3 = run([
            sys.executable,
            SYNC_SCRIPT,
            "--body-file", str(body_path),
            "--candidates", str(candidates_path),
            "--sources", str(sources_path),
            "--rss-en", str(rss_en_path),
            "--rss-ja", str(rss_ja_path),
        ])
        assert "No new episodes to add." in p3.stdout, p3.stdout

        p4 = run([
            sys.executable,
            SYNC_SCRIPT,
            "--body-file", str(body_path),
            "--include-unchecked",
            "--candidates", str(candidates_path),
            "--sources", str(sources_path),
            "--rss-en", str(rss_en_path),
            "--rss-ja", str(rss_ja_path),
        ])
        assert "Total added: 1 episode(s)." in p4.stdout, p4.stdout
        assert len(ET.parse(rss_en_path).findall(".//item")) == 2

        # 5. Fallback language detection from <channel><language> when omitted in sources.yaml
        print("--- 5. Testing <channel><language> fallback detection ---")
        sources_no_lang = tmp_dir / "sources_nolang.yaml"
        sources_no_lang.write_text(
            yaml.safe_dump({"feeds": [{"url": en_uri}, {"url": ja_uri}]}, allow_unicode=True),
            encoding="utf-8",
        )
        cands_nolang = tmp_dir / "cands_nolang.json"
        run([
            sys.executable,
            FETCH_SCRIPT,
            "--sources", str(sources_no_lang),
            "--out", str(cands_nolang),
            "--days", "365",
        ])
        nl_by_guid = {e["guid"]: e for e in json.loads(cands_nolang.read_text(encoding="utf-8"))["episodes"]}
        assert nl_by_guid["fixture-guid-ep1"]["language"] == "en"
        assert nl_by_guid["fixture-ja-guid-1"]["language"] == "ja"

        # 6. Verify real repository feeds parse cleanly
        print("--- 6. Validating committed repo XML files ---")
        for fname, expected_lang in [("curated-en.xml", "en"), ("curated-ja.xml", "ja"), ("curated.xml", "en")]:
            fpath = REPO_ROOT / fname
            if fpath.exists():
                t = ET.parse(fpath)
                ch = t.find("channel")
                assert ch is not None and ch.findtext("language") == expected_lang, f"Bad channel in {fname}"

    print("ALL VERIFICATION TESTS PASSED!")


if __name__ == "__main__":
    main()
