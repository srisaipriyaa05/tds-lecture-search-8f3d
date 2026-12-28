#!/usr/bin/env python3
"""Create a compact, static, timestamped TDS lecture search index."""
import argparse
import collections
import datetime as dt
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import time
import urllib.parse
import zipfile

HERE = Path(__file__).resolve().parent
CACHE = HERE / ".cache"
OUT = HERE / "site"
UPSTREAM = "https://codeload.github.com/sanand0/tools-in-data-science-public/zip/refs/heads/main"
VIDEO_RE = re.compile(r"""https?://(?:www\.|m\.)?(?:youtu\.be/|youtube(?:-nocookie)?\.com/(?:watch\?[^\s<>()]*?v=|embed/|shorts/|live/))([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])[^\s<>()\]"']*""", re.I)
CHANNEL_RE = re.compile(r"https?://(?:www\.)?youtube\.com/(@[A-Za-z0-9_.-]+)(?:/(?:videos|streams))?", re.I)
PLAYLIST_RE = re.compile(r"https?://(?:www\.)?youtube\.com/playlist\?[^\s<>()]*?list=([A-Za-z0-9_-]+)", re.I)
ID_RE = re.compile(r"[A-Za-z0-9_-]{11}\Z")
STOP = set("""a an and are as at be been being but by can could did do does doing for from get give got had has have how i if in into is it its just like make many may me more most my need no not now of on one only or our out please really say see should so some than that the their them then there these they this those time to too up us use used using very want was way we were what when where which who why will with work would yes you your video lecture show example course tds student session thing something""".split())
# Deliberately identical to normalize() in search.sh.
def normalize(w):
    if len(w) > 5 and w.endswith("ing"):
        w = w[:-3]
    elif len(w) > 4 and w.endswith("ed"):
        w = w[:-2]
    elif len(w) > 4 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]
    return w
def tokens(text):
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w not in STOP and 2 <= len(w) <= 36 and not w.isdigit():
            yield normalize(w)
def clean(s):
    return re.sub(r"\s+", " ", s).strip()
def sec(url):
    p = urllib.parse.urlparse(url)
    params = urllib.parse.parse_qs(p.query)
    raw = (params.get("t") or params.get("start") or ["0"])[0]
    if raw.isdigit():
        return int(raw)
    m = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", raw)
    return sum(int(x or 0)*n for x,n in zip(m.groups(),(3600,60,1))) if m else 0
def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return default

def official_source(local):
    if local:
        return Path(local).resolve()
    CACHE.mkdir(exist_ok=True)
    archive = CACHE / "official.zip"
    subprocess.run(["curl", "-fLsS", "--max-time", "90", UPSTREAM, "-o", str(archive)], check=True)
    dest = CACHE / "official"
    if dest.exists():
        shutil.rmtree(dest)
    # Read only the course text and playlist manifest, not code or assets.
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            p = Path(info.filename)
            if p.is_absolute() or ".." in p.parts or not (p.suffix == ".md" or p.name == "playlist.tsv"):
                continue
            target = dest / p
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(info))
    return dest / "tools-in-data-science-public-main"

def discover(root):
    videos = {}
    playlists = set()
    def add(vid, title, path, start=0, explicit=False):
        if not ID_RE.fullmatch(vid):
            return
        entry = videos.setdefault(vid, {"id":vid, "title":"", "sources":[], "anchors":[]})
        if path not in entry["sources"]:
            entry["sources"].append(path)
        if title and not entry["title"]:
            entry["title"] = clean(title)[:200]
        if explicit and title:
            anchor = {"t":start,"text":clean(title)[:350]}
            if anchor not in entry["anchors"]:
                entry["anchors"].append(anchor)
    # The official live-session playlist TSV contains exact video IDs and titles.
    for p in sorted(root.rglob("playlist.tsv")):
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split("\t")
            if len(parts) >= 2:
                add(parts[0], parts[1], str(p.relative_to(root)))
    for p in sorted(root.rglob("*.md")):
        rel = p.relative_to(root).as_posix()
        if rel.startswith(("prompts/", "hugo/", ".github/")):
            continue
        heading = p.stem.replace("-", " ")
        section = ""
        fenced = False
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            if re.match(r"^\s*(?:```|~~~)",line):
                fenced = not fenced
                continue
            if fenced:
                continue
            if re.match(r"^#\s+",line):
                heading = line.lstrip("# ").strip()
            elif re.match(r"^#{2,6}\s+",line):
                section = line.lstrip("# ").strip()
            for m in VIDEO_RE.finditer(line):
                vid = m.group(1)
                # Use the nearest Markdown link/thumbnail label when available.
                before = line[:m.start()]
                labels = re.findall(r"\[([^\[\]]+)\]", before)
                useful = [x for x in labels if x.lower().strip() not in ("video","watch","youtube","faq","link") and not x.startswith("http")]
                title = useful[-1] if useful else section or heading
                title = clean(title.replace("*",""))
                offset = sec(m.group())
                # Only the official label plus an explicit time (or clearly described video at 0) is a fallback.
                explicit = offset > 0 or bool(useful) or (line.strip().startswith("[![") and not rel.startswith("live-sessions/"))
                add(vid, title, rel, offset, explicit)
            for m in PLAYLIST_RE.finditer(line):
                playlists.add("https://www.youtube.com/playlist?list="+m.group(1))
            for m in CHANNEL_RE.finditer(line):
                # The official TDS channel is specifically linked from the course.
                if m.group(1).lower()=="@se-lr5ff":
                    playlists.add("https://www.youtube.com/"+m.group(1)+"/videos")
                    playlists.add("https://www.youtube.com/"+m.group(1)+"/streams")
    return videos, sorted(playlists)

def expand_playlists(videos, playlists, limit=None):
    """Read public playlist metadata; never download video or audio."""
    cached = read_json(CACHE / "playlists.json", {})
    from yt_dlp import YoutubeDL
    for pl in playlists[:limit] if limit else playlists:
        record = cached.get(pl, {})
        old = record.get("rows", [])
        # Refresh at most once per day; retain previously discovered IDs if unavailable.
        rows = old
        if not old or time.time() - record.get("at",0) > 86400:
            try:
                with YoutubeDL({"quiet":True, "no_warnings":True, "extract_flat":"in_playlist",
                                "skip_download":True, "ignoreerrors":True, "socket_timeout":12,
                                "extractor_retries":0}) as ydl:
                    info = ydl.extract_info(pl, download=False)
                found = [{"id":e["id"],"title":e.get("title") or ""} for e in (info or {}).get("entries",[]) if e and ID_RE.fullmatch(e.get("id",""))]
                rows = list({x["id"]:x for x in [*old,*found]}.values())
                record["at"] = time.time()
            except Exception as e:
                print("Playlist unavailable",pl,type(e).__name__,flush=True)
        cached[pl] = {"rows":rows,"at":record.get("at",0)}
        for r in rows:
            entry = videos.setdefault(r["id"], {"id":r["id"], "title":r["title"], "sources":[], "anchors":[]})
            source = "playlist:"+pl
            if source not in entry["sources"]:
                entry["sources"].append(source)
    write_json(CACHE / "playlists.json",cached)

def fetch_captions(videos, max_new, delay):
    from youtube_transcript_api import YouTubeTranscriptApi
    import requests
    class Session(requests.Session):
        def request(self, *args, **kwargs):
            kwargs.setdefault("timeout", 15)
            return super().request(*args, **kwargs)
    api = YouTubeTranscriptApi(http_client=Session())
    capdir = CACHE / "captions"
    capdir.mkdir(parents=True,exist_ok=True)
    failures = read_json(CACHE / "failures.json",{})
    attempts = 0
    # Deterministic order: specifically linked and live official videos first.
    ordered = sorted(videos, key=lambda v:(not bool(videos[v]["anchors"]), not any("live-sessions" in p for p in videos[v]["sources"]),v))
    for vid in ordered:
        target = capdir / (vid+".json")
        if target.exists():
            continue
        last = failures.get(vid, {})
        if time.time() - last.get("at",0) < 86400:
            continue
        if max_new and attempts >= max_new:
            break
        attempts += 1
        try:
            # Prefer manually authored English, then English auto-captions.
            collection = api.list(vid)
            langs = sorted({t.language_code for t in collection if t.language_code.lower().startswith("en")}, key=lambda c:(c!="en",c))
            if not langs:
                raise ValueError("NoEnglishTranscript")
            fetched = collection.find_transcript(langs).fetch()
            rows = [{"start":float(x.start),"duration":float(x.duration),"text":clean(x.text)} for x in fetched if x.text.strip()]
            if not rows:
                raise ValueError("EmptyTranscript")
            write_json(target,rows)
            failures.pop(vid,None)
            print("Caption",vid,len(rows),flush=True)
        except Exception as e:
            kind = type(e).__name__
            print("Caption unavailable",vid,kind,flush=True)
            failures[vid] = {"type":kind,"at":time.time()}
            if kind in {"RequestBlocked","IpBlocked","TooManyRequests"} or getattr(getattr(e,"response",None),"status_code",None) in (403,429):
                print("Access is blocked/rate-limited; stopping collection. Existing data retained.",flush=True)
                break
        finally:
            write_json(CACHE / "failures.json",failures)
        time.sleep(delay)

def chunks(videos):
    for vid,v in videos.items():
        title = v["title"] or "TDS course video"
        rows = read_json(CACHE / "captions" / (vid+".json"),[])
        if rows:
            rows.sort(key=lambda r:r["start"])
            # 90-second windows with 45-second overlap. Each segment is
            # indexed with a real timestamp from the earliest caption.
            last = rows[-1]["start"]
            left = right = 0
            for start in range(0,int(last)+1,45):
                while left < len(rows) and rows[left]["start"] < start:
                    left += 1
                right = max(right,left)
                while right < len(rows) and rows[right]["start"] < start+90:
                    right += 1
                if right > left:
                    text = clean(" ".join(r["text"] for r in rows[left:right]))
                    if text:
                        yield (vid,int(rows[left]["start"]),title,text,"caption")
        else:
            # Do not pretend untimed FAQ answers have transcript timestamps.
            for a in v["anchors"]:
                yield (vid,a["t"],title,a["text"],"official link")
            if not v["anchors"] and title != "TDS course video":
                yield (vid,0,title,title,"title only")

def snippet(text,word):
    # A small evidence excerpt, not the full transcript.
    words = text.split()
    idx = next((i for i,w in enumerate(words) if word in set(tokens(w))),0)
    return " ".join(words[max(0,idx-5):idx+13])[:170]

def build_index(videos, base):
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "index").mkdir(parents=True)
    docs = []
    postings=collections.defaultdict(list)
    for vid,start,title,body,source in chunks(videos):
        counts=collections.Counter(tokens(body))
        title_words=set(tokens(title))
        if not counts and not title_words:
            continue
        doc_id=len(docs)
        docs.append((vid,start,title,body,source))
        length=sum(counts.values())
        for word in counts.keys() | title_words:
            if not word: continue
            tf=counts[word]
            postings[word].append((doc_id,tf,length,word in title_words))
    n=len(docs)
    if not n:
        raise RuntimeError("No searchable records")
    avg=max(1,sum(len(list(tokens(d[3]))) for d in docs)/n)
    for word,posting in postings.items():
        idf=math.log(1+(n-len(posting)+0.5)/(len(posting)+0.5))
        heap=[]
        for doc_id,tf,length,in_title in posting:
            vid,start,title,body,source=docs[doc_id]
            # BM25 plus a modest title boost. Favor actual timed captions.
            bm25=tf*2.2/(tf+1.2*(0.3+0.7*length/avg)) if tf else 0
            trust={"caption":1.0,"official link":0.65,"title only":0.35}[source]
            score=idf*(bm25 + (0.55 if in_title else 0.0))*trust
            if score > 0:
                heap.append((score,doc_id))
        # Keep a diverse set of relevant moments for each keyword.
        selected=[]
        counts=collections.Counter()
        for score,doc_id in sorted(heap,reverse=True):
            vid,start,title,body,source=docs[doc_id]
            if counts[vid]>=4:
                continue
            counts[vid]+=1
            selected.append(f"{vid}\t{start}\t{score:.5f}\t{source}\t{clean(title)[:100]}\t{snippet(body,word)}")
            if len(selected)>=90:
                break
        (OUT / "index" / (word+".tsv")).write_text("\n".join(selected)+"\n",encoding="utf-8")
    shutil.copyfile(HERE / "search.sh", OUT / "search.sh")
    skill=(HERE / "SKILL.template.md").read_text(encoding="utf-8").replace("__BASE_URL__",base.rstrip("/"))
    (OUT / "skill.md").write_text(skill,encoding="utf-8")
    (OUT / ".nojekyll").touch()
    coverage={"discovered_videos":len(videos),"caption_videos":sum(bool(read_json(CACHE/"captions"/(v+".json"),[])) for v in videos),
              "indexed_chunks":n,"search_terms":len(postings),"updated_utc":dt.datetime.now(dt.timezone.utc).isoformat()}
    write_json(OUT / "coverage.json",coverage)
    # Video IDs and source paths are useful for auditing eligibility.
    write_json(OUT / "videos.json",[{"id":v["id"],"title":v["title"],"sources":v["sources"],"caption_available":(CACHE/"captions"/(v["id"]+".json")).exists()} for v in videos.values()])
    (OUT / "index.html").write_text('<!doctype html><html><head><meta charset="utf-8"><title>TDS lecture search</title></head><body><h1>TDS lecture search</h1><p><a href="skill.md">Skill</a> · <a href="coverage.json">Coverage</a></p></body></html>',encoding="utf-8")
    print(json.dumps(coverage,indent=2),flush=True)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--base-url",required=True,help="Your own public HTTPS site URL without /skill.md")
    parser.add_argument("--source",help="Existing local clone/extracted official repository")
    parser.add_argument("--max-new",type=int,default=0,help="Maximum new captions this run; 0 = all")
    parser.add_argument("--delay",type=float,default=0.8,help="Delay between caption requests")
    parser.add_argument("--no-playlists",action="store_true")
    parser.add_argument("--discover-only",action="store_true")
    parser.add_argument("--index-only",action="store_true",help="Skip caption collection; use existing cache")
    parser.add_argument("--only",nargs="+",help="Restrict videos for a SMALL local test; never use for final index")
    a=parser.parse_args()
    if not a.base_url.startswith("https://"):
        parser.error("Use an HTTPS base URL.")
    CACHE.mkdir(exist_ok=True)
    videos,playlists=discover(official_source(a.source))
    print("Direct video IDs:",len(videos),"playlist links:",len(playlists),flush=True)
    if not a.no_playlists and not a.index_only:
        expand_playlists(videos,playlists)
    elif a.index_only:
        for pl,record in read_json(CACHE/"playlists.json",{}).items():
            for r in record.get("rows",[]):
                videos.setdefault(r["id"],{"id":r["id"],"title":r["title"],"sources":["playlist:"+pl],"anchors":[]})
    write_json(CACHE/"manifest.json",videos)
    if a.discover_only:
        return
    if a.only:
        videos={k:v for k,v in videos.items() if k in a.only}
    if not a.index_only:
        fetch_captions(videos,a.max_new,max(0.5,a.delay))
    build_index(videos,a.base_url)
if __name__=="__main__":
    main()
