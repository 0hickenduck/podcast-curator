import datetime
import email.utils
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
    <item>
      <title>#136 古いシリーズ回（その1）</title>
      <link>https://example.jp/ep136</link>
      <guid>fixture-ja-guid-136</guid>
      <pubDate>Tue, 21 Nov 2023 10:00:00 +0000</pubDate>
      <enclosure url="https://example.jp/audio/ja136.mp3" type="audio/mpeg" length="11111111" />
      <itunes:duration>00:23:28</itunes:duration>
      <description>シリーズ第1回。</description>
    </item>
    <item>
      <title>#137 古いシリーズ回（その2）</title>
      <link>https://example.jp/ep137</link>
      <guid>fixture-ja-guid-137</guid>
      <pubDate>Wed, 29 Nov 2023 10:00:00 +0000</pubDate>
      <enclosure url="https://example.jp/audio/ja137.mp3" type="audio/mpeg" length="11111112" />
      <itunes:duration>00:19:25</itunes:duration>
      <description>シリーズ第2回。</description>
    </item>
    <item>
      <title>#099 対象外の古い回</title>
      <link>https://example.jp/ep099</link>
      <guid>fixture-ja-guid-099</guid>
      <pubDate>Mon, 01 May 2023 10:00:00 +0000</pubDate>
      <enclosure url="https://example.jp/audio/ja099.mp3" type="audio/mpeg" length="9999999" />
      <itunes:duration>00:15:00</itunes:duration>
      <description>古いので対象外。</description>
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


def parse_dt(s: str) -> datetime.datetime:
    dt = email.utils.parsedate_to_datetime(s)
    return dt.astimezone(datetime.timezone.utc) if dt.tzinfo else dt.replace(tzinfo=datetime.timezone.utc)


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
                        {
                            "title": "Sample Podcast Show",
                            "url": en_uri,
                            "language": "en",
                            "targets": ["Ancient Episode"],
                        },
                        {
                            "title": "サンプル日本語ラジオ",
                            "url": ja_uri,
                            "language": "ja",
                            "targets": ["#136 古いシリーズ回", "#137 古いシリーズ回"],
                        },
                    ]
                },
                allow_unicode=True,
            ),
            encoding="utf-8",
        )

        candidates_path = tmp_dir / "candidates.json"
        rss_en_path = tmp_dir / "curated-en.xml"
        rss_ja_path = tmp_dir / "curated-ja.xml"

        # 1. Fetch bilingual feeds with per-feed archive targets
        print("--- 1. Testing fetch_candidates.py on en + ja fixtures with per-feed targets ---")
        run([
            sys.executable,
            FETCH_SCRIPT,
            "--sources", str(sources_path),
            "--out", str(candidates_path),
            "--days", "60",
        ])

        cands = json.loads(candidates_path.read_text(encoding="utf-8"))["episodes"]
        by_guid = {ep["guid"]: ep for ep in cands}
        assert "fixture-guid-ep1" in by_guid, "Missing en ep1"
        assert "fixture-guid-ep2" in by_guid, "Missing en ep2"
        assert "fixture-guid-ep3" in by_guid, "Targeted ancient EN episode should be fetched!"
        assert by_guid["fixture-guid-ep3"].get("targeted") is True
        assert "fixture-ja-guid-1" in by_guid, "Missing ja ep1"
        assert "fixture-ja-guid-136" in by_guid, "Targeted archive JA #136 should be fetched!"
        assert "fixture-ja-guid-137" in by_guid, "Targeted archive JA #137 should be fetched!"
        assert "fixture-ja-guid-099" not in by_guid, "Non-targeted ancient JA episode should be filtered"

        # Verify targeted old episode survives subsequent fetch even if removed from live targets (180-day pruning guard)
        sources_no_targets = tmp_dir / "sources_no_targets.yaml"
        sources_no_targets.write_text(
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
        run([
            sys.executable,
            FETCH_SCRIPT,
            "--sources", str(sources_no_targets),
            "--out", str(candidates_path),
            "--days", "60",
        ])
        kept_guids = {ep["guid"] for ep in json.loads(candidates_path.read_text(encoding="utf-8"))["episodes"]}
        assert "fixture-ja-guid-136" in kept_guids, "Targeted archive episode must survive 180-day pruning"
        assert "fixture-guid-ep3" in kept_guids, "Targeted EN archive episode must survive 180-day pruning"

        en_ep1 = by_guid["fixture-guid-ep1"]
        en_ep2 = by_guid["fixture-guid-ep2"]
        en_ep3 = by_guid["fixture-guid-ep3"]
        ja_ep1 = by_guid["fixture-ja-guid-1"]
        ja_136 = by_guid["fixture-ja-guid-136"]
        ja_137 = by_guid["fixture-ja-guid-137"]

        assert en_ep1["language"] == "en"
        assert ja_ep1["language"] == "ja"
        assert en_ep1.get("transcripts") == [
            {"url": "https://example.com/transcripts/ep1.vtt", "type": "text/vtt", "language": "en"}
        ]

        # 2. Seed rss_ja_path with an existing item and verify new batch pubDates > existing max & ordered +1 min
        print("--- 2. Testing pubDate > existing max, +1 min batch order, 原发布 prefix & untouched existing items ---")
        p_seed = run([
            sys.executable,
            SYNC_SCRIPT,
            "--ids", ja_ep1["id"],
            "--candidates", str(candidates_path),
            "--sources", str(sources_path),
            "--rss-en", str(rss_en_path),
            "--rss-ja", str(rss_ja_path),
            "--now", "2026-12-24T12:00:00Z",
        ])
        assert "Total added: 1 episode(s)." in p_seed.stdout
        seed_item = ET.parse(rss_ja_path).find(".//item")
        seed_pub_raw = seed_item.findtext("pubDate")
        seed_desc_raw = seed_item.findtext("description")
        seed_dt = parse_dt(seed_pub_raw)
        assert seed_dt == datetime.datetime(2026, 12, 24, 12, 0, 0, tzinfo=datetime.timezone.utc)
        assert seed_desc_raw.startswith("原发布：2026-12-01"), seed_desc_raw

        # Now add a 2-episode archive series (#136 then #137) with --now EARLIER than existing max
        # to verify clamping to existing_max + 1 min AND listening order (#136 < #137 by 1 min)
        p_series = run([
            sys.executable,
            SYNC_SCRIPT,
            "--ids", ja_136["id"], ja_137["id"],
            "--candidates", str(candidates_path),
            "--sources", str(sources_path),
            "--rss-en", str(rss_en_path),
            "--rss-ja", str(rss_ja_path),
            "--now", "2026-12-20T00:00:00Z",
        ])
        assert "Total added: 2 episode(s)." in p_series.stdout

        ja_items = ET.parse(rss_ja_path).findall(".//item")
        assert len(ja_items) == 3
        by_item_guid = {it.findtext("guid"): it for it in ja_items}

        # Existing item untouched!
        assert by_item_guid["fixture-ja-guid-1"].findtext("pubDate") == seed_pub_raw
        assert by_item_guid["fixture-ja-guid-1"].findtext("description") == seed_desc_raw

        dt_136 = parse_dt(by_item_guid["fixture-ja-guid-136"].findtext("pubDate"))
        dt_137 = parse_dt(by_item_guid["fixture-ja-guid-137"].findtext("pubDate"))
        assert dt_136 > seed_dt, f"Expected #136 pubDate {dt_136} > existing max {seed_dt}"
        assert dt_137 - dt_136 == datetime.timedelta(minutes=1), f"Expected +1 min step, got {dt_136} -> {dt_137}"
        assert by_item_guid["fixture-ja-guid-136"].findtext("description").startswith("原发布：2023-11-21")
        assert by_item_guid["fixture-ja-guid-137"].findtext("description").startswith("原发布：2023-11-29")

        # 3. Direct publish EN batch (archive ep3 then recent ep1) and verify fields + order
        print("--- 3. Testing EN direct publish fields, source, transcript, and listening order ---")
        p_en = run([
            sys.executable,
            SYNC_SCRIPT,
            "--ids", en_ep3["id"], en_ep1["id"],
            "--candidates", str(candidates_path),
            "--sources", str(sources_path),
            "--rss-en", str(rss_en_path),
            "--rss-ja", str(rss_ja_path),
            "--now", "2026-12-25T03:00:00Z",
        ])
        assert "Total added: 2 episode(s)." in p_en.stdout

        en_tree = ET.parse(rss_en_path)
        en_ch = en_tree.find("channel")
        assert en_ch.findtext("language") == "en"
        assert en_ch.findtext("title") == "Curated · English"
        en_items = {it.findtext("guid"): it for it in en_ch.findall("item")}
        assert len(en_items) == 2

        it_ep3 = en_items["fixture-guid-ep3"]
        it_ep1 = en_items["fixture-guid-ep1"]
        dt_ep3 = parse_dt(it_ep3.findtext("pubDate"))
        dt_ep1 = parse_dt(it_ep1.findtext("pubDate"))
        assert dt_ep3 == datetime.datetime(2026, 12, 25, 3, 0, 0, tzinfo=datetime.timezone.utc)
        assert dt_ep1 == datetime.datetime(2026, 12, 25, 3, 1, 0, tzinfo=datetime.timezone.utc)
        assert it_ep3.findtext("description").startswith("原发布：2024-01-01")
        assert it_ep1.findtext("description").startswith("原发布：2026-11-20")

        assert it_ep1.findtext("link") == "https://example.com/ep1"
        assert it_ep1.find("enclosure").get("url") == "https://example.com/audio/ep1.mp3"
        assert it_ep1.findtext("itunes:duration", namespaces=NS) == "42:15"
        src = it_ep1.find("source")
        assert src is not None and src.text == "Sample Podcast Show" and src.get("url") == en_uri
        trs = it_ep1.findall("podcast:transcript", NS)
        assert len(trs) == 1 and trs[0].get("url") == "https://example.com/transcripts/ep1.vtt"

        # 4. Idempotency check (re-running adds 0 duplicates and preserves existing pubDates)
        print("--- 4. Testing idempotency on re-run ---")
        p_idem = run([
            sys.executable,
            SYNC_SCRIPT,
            "--ids", en_ep3["id"], en_ep1["id"], ja_136["id"], ja_137["id"],
            "--candidates", str(candidates_path),
            "--sources", str(sources_path),
            "--rss-en", str(rss_en_path),
            "--rss-ja", str(rss_ja_path),
            "--now", "2026-12-26T00:00:00Z",
        ])
        assert "No new episodes to add." in p_idem.stdout, p_idem.stdout
        assert len(ET.parse(rss_en_path).findall(".//item")) == 2
        assert len(ET.parse(rss_ja_path).findall(".//item")) == 3
        en_items_after = {it.findtext("guid"): it for it in ET.parse(rss_en_path).findall(".//item")}
        assert parse_dt(en_items_after["fixture-guid-ep3"].findtext("pubDate")) == dt_ep3

        # 5. Issue body checkbox mode (and --include-unchecked)
        print("--- 5. Testing issue body checkbox sync & --include-unchecked ---")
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
            "--now", "2026-12-25T05:00:00Z",
        ])
        assert "Total added: 1 episode(s)." in p4.stdout, p4.stdout
        assert len(ET.parse(rss_en_path).findall(".//item")) == 3

        # 6. Fallback language detection from <channel><language> when omitted in sources.yaml
        print("--- 6. Testing <channel><language> fallback detection ---")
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

        # 7. Verify real repository feeds parse cleanly
        print("--- 7. Validating committed repo XML files ---")
        for fname, expected_lang in [("curated-en.xml", "en"), ("curated-ja.xml", "ja"), ("curated.xml", "en")]:
            fpath = REPO_ROOT / fname
            if fpath.exists():
                t = ET.parse(fpath)
                ch = t.find("channel")
                assert ch is not None and ch.findtext("language") == expected_lang, f"Bad channel in {fname}"

    print("ALL VERIFICATION TESTS PASSED!")


if __name__ == "__main__":
    main()
