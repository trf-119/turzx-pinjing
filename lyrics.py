"""网易云音乐同步歌词。

Windows 媒体会话只提供歌曲名、歌手、时长和播放进度。歌词按需通过网易云
官方接口匹配并缓存；官方目录因地区/版权缺少条目时，才回退到开放 LRC 源。
全程只发送正在播放的歌曲文字信息，不读取账号、Cookie 或客户端私有数据。
"""
import bisect
import difflib
import hashlib
import html
import io
import json
import os
import re
import threading
import time
import unicodedata
import urllib.parse
import urllib.request

import cover_match
from PIL import Image

USER_AGENT = "TURZX-Pinjing/1.0.0 (lyrics display; author Niku)"
_STAMP = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
CACHE_VERSION = 7  # v7：用当前客户端封面识别同名歌曲的正确版本
_CREDIT_ROLES = ("作词", "作曲", "编曲", "制作", "监制", "混音", "母带", "录音", "和声", "吉他", "贝斯",
                 "键盘", "演唱", "原唱", "出品", "发行", "版权", "企划", "策划", "统筹", "营销", "封面",
                 "词", "曲", "鼓组", "编写", "编程", "工程", "后期", "OP", "SP", "ISRC")


def _norm(value):
    return "".join(ch.lower() for ch in unicodedata.normalize("NFKC", str(value or "")) if ch.isalnum())


_SIMPLIFIER = None


def _to_simplified(text):
    """用 OpenCC 词语级词库把繁体歌词统一转为简体；外文与符号保持原样。"""
    global _SIMPLIFIER
    try:
        if _SIMPLIFIER is None:
            import opencc
            _SIMPLIFIER = opencc.OpenCC("t2s")
        return _SIMPLIFIER.convert(text)
    except Exception:
        return text


def _clean_text(value):
    """清理歌词接口常见的 HTML 实体、损坏控制符与 UTF-8 被误解码的乱码。"""
    text = html.unescape(str(value or "")).replace("\ufeff", "").replace("\x00", "")
    markers = ("Ã", "Â", "â€", "ðŸ", "ï¿½", "ã€", "æ—", "æœ", "çš", "èª", "éŸ", "å¤", "ä¸", "äº", "ã‚", "ãƒ")
    def garble_score(value):
        return sum(1 for ch in value if 0x80 <= ord(ch) <= 0x36F or any(ch == token[0] for token in markers))

    suspicious = garble_score(text) >= 2 or any(token in text for token in markers)
    if suspicious:
        for encoding in ("latin1", "cp1252", "gb18030", "big5"):
            try:
                repaired = text.encode(encoding).decode("utf8")
            except (UnicodeEncodeError, UnicodeDecodeError):
                continue
            if repaired != text and garble_score(repaired) < garble_score(text):
                text = repaired
                break
    text = "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch) != "Cc")
    return _to_simplified(text)


def _artists(value):
    parts = re.split(r"[/、,&，;；]+|\s+-\s+", str(value or ""))
    return [_norm(x) for x in parts if _norm(x)]


def _artist_match(wanted, candidates):
    wanted = _artists(wanted)
    candidates = [_norm(x) for x in candidates if _norm(x)]
    return any(a == b or (min(len(a), len(b)) >= 3 and (a in b or b in a)) for a in wanted for b in candidates)


def _candidate_score(title, artist, duration, candidate_title, candidate_artists, candidate_duration):
    title_w, title_c = _norm(title), _norm(candidate_title)
    if not title_w or not title_c or not _artist_match(artist, candidate_artists):
        return -10**6
    score = 120 if title_w == title_c else (28 if title_w in title_c else -160)
    score += 80
    wanted_words = _norm(title)
    blocked = ("live", "现场", "伴奏", "钢琴", "吉他", "翻唱", "cover", "remix", "dj", "纯音乐", "伴唱")
    score -= sum(55 for word in blocked if word in title_c and word not in wanted_words)
    try:
        cd = float(candidate_duration or 0)
        if cd > 200000:  # 网易云返回毫秒
            cd /= 1000.0
    except (TypeError, ValueError):
        cd = 0.0
    wanted_duration = float(duration or 0)
    if wanted_duration > 0 and cd > 0:
        diff = abs(cd - wanted_duration)
        score += 70 if diff <= 2.5 else 45 if diff <= 5 else 18 if diff <= 15 else -min(120, diff)
    return score


def _request_json(url, timeout=6.0, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8", "replace"))


def _download_artwork(url, timeout=6.0):
    if not url:
        return b""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Referer": "https://music.163.com/"})
        with urllib.request.urlopen(req, timeout=timeout) as response:
            data = response.read(6 * 1024 * 1024 + 1)
        return data if data and len(data) <= 6 * 1024 * 1024 else b""
    except Exception:
        return b""


def _artwork_signatures(data):
    if not data:
        return ()
    try:
        return cover_match.from_artwork_variants(Image.open(io.BytesIO(data)).convert("RGB"))
    except Exception:
        return ()


def parse_lrc(text, offset_seconds=0.0):
    """把 LRC 转为按时间排序的 [(秒, 歌词)]，支持一行多时间标签与 [offset:] 。"""
    rows = []
    offset = float(offset_seconds or 0.0)
    for raw in str(text or "").splitlines():
        if raw.startswith("[offset:"):
            try:
                offset += float(raw.split(":", 1)[1].rstrip("]")) / 1000.0
            except ValueError:
                pass
            continue
        matches = list(_STAMP.finditer(raw))
        if not matches:
            continue
        lyric = _clean_text(_STAMP.sub("", raw)).strip()
        head = re.split(r"[:：]", lyric, maxsplit=1)[0].strip().lower()
        if not lyric or (re.search(r"[:：]", lyric) and len(head) <= 24 and any(role.lower() in head for role in _CREDIT_ROLES)):
            continue
        for match in matches:
            minutes, seconds, fraction = match.groups()
            frac = float("0." + fraction) if fraction else 0.0
            rows.append((max(0.0, int(minutes) * 60 + int(seconds) + frac + offset), lyric))
    rows.sort(key=lambda item: item[0])
    merged = []
    for timestamp, lyric in rows:
        if merged and abs(merged[-1][0] - timestamp) < .02 and merged[-1][1] != lyric:
            merged[-1] = (merged[-1][0], merged[-1][1] + " / " + lyric)
        elif not merged or abs(merged[-1][0] - timestamp) >= .02:
            merged.append((timestamp, lyric))
    return merged


_YRC_LINE = re.compile(r"^\[(\d+),(\d+)\]")
_YRC_CHAR = re.compile(r"\((\d+),(\d+),\d+\)([^\(]*)")


def _parse_yrc(text):
    """解析网易云逐字歌词：[(整行开始ms, 时长ms, 纯文本, [(字,开始ms,时长ms)])]。"""
    parsed = []
    for raw in str(text or "").splitlines():
        match = _YRC_LINE.match(raw)
        if not match:
            continue
        chars = []
        for item in _YRC_CHAR.finditer(raw[match.end():]):
            start, duration, token = int(item.group(1)), int(item.group(2)), item.group(3)
            token = _clean_text(token.strip("\r\n"))
            if not token:
                continue
            # 少数英文返回整词一个时间块；把块内时长均分到每个字符，保持逐字推进。
            step = duration / len(token)
            for j, ch in enumerate(token):
                chars.append((ch, start + step * j, step))
        if chars:
            parsed.append((int(match.group(1)), int(match.group(2)), "".join(x[0] for x in chars), chars))
    return parsed


def _align_yrc_line(target, chars):
    out, cursor = [], 0
    for ch in target:
        if ch.isspace():
            out.append([ch, None, None])
            continue
        key = _norm(ch)
        while cursor < len(chars):
            got = _norm(chars[cursor][0]) if key else chars[cursor][0]
            if got == (key if key else ch):
                break
            cursor += 1
        if cursor < len(chars):
            _, start, duration = chars[cursor]
            out.append([ch, start / 1000.0, duration / 1000.0])
            cursor += 1
        else:
            out.append([ch, None, None])
    return out


def _local_word_timings(lines):
    """读取正在运行的官方网易云客户端刚缓存的 YRC 逐字时间轴；仅本地只读。"""
    base = os.path.join(os.environ.get("LOCALAPPDATA", ""), "NetEase", "CloudMusic", "Temp")
    if not os.path.isdir(base):
        return [], []
    target = [_norm(text) for _, text in lines]
    if not target:
        return [], []
    try:
        files = [os.path.join(base, x) for x in os.listdir(base) if not x.startswith("index.dat")]
        files = sorted((p for p in files if os.path.isfile(p) and os.path.getsize(p) < 2_000_000), key=os.path.getmtime, reverse=True)[:50]
    except OSError:
        return [], []
    best, best_starts, best_score = [], [], 0
    for path in files:
        try:
            with open(path, "rb") as f:
                head = f.read(24)
                if not head.startswith(b'{"code":200'):
                    continue
                data = json.loads((head + f.read()).decode("utf-8", "replace"))
            yrc = (data.get("yrc") or {}).get("lyric") or ""
            parsed = _parse_yrc(yrc)
            if len(parsed) < 2:
                continue
            candidate = [_norm(row[2]) for row in parsed]
            matcher = difflib.SequenceMatcher(None, target, candidate, autojunk=False)
            score, aligned, starts = 0, [None] * len(lines), [None] * len(lines)
            for block in matcher.get_matching_blocks():
                score += block.size
                for k in range(block.size):
                    li, ci = block.a + k, block.b + k
                    aligned[li] = _align_yrc_line(lines[li][1], parsed[ci][3])
                    starts[li] = parsed[ci][0] / 1000.0
            if score > best_score:
                best, best_starts, best_score = aligned, starts, score
            if score == len(lines):
                break
        except Exception:
            continue
    return (best, best_starts) if best_score >= max(2, int(len(lines) * .35)) else ([], [])


def _align_translation(lines, translated):
    if not translated:
        return [""] * len(lines)
    out = []
    for timestamp, _ in lines:
        nearest = min(translated, key=lambda item: abs(item[0] - timestamp))
        out.append(nearest[1] if abs(nearest[0] - timestamp) <= .6 else "")
    return out


def _netease(title, artist, duration, cover_signature=None):
    query = urllib.parse.urlencode({"s": f"{title} {artist}".strip(), "type": 1, "offset": 0, "total": "true", "limit": 12})
    songs = []
    # 网页版 /search/get/web 在连续切歌时可能返回 405 频率限制；公开的 cloudsearch
    # 与普通 search 返回同一批官方条目，依次回退可避免临时退到缺少封面/翻译的歌词源。
    for endpoint in ("api/cloudsearch/pc", "api/search/get", "api/search/get/web", "api/v1/search/get"):
        try:
            data = _request_json("https://music.163.com/" + endpoint + "?" + query,
                                 headers={"Referer": "https://music.163.com/"})
            songs = (data.get("result") or {}).get("songs") or []
            if songs:
                break
        except Exception:
            continue
    ranked = []
    for song in songs:
        artists = song.get("artists") or song.get("ar") or []
        names = [str(x.get("name") or "") for x in artists]
        song_duration = song.get("duration") or song.get("dt") or 0
        score = _candidate_score(title, artist, duration, song.get("name"), names, song_duration)
        if score > 0:
            try:
                seconds = float(song_duration or 0) / 1000.0
            except (TypeError, ValueError):
                seconds = 0.0
            ranked.append((score, int(song["id"]), seconds))
    # 同分时保留网易云搜索相关度顺序，不再偏爱高 ID；随后用客户端当前显示的封面
    # 校准同名版本（原版、精选集、现场版、重制版可能拥有完全不同的歌词时间轴）。
    ranked.sort(key=lambda item: item[0], reverse=True)
    ranked = ranked[:10]
    if not ranked:
        return None
    details = {}
    try:
        detail = _request_json("https://music.163.com/api/song/detail?ids=[%s]" % ",".join(str(x[1]) for x in ranked),
                               headers={"Referer": "https://music.163.com/"})
        details = {int(song["id"]): song for song in detail.get("songs") or [] if song.get("id")}
    except Exception:
        pass

    # 先取搜索第一项的封面；实测与原图强相关时无需再下其它候选。匹配弱时才扩展到
    # 其它版本。只下载公开专辑小图，不保存窗口截图；候选缩略图随匹配结果缓存。
    visual = {}
    if cover_signature:
        for index, (_score, song_id, _seconds) in enumerate(ranked):
            album = (details.get(song_id) or {}).get("album") or {}
            art_url = str(album.get("picUrl") or "")
            if art_url and "?" not in art_url:
                art_url += "?param=240y240"
            art_data = _download_artwork(art_url, timeout=4.0)
            similarity = max((cover_match.similarity(cover_signature, candidate)
                              for candidate in _artwork_signatures(art_data)), default=-1.0)
            if art_data:
                visual[song_id] = (similarity, art_data, art_url)
            # 搜索首项本身就是官方最相关版本；封面只有中等相关也足以确认。若首项
            # 不像当前封面，则只接受很强的后续候选，避免形状简单的封面误撞。
            if (index == 0 and similarity >= .30) or similarity >= .48:
                break
    ordered = list(ranked)
    if visual:
        best_id, best = max(visual.items(), key=lambda pair: pair[1][0])
        top_id = ranked[0][1]
        top_similarity = visual.get(top_id, (-1.0, b"", ""))[0]
        if best_id != top_id and best[0] >= .30 and best[0] >= top_similarity + .08:
            rest = sorted(((sid, hit) for sid, hit in visual.items() if sid != best_id and hit[0] >= .12),
                          key=lambda pair: pair[1][0], reverse=True)
            rest_ids = {sid for sid, _ in rest}
            rest_rows = {row[1]: row for row in ranked}
            # 先试与屏幕封面最一致的版本；若该版本暂无歌词，再试其他相关候选。
            ordered = [next(row for row in ranked if row[1] == best_id)] + [rest_rows[sid] for sid, _ in rest]
            ordered += [row for row in ranked if row[1] != best_id and row[1] not in rest_ids]

    for _, song_id, seconds in ordered:
        try:
            data = _request_json("https://music.163.com/api/song/lyric?id=%d&lv=1&kv=1&tv=-1" % song_id,
                                 headers={"Referer": "https://music.163.com/"})
            lrc = (data.get("lrc") or {}).get("lyric") or ""
            lines = parse_lrc(lrc)
            if lines:
                translated = parse_lrc((data.get("tlyric") or {}).get("lyric") or "")
                info = details.get(song_id) or {}
                album = info.get("album") or {}
                artwork_url = str(album.get("picUrl") or "")
                artwork_data = visual.get(song_id, (0, b"", ""))[1]
                try:
                    exact_seconds = float(info.get("duration") or seconds * 1000.0) / 1000.0
                except (TypeError, ValueError):
                    exact_seconds = float(seconds or 0.0)
                word_timings, word_starts = _local_word_timings(lines)
                return {"lines": lines, "translations": _align_translation(lines, translated), "source": "网易云音乐",
                        "duration": exact_seconds, "artwork_url": artwork_url, "_artwork_data": artwork_data,
                        "album": str(album.get("name") or ""), "track_id": song_id,
                        "visual_match": bool(visual.get(song_id, (0, b"", ""))[0] >= .20),
                        "word_timings": word_timings, "word_line_starts": word_starts}
        except Exception:
            continue
    return None


def _lrclib(title, artist, duration):
    params = urllib.parse.urlencode({"track_name": title, "artist_name": artist})
    rows = _request_json("https://lrclib.net/api/search?" + params)
    ranked = []
    for row in rows if isinstance(rows, list) else []:
        score = _candidate_score(title, artist, duration, row.get("trackName"), [row.get("artistName") or ""], row.get("duration"))
        if score > 0 and (row.get("syncedLyrics") or ""):
            ranked.append((score, row))
    if not ranked:
        return None
    row = max(ranked, key=lambda pair: pair[0])[1]
    lines = parse_lrc(row.get("syncedLyrics") or "")
    if not lines and row.get("instrumental"):
        lines = [(0.0, "纯音乐，请欣赏")]
    if not lines:
        return None
    return {"lines": lines, "translations": [""] * len(lines), "source": "LRCLIB 开放歌词",
            "duration": float(row.get("duration") or 0.0), "artwork_url": "", "word_timings": [], "word_line_starts": []}


def fetch_lyrics(title, artist="", duration=0.0, cover_signature=None):
    """联网获取同步歌词；先查网易云官方接口，无可靠匹配时才回退开放源。"""
    title, artist = str(title or "").strip(), str(artist or "").strip()
    if not title:
        return None
    try:
        found = _netease(title, artist, duration, cover_signature)
        if found:
            return found
    except Exception:
        pass
    try:
        return _lrclib(title, artist, duration)
    except Exception:
        return None


class LyricsService:
    """单线程按需抓取并缓存；播放主循环只做加锁快照，不等待网络。"""

    def __init__(self, cache_dir=""):
        self.cache_dir = cache_dir
        self._lock = threading.RLock()
        self._changed = threading.Condition(self._lock)
        self._desired = None
        self._loaded = None
        self._requests = {}
        self._failed_until = {}
        self._lines, self._times, self._translations, self._source, self._duration = [], [], [], "", 0.0
        self._artwork, self._album, self._track_id, self._visual_match = "", "", 0, False
        self._visual_retries = 0
        self._retry_visual_after = 0.0
        self._refresh = False
        self._verified_key = None
        self._word_lines = []
        self._word_starts = []
        self._stopped = False
        threading.Thread(target=self._loop, name="lyrics-fetch", daemon=True).start()

    @staticmethod
    def _key(title, artist, duration):
        # 首帧通常还没有真实时长；若把时长放进键，刚解析出时长就会无谓地重新抓一遍。
        # 同名版本由实际显示封面识别，而非靠一个可能错误的总时长猜测。
        return (_norm(title), _norm(artist))

    def _cache_path(self, key):
        if not self.cache_dir:
            return ""
        digest = hashlib.sha1((f"v{CACHE_VERSION}|" + "|".join(map(str, key))).encode("utf8")).hexdigest()[:20]
        return os.path.join(self.cache_dir, digest + ".json")

    def _read_cache(self, key):
        path = self._cache_path(key)
        if not path or not os.path.isfile(path):
            return None
        try:
            with open(path, encoding="utf8") as f:
                data = json.load(f)
            lines = [(float(t), _clean_text(text)) for t, text in data.get("lines", [])]
            return {"lines": lines, "translations": [_clean_text(x) for x in (data.get("translations") or [""] * len(lines))],
                    "source": str(data.get("source") or "同步歌词"), "duration": float(data.get("duration") or 0.0),
                    "artwork_url": str(data.get("artwork_url") or ""), "word_timings": list(data.get("word_timings") or []),
                    "word_line_starts": list(data.get("word_line_starts") or []),
                    "album": str(data.get("album") or ""), "track_id": int(data.get("track_id") or 0),
                    "visual_match": bool(data.get("visual_match", False)), "_from_cache": True}
        except Exception:
            return None

    def _write_cache(self, key, result):
        path = self._cache_path(key)
        if not path:
            return
        try:
            os.makedirs(self.cache_dir, exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf8") as f:
                json.dump({"lines": result["lines"], "translations": result.get("translations", []),
                           "source": result.get("source", ""), "duration": result.get("duration", 0.0),
                           "artwork_url": result.get("artwork_url", ""), "word_timings": result.get("word_timings", []),
                           "word_line_starts": result.get("word_line_starts", []),
                           "album": result.get("album", ""), "track_id": result.get("track_id", 0),
                           "visual_match": bool(result.get("visual_match", False))},
                          f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, path)
        except OSError:
            pass

    def request(self, title, artist="", app="", duration=0.0, cover_signature=None):
        enabled = bool(title) and str(app).startswith("网易云音乐")
        key = self._key(title, artist, duration) if enabled else None
        with self._changed:
            if key is not None:
                previous = self._requests.get(key)
                signature = previous[3] if previous else None
                now = time.monotonic()
                if cover_signature is not None:
                    if signature is None or cover_match.difference(signature, cover_signature) > .015:
                        signature = cover_signature
                self._requests[key] = (str(title).strip(), str(artist).strip(), float(duration or 0.0), signature)
                if key != self._desired:
                    self._desired = key
                    self._visual_retries = 0
                    self._retry_visual_after = 0.0
                    self._refresh = False
                    self._verified_key = None
                    self._changed.notify_all()
                elif key == self._loaded and signature is not None and now >= self._retry_visual_after:
                    needs_refresh = not self._visual_match
                    if self._visual_match and self._verified_key != key:
                        # 启动时读到的缓存仍要用当前唱片封面复核一次，避免陈旧或曾由
                        # 切歌过渡画面误选的缓存永久生效。正确缓存只复核一次。
                        if self._signature_matches_artwork(signature):
                            self._verified_key = key
                        else:
                            needs_refresh = True
                    if needs_refresh and self._visual_retries < 3:
                        # 首帧封面可能还是上一首；用稍后稳定的新封面再试，最多三次。
                        # 后台刷新保留旧快照并原子替换，界面不会短暂变回“无时长”。
                        self._refresh = True
                        self._visual_retries += 1
                        self._retry_visual_after = now + 1.2
                        self._changed.notify_all()

    def _signature_matches_artwork(self, signature):
        if not self._artwork or not signature:
            return False
        try:
            with Image.open(self._artwork) as source:
                candidates = cover_match.from_artwork_variants(source.convert("RGB"))
            return max((cover_match.similarity(signature, candidate) for candidate in candidates), default=-1.0) >= .43
        except Exception:
            return False

    def _cache_artwork(self, url, data=None):
        if not url or not self.cache_dir:
            return ""
        name = "art_" + hashlib.sha1(url.encode("utf8")).hexdigest()[:20] + ".jpg"
        path = os.path.join(self.cache_dir, name)
        if os.path.isfile(path):
            return path
        try:
            os.makedirs(self.cache_dir, exist_ok=True)
            if not data:
                data = _download_artwork(url, timeout=8.0)
            if not data or len(data) > 6 * 1024 * 1024:
                return ""
            tmp = path + ".tmp"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, path)
            return path
        except Exception:
            return ""

    def _loop(self):
        while True:
            with self._changed:
                while not self._stopped and (self._desired is None or (self._desired == self._loaded and not self._refresh)):
                    self._changed.wait()
                if self._stopped:
                    return
                key = self._desired
                wait_for = self._failed_until.get(key, 0.0) - time.monotonic()
                if wait_for > 0:
                    self._changed.wait(wait_for)
                    continue
                title, artist, duration, cover_signature = self._requests.get(key, ("", "", 0.0, None))
                self._refresh = False
                refreshing = key == self._loaded
            result = self._read_cache(key)
            if result is not None and cover_signature is not None and not result.get("visual_match") and self._visual_retries > 0:
                # 无封面首帧写入的兜底缓存不能阻止后续用真实封面纠正同名版本。
                result = None
            if result is None:
                result = fetch_lyrics(title, artist, duration, cover_signature)
                if refreshing and result and not result.get("visual_match"):
                    # 视觉复核只允许升级为“已确认封面”的结果；网络超时后回退的
                    # LRCLIB/另一版本不能覆盖当前正确的官方时长、专辑和歌词。
                    result = None
                if result:
                    self._write_cache(key, result)
            artwork = self._cache_artwork((result or {}).get("artwork_url", ""), (result or {}).get("_artwork_data"))
            with self._changed:
                if self._desired != key:
                    continue
                if result and result.get("lines"):
                    self._lines = list(result["lines"])
                    self._times = [x[0] for x in self._lines]
                    self._translations = list(result.get("translations") or [""] * len(self._lines))
                    self._source = result.get("source", "同步歌词")
                    self._duration = float(result.get("duration") or 0.0)
                    self._artwork = artwork
                    self._album = str(result.get("album") or "")
                    self._track_id = int(result.get("track_id") or 0)
                    self._visual_match = bool(result.get("visual_match", False))
                    self._verified_key = (key if self._visual_match and not result.get("_from_cache") else None)
                    # 行切换保持使用官方普通 LRC 时间戳；YRC 首字时间通常比客户端真正
                    # 换行高亮早约半秒。把每行 YRC 相对间隔整体平移到该行 LRC 起点，
                    # 既保留字与字之间的真实节奏，又让整行切换与客户端高亮一致。
                    normalized_words = []
                    for i, timing in enumerate(result.get("word_timings") or []):
                        if not timing:
                            normalized_words.append(timing)
                            continue
                        first = next((float(item[1]) for item in timing if item[1] is not None), None)
                        if first is None or i >= len(self._lines):
                            normalized_words.append(timing)
                            continue
                        delta = float(self._lines[i][0]) - first
                        normalized_words.append([[ch, (float(start) + delta if start is not None else None), duration]
                                                 for ch, start, duration in timing])
                    self._word_lines = normalized_words
                    self._word_starts = []
                    self._loaded = key
                    if not self._visual_match and cover_signature is not None:
                        self._retry_visual_after = time.monotonic() + .8
                elif not refreshing:
                    self._failed_until[key] = time.monotonic() + 60.0

    def snapshot(self, position):
        empty = {"media_lyric": "", "media_lyric_next": "", "media_lyric_prev": "",
                 "media_lyric_translation": "", "media_lyric_source": "", "_lyric_context": (), "_lyric_progress": 0.0,
                 "_lyric_char_progress": (), "_lyric_char_times": (), "_lyric_line_window": (0.0, 0.0)}
        with self._lock:
            if self._desired is None or self._loaded != self._desired or not self._lines:
                return empty
            try:
                pos = max(0.0, float(position or 0.0))
            except (TypeError, ValueError):
                pos = 0.0
            index = bisect.bisect_right(self._times, pos) - 1
            empty["media_lyric_source"] = self._source
            if index < 0:
                empty["media_lyric_next"] = self._lines[0][1]
                empty["media_lyric_translation"] = self._translations[0] if self._translations else ""
                return empty
            empty["media_lyric"] = self._lines[index][1]
            empty["media_lyric_prev"] = self._lines[index - 1][1] if index > 0 else ""
            empty["media_lyric_next"] = self._lines[index + 1][1] if index + 1 < len(self._lines) else ""
            empty["media_lyric_translation"] = self._translations[index] if index < len(self._translations) else ""
            start_t = self._times[index]
            end_t = self._times[index + 1] if index + 1 < len(self._times) else (self._duration or start_t + 6.0)
            empty["_lyric_line_window"] = (float(start_t), float(end_t))
            empty["_lyric_progress"] = max(0.0, min(1.0, (pos - start_t) / max(.2, end_t - start_t)))
            if index < len(self._word_lines) and self._word_lines[index]:
                states = []
                for _, char_start, char_duration in self._word_lines[index]:
                    if char_start is None:
                        states.append(-1.0)
                    else:
                        states.append(max(0.0, min(1.0, (pos - float(char_start)) / max(.06, float(char_duration or .06)))))
                empty["_lyric_char_progress"] = tuple(states)
                empty["_lyric_char_times"] = tuple((-1.0, -1.0) if char_start is None else (float(char_start), float(char_duration or .06))
                                                    for _, char_start, char_duration in self._word_lines[index])
            empty["_lyric_context"] = tuple(
                (i - index, self._lines[i][1], self._translations[i] if i < len(self._translations) else "")
                for i in range(max(0, index - 1), min(len(self._lines), index + 6)))
            return empty

    def resolved_duration(self):
        """歌词匹配到的歌曲时长，仅用于 SMTC 没有报告时间轴总长的客户端。"""
        with self._lock:
            return self._duration if self._desired is not None and self._loaded == self._desired else 0.0

    def resolved_artwork(self):
        """当前歌曲的本地专辑封面；无歌词但有官方条目时也可由后台准备。"""
        with self._lock:
            return self._artwork if self._desired is not None and self._loaded == self._desired else ""

    def resolved_album(self):
        """当前歌曲实际匹配到的专辑名；SMTC 不提供专辑时可补齐界面信息。"""
        with self._lock:
            return self._album if self._desired is not None and self._loaded == self._desired else ""

    def stop(self):
        with self._changed:
            self._stopped = True
            self._changed.notify_all()
