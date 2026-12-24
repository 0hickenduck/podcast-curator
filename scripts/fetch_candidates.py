#!/usr/bin/env python3
"""Fetch candidate podcast episodes from RSS feeds in sources.yaml, including curated classics."""

import argparse
import concurrent.futures
import datetime
import email.utils
import hashlib
import html
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
import yaml


# Curated high-value EconTalk archive targets (Title substring -> Category & rationale)
ECONTALK_CURATED_TARGETS = {
    "David Wolpe on The Death of Ivan Ilyich": "普世母题 · 托尔斯泰死之省思与生命虚掷",
    "A Mind-Blowing Way of Looking at Math": "经典长青 · 2025年度最高分/思考的直觉与心智",
    "What Is Capitalism": "经典长青 · 2025年度第1名/经济学最底层的制度与交换",
    "The Perfect Tuba": "生活意志 · 2025年度第4名/从极度沉沦到乐队与共同体秩序",
    "Shampoo, Property Rights, and Civilization": "机制核心 · 2025年度第3名/产权分母与制度演化",
    "What Modern Medicine Gets Wrong": "风险判断 · 2024年度第1名/过度医疗与真正的健康分母",
    "The Problems of Boys and Men in Today's America": "人生母题 · 2024年度第3名/男性在当代社会的发展脱嵌与自处",
    "Letter from Birmingham Jail": "长青思想 · 2024年度Top10/狱中来信与非暴力的深层代价",
    "Glenn Loury Tells All": "真切Stake · 2024年度Top10/经济学家的自白与不掩饰的瑕疵真实",
    "A User's Guide to Our Emotional Thermostat": "情绪心智 · 幸福感的恒温器基准线与适应机制",
    "Incentives Are for Losers": "机制核心 · 悬赏机制的失效与内在自驱力",
    "Do Less, Heal More: The Case for Medical Conservatism": "风险判断 · 医疗保守主义/不干预的智慧与分母思考",
    "The Self, the Crowd, and Social Contagion": "比较与欲望 · 勒内·吉拉尔欲望模仿理论与群体传染",
    "Peter Attia on Lifespan, Healthspan, and Outlive": "健康分母 · 2023年度Top5/长寿与生命质量的底层干预",
    "Vinay Prasad on Cancer Screening": "风险判断 · 2023年度Top5/癌症筛查的统计幻觉与生存率真相",
    "Lydia Dugdale on the Lost Art of Dying": "普世母题 · 2023年度Top10/告别的艺术与死亡照护",
    "Dwayne Betts on Beauty, Prison, and Redaction": "普世母题 · 2023年度Top10/高墙之内的美与人格重塑",
    "Agnes Callard on Meaning": "人生母题 · 人生探索的终极目的与大学教育",
    "Agnes Callard on Anger": "人生母题 · 愤怒的本质与地位排名的心理冲动",
    "Bryan Caplan on the Case Against Education": "机制核心 · 教育的信号传递假说与真实产出",
    "Nassim Nicholas Taleb on Rationality, Risk, and Skin in the Game": "经典长青 · 切身利害(Stake)与真实世界的风险不对称",
    "Sam Quinones on Heroin, the Opioid Epidemic, and Dreamland": "成瘾与社会 · 芬太尼危机与阿片类成瘾的社会解体",
    "Philip Tetlock on Superforecasting": "经典长青 · 信息源可靠度本身与超级预测校准",
    "Chris Arnade on Dignity": "经典长青 · 一线非虚构纪实与真实尊严",
    "Matthew Crawford on Why We Drive": "经典长青 · 具身行动、技艺与技术平台控制权",
    "Ben Sasse on Faith, Family, and Facing Death": "真切Stake · 胰腺癌晚期直面死亡与工作狂偶像崩塌",
    "The Status Game (with Will Storr)": "人生母题 · 地位游戏、比较评判与群体归属",
    "The Unseen Work: Stewart Brand on Maintenance and Civilization": "普世母题 · 维护工作与文明存续的隐形分母",
    "Coase, the Rules of the Game, and the Costs of Perfection": "机制核心 · 追求完美判罚的隐性代价与制度边界",
    "Let Me Be Forgotten (with Lowry Pressly)": "近期关心 · 全面记录时代的自发性与成长空间",
    "Leon Kass on the Wisdom of Rousseau": "人生母题 · 精读卢梭：技术、社交比较与自我感",
    "The Hidden Cause of the Industrial Revolution": "机制核心 · 工业革命的产权立法分母",
    "The Magic of Tokyo (with Joe McReynolds)": "机制核心 · 东京活力的低摩擦分区与小店生态",
    "Meritocracy, Exams, and the Knowledge That Matters": "机制核心 · 考试选拔与领域专有知识的边界",
    "Nature, Nurture, and Identical Twins (with David Bessis)": "实证分母 · 拆解同卵双胞胎研究的方法论漏洞",
    "The Death of Reading (with James Marriott)": "普世母题 · 深度阅读退场与信息时代的理性基础",
    "The Case for Sunshine (with Rowan Jacobsen)": "风险判断 · 日晒收益与皮肤癌恐惧的风险分母",
    "The Mattering Instinct (with Rebecca Newberger Goldstein)": "人生母题 · 渴望被当回事的本能与孤独极化",
    "Gerd Gigerenzer on How to Stay Smart in a Smart World": "经典长青 · 不确定性下的启发式直觉与智能系统边界",
    "Andy Matuschak on Books and Learning": "经典长青 · 传统非虚构阅读为何留不下记忆与主动检索",
    "Conversation, Interintellect, and Arcadia (with Anna Gat)": "近期关心 · 对话边界、沙龙结构与共读激活深度表达",
    "Michael Munger on Desires, Morality, and Self-Interest": "人生母题 · 二阶欲望、能否改写所欲与道德自利之辨",
    "Dwayne Betts on Ellison, Levi, and Human Suffering": "人生母题 · 极端处境中的尊严仪式与文学见证",
    "Steven Pinker on Common Knowledge": "普世母题 · 共同知识机制、社会协调与人际误读",
    "Adam Mastroianni on Peer Review and the Academic Kitchen": "机制核心 · 同行评议失灵与科学知识生产的分母",
    "Michael Munger on Obedience to the Unenforceable": "普世母题 · 法律之外的不成文规则与社会信任底盘",
    "Adam Mastroianni on Learning and Mostly Forgetting": "经典长青 · 遗忘常态下大脑真正留下的是什么",
    "Purpose, Pleasure, and Meaning in a World Without Work": "普世母题 · 后劳动时代的意义、努力与人类活动",
    "The Invisible Hierarchies that Rule Our World (with Toby Stuart)": "机制核心 · 隐形背书等级如何筛选注意力与机会",
    "The Power of Nuance: Lessons for Public Health (with Emily Oster)": "风险判断 · 公共卫生沟通中的复杂度与信任分母",
    "Minimalists and Hoarders (with Michael Easter)": "人生母题 · 极简与囤积背后共同的不确定性焦虑",
    "David Epstein on Mastery, Specialization, and Range": "经典长青 · 广度通才与过早专精的长期代价",
    "Leon Kass on Human Flourishing, Living Well, and Aristotle": "人生母题 · 亚里士多德视角下的良好生活与人的兴盛",
    "How Better Feedback Can Revolutionize Education (with Daisy Christodoulou)": "机制核心 · 有效反馈如何真正推动写作与能力进步",
    "Paul Bloom on Happiness, Suffering, and the Sweet Spot": "经典长青 · 主动承受的苦难为何是意义与满足的一部分",
    "Robert Sapolsky on Determinism, Free Will, and Responsibility": "经典长青 · 神经生物学决定论对自由意志与责任的极限拷问",
    "How to Walk the World (with Chris Arnade)": "近期关心 · 徒步观察城市日常、日本与社区纽带的一手纪实",
    "Michael Easter on Excess, Moderation, and the Scarcity Brain": "人生母题 · 稀缺循环机制与为何“够了”比“更多”难得多",
    "Dana Gioia on Poetry, Death and Mortality": "人生母题 · 诗歌如何安放难以直说的情绪与面对死亡",
    "Inside the Mysterious World of Credit Cards (with Patrick McKenzie)": "机制核心 · 信用卡清结算与返现补贴背后的真实运转逻辑",
    "Seiko, Swatch, and the Swiss Watch Industry (with Aled Maclean-Jones)": "机制核心 · 日本石英革命冲击下瑞士制表业如何重写价值定义",
    "The Past and Present of Privacy and Public Life (with Tiffany Jenkins)": "普世母题 · 隐私边界演变与既爱倾诉又怕监视的现代悖论",
    "Fixing Sick Cities (with Alain Bertaud)": "机制核心 · 单一住宅分区如何窒息城市活力与自发秩序",
    "How We Tamed Ourselves and Invented Good and Evil (with Hanno Sauer)": "普世母题 · 人类道德规范与善恶观念的演化分母",
    "The Economics of Scarcity and the UNC-Duke Basketball Game (with Michael Munger)": "机制核心 · 非价格配给下的排队、规则与稀缺经济学",
    "How Did America Build the Arsenal of Democracy? (with Brian Potter)": "经典长青 · 二战制造业奇迹背后的工程与产能组织分母",
    "Ian Leslie on Conflicted": "近期关心 · 建设性分歧为何是深度合作与思考的必要条件",
    "Monica Guzman on Curiosity and Conversation in Contentious Times": "近期关心 · 分裂时代里用好奇心穿透立场对立的对话方法",
    "Erik Hoel on Consciousness, Free Will, and the Limits of Science": "人生母题 · 主观体验与客观科学测量之间的意识鸿沟",
    "The Wonder of the Emergent Mind (with Gaurav Suri)": "经典长青 · 神经网络如何涌现出习惯、直觉与人类心智",
}

# Known user exclusions from Obsidian Vault (already listened / in active queue)
KNOWN_EXCLUSIONS = [
    "Addiction, Faith, and the Limits of Willpower",
    "Wild Problems",
    "In Defense of Intuition",
    "L.A. Paul on Vampires, Life Choices, and Transformation",
    "Kieran Setiya on Midlife",
    "Agnes Callard on Aspiration",
    "How Adam Smith Can Change Your Life",
    "Gary Greenberg on Depression, Addiction, and the Brain",
]


def strip_html(html_text: str) -> str:
    if not html_text:
        return ""
    cleaned = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html_text, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"<!--.*?-->", " ", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:1500]


def extract_notes(item: ET.Element) -> str:
    encoded = item.find("{http://purl.org/rss/1.0/modules/content/}encoded")
    if encoded is not None and encoded.text and encoded.text.strip():
        return strip_html(encoded.text)
    for child in item:
        if child.tag.endswith("encoded") and child.text and child.text.strip():
            return strip_html(child.text)

    desc = item.find("description")
    if desc is not None and desc.text and desc.text.strip():
        return strip_html(desc.text)

    summary = item.find("{http://www.itunes.com/dtds/podcast-1.0.dtd}summary")
    if summary is not None and summary.text and summary.text.strip():
        return strip_html(summary.text)
    for child in item:
        if child.tag.endswith("summary") and child.text and child.text.strip():
            return strip_html(child.text)

    return ""


ITUNES_NS = "http://www.itunes.com/dtds/podcast-1.0.dtd"
PODCAST_NS = "https://podcastindex.org/namespace/1.0"


def normalize_language(lang: str | None) -> str:
    if not lang:
        return ""
    cleaned = lang.strip().lower().replace("_", "-")
    if not cleaned:
        return ""
    return cleaned.split("-", 1)[0]


def extract_duration(item: ET.Element) -> str:
    dur = item.findtext(f"{{{ITUNES_NS}}}duration")
    if dur is not None and dur.strip():
        return dur.strip()
    for child in item:
        if child.tag.endswith("duration") and child.text and child.text.strip():
            return child.text.strip()
    return ""


def extract_transcripts(item: ET.Element) -> list[dict]:
    transcripts = []
    for child in item:
        if child.tag == f"{{{PODCAST_NS}}}transcript" or child.tag.endswith("}transcript"):
            url = (child.get("url") or "").strip()
            if not url:
                continue
            entry = {"url": url}
            for attr in ("type", "language", "rel"):
                val = (child.get(attr) or "").strip()
                if val:
                    entry[attr] = val
            transcripts.append(entry)
    return transcripts


def build_episode_dict(item: ET.Element, feed_url: str, show: str, language: str = "") -> dict | None:
    enclosure = item.find("enclosure")
    if enclosure is None:
        return None
    enclosure_url = (enclosure.get("url") or "").strip()
    if not enclosure_url:
        return None
    enclosure_type = (enclosure.get("type") or "").strip()
    enclosure_length = (enclosure.get("length") or "").strip()

    pub_date_raw = (item.findtext("pubDate") or "").strip()
    if not pub_date_raw:
        return None
    try:
        dt = email.utils.parsedate_to_datetime(pub_date_raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        else:
            dt = dt.astimezone(datetime.timezone.utc)
    except Exception:
        return None

    published = dt.isoformat()
    title = (item.findtext("title") or "").strip()
    link = (item.findtext("link") or "").strip()

    guid_elem = item.find("guid")
    guid = (guid_elem.text or "").strip() if (guid_elem is not None and guid_elem.text) else enclosure_url

    ep_id = hashlib.sha1(f"{guid}|{feed_url}".encode("utf-8")).hexdigest()[:10]
    duration = extract_duration(item)
    notes = extract_notes(item)
    transcripts = extract_transcripts(item)

    ep = {
        "id": ep_id,
        "show": show,
        "language": language,
        "feed_url": feed_url,
        "title": title,
        "pub_date": pub_date_raw,
        "published": published,
        "duration": duration,
        "notes": notes,
        "link": link,
        "guid": guid,
        "enclosure_url": enclosure_url,
        "enclosure_type": enclosure_type,
        "enclosure_length": enclosure_length,
    }
    if transcripts:
        ep["transcripts"] = transcripts
    return ep


def normalize_targets(raw_targets) -> list[tuple[str, str]]:
    """Normalize feed targets from sources.yaml into (substring, optional_tag) pairs."""
    out: list[tuple[str, str]] = []
    if not raw_targets:
        return out
    for entry in raw_targets:
        if isinstance(entry, str):
            sub = entry.strip()
            if sub:
                out.append((sub, ""))
        elif isinstance(entry, dict):
            sub = (entry.get("match") or entry.get("title") or "").strip()
            tag = (entry.get("tag") or entry.get("theme_tag") or "").strip()
            if sub:
                out.append((sub, tag))
    return out


def match_target(title: str, targets: list[tuple[str, str]]) -> tuple[bool, str]:
    tl = title.lower()
    for sub, tag in targets:
        if sub.lower() in tl:
            return True, tag
    return False, ""


def parse_feed_episodes(
    feed_url: str,
    show_override: str,
    content: bytes,
    days: int,
    per_feed: int,
    now: datetime.datetime,
    language_override: str = "",
    targets: list | None = None,
):
    root = ET.fromstring(content)
    channel = root.find("channel")
    if channel is None:
        channel = root if root.tag.endswith("channel") else root.find(".//channel")

    show = show_override
    if not show and channel is not None:
        show = (channel.findtext("title") or "").strip()
    if not show:
        show = ""

    language = normalize_language(language_override)
    if not language and channel is not None:
        language = normalize_language(channel.findtext("language"))

    items = channel.findall("item") if channel is not None else root.findall(".//item")
    cutoff = now - datetime.timedelta(days=days)
    recent_episodes = []
    classic_episodes = []
    seen_guids = set()

    is_econtalk = "econtalk" in show.lower() or "simplecast.com/wgl4xegl" in feed_url.lower()
    norm_targets = normalize_targets(targets)

    for item in items:
        title = (item.findtext("title") or "").strip()
        # Check if excluded
        if any(exc.lower() in title.lower() for exc in KNOWN_EXCLUSIONS):
            continue

        ep_data = build_episode_dict(item, feed_url, show, language=language)
        if not ep_data:
            continue

        guid = ep_data["guid"]
        if guid in seen_guids:
            continue

        dt = email.utils.parsedate_to_datetime(ep_data["pub_date"])
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        else:
            dt = dt.astimezone(datetime.timezone.utc)

        # Check explicit feed targets (works for any feed) and EconTalk classic targets
        hit_target, target_tag = match_target(title, norm_targets)
        matched_econtalk_theme = None
        if is_econtalk:
            for target_title, theme_tag in ECONTALK_CURATED_TARGETS.items():
                if target_title.lower() in title.lower():
                    matched_econtalk_theme = theme_tag
                    break

        if hit_target:
            ep_data["targeted"] = True
            if target_tag:
                ep_data["theme_tag"] = target_tag
        if matched_econtalk_theme:
            ep_data["targeted"] = True
            ep_data["theme_tag"] = matched_econtalk_theme

        # 1. Check if matches recent cutoff
        if dt >= cutoff:
            recent_episodes.append(ep_data)
            seen_guids.add(guid)
            continue

        # 2. Keep archive episodes matched by feed targets or EconTalk curated classics
        if hit_target or matched_econtalk_theme:
            classic_episodes.append(ep_data)
            seen_guids.add(guid)

    recent_episodes.sort(key=lambda x: x["published"], reverse=True)
    selected_recent = recent_episodes[:per_feed]

    # Combine selected recent with targeted/curated archive classics (dedup by guid)
    combined = list(selected_recent)
    recent_guids = {ep["guid"] for ep in selected_recent}
    for ep in classic_episodes:
        if ep["guid"] not in recent_guids:
            combined.append(ep)
    # Also ensure any recent episode that exceeded per_feed but matched a target is kept
    for ep in recent_episodes[per_feed:]:
        if (ep.get("targeted") or ep.get("theme_tag")) and ep["guid"] not in recent_guids:
            combined.append(ep)
            recent_guids.add(ep["guid"])

    combined.sort(key=lambda x: x["published"], reverse=True)
    return show, combined


def main():
    parser = argparse.ArgumentParser(description="Fetch candidate podcast episodes.")
    parser.add_argument("--sources", default="sources.yaml", help="Path to sources YAML file")
    parser.add_argument("--out", default="candidates.json", help="Path to output JSON file")
    parser.add_argument("--days", type=int, default=60, help="Max age in days for fetched recent episodes (default 60)")
    parser.add_argument("--per-feed", type=int, default=20, help="Max recent episodes per feed (default 20)")
    args = parser.parse_args()

    feeds = []
    if os.path.exists(args.sources):
        with open(args.sources, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
            feeds = data.get("feeds") or []

    now = datetime.datetime.now(datetime.timezone.utc)
    all_new_episodes = []
    feed_lang_map = {}

    parsed_feed_entries = []
    for feed_entry in feeds:
        if isinstance(feed_entry, dict):
            feed_url = (feed_entry.get("url") or "").strip()
            show_title = (feed_entry.get("title") or "").strip()
            feed_lang = normalize_language(feed_entry.get("language", ""))
            feed_targets = feed_entry.get("targets") or []
        elif isinstance(feed_entry, str):
            feed_url = feed_entry.strip()
            show_title = ""
            feed_lang = ""
            feed_targets = []
        else:
            continue

        if not feed_url:
            continue
        if feed_lang:
            feed_lang_map[feed_url] = feed_lang
        parsed_feed_entries.append((feed_url, show_title, feed_lang, feed_targets))

    def _fetch_one(spec):
        feed_url, show_title, feed_lang, feed_targets = spec
        try:
            req = urllib.request.Request(
                feed_url,
                headers={"User-Agent": "podcast-curator/1.0"}
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                content = resp.read()
            show, episodes = parse_feed_episodes(
                feed_url,
                show_title,
                content,
                args.days,
                args.per_feed,
                now,
                language_override=feed_lang,
                targets=feed_targets,
            )
            return feed_url, show, feed_lang, episodes, None
        except Exception as e:
            return feed_url, show_title, feed_lang, [], e

    max_workers = max(1, min(12, len(parsed_feed_entries)))
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        results = list(pool.map(_fetch_one, parsed_feed_entries))

    for feed_url, show, feed_lang, episodes, err in results:
        if err is not None:
            print(f"Warning: Failed to fetch feed '{feed_url}': {err}", file=sys.stderr)
            continue
        if episodes and not feed_lang and episodes[0].get("language"):
            feed_lang_map[feed_url] = episodes[0]["language"]
        print(f"{show or feed_url}: {len(episodes)} episode(s)")
        all_new_episodes.extend(episodes)

    print(f"Total candidate episodes fetched: {len(all_new_episodes)}")

    # Merge with existing candidates.json
    existing_episodes = []
    if os.path.exists(args.out):
        try:
            with open(args.out, "r", encoding="utf-8") as f:
                existing_data = json.load(f)
                existing_episodes = existing_data.get("episodes", [])
        except Exception as e:
            print(f"Warning: Failed to read existing candidates file '{args.out}': {e}", file=sys.stderr)

    new_ids = {ep["id"] for ep in all_new_episodes}
    cutoff_180 = now - datetime.timedelta(days=180)

    kept_old = []
    for ep in existing_episodes:
        if ep.get("id") in new_ids:
            continue
        ep_copy = dict(ep)
        if not ep_copy.get("language"):
            inferred = feed_lang_map.get(ep_copy.get("feed_url", ""))
            if inferred:
                ep_copy["language"] = inferred
        # Preserve targeted / curated archive episodes even if older than 180 days
        if ep_copy.get("theme_tag") or ep_copy.get("targeted"):
            kept_old.append(ep_copy)
            continue
        pub_iso = ep_copy.get("published", "")
        if pub_iso:
            try:
                pub_dt = datetime.datetime.fromisoformat(pub_iso)
                if pub_dt.tzinfo is None:
                    pub_dt = pub_dt.replace(tzinfo=datetime.timezone.utc)
                if pub_dt < cutoff_180:
                    continue
            except Exception:
                pass
        kept_old.append(ep_copy)

    merged = all_new_episodes + kept_old
    merged.sort(key=lambda x: (x.get("published", ""), x.get("id", "")), reverse=True)

    def _signature(eps: list[dict]) -> list[tuple]:
        return [
            (ep.get("id"), ep.get("language") or "", bool(ep.get("targeted")), ep.get("transcripts") or [])
            for ep in eps
        ]

    if os.path.exists(args.out) and _signature(existing_episodes) == _signature(merged):
        print("No changes in candidate episodes; candidates.json remains unchanged.")
        return

    out_dir = os.path.dirname(args.out)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    tmp_path = args.out + ".tmp"
    output_data = {
        "generated": now.isoformat(),
        "episodes": merged,
    }
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(output_data, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp_path, args.out)
    print(f"Successfully saved {len(merged)} episodes to {args.out}")


if __name__ == "__main__":
    main()
