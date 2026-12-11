#!/usr/bin/env python3
"""X 포스트 링크들을 받아 본문·타래·사진을 한 번에 가져와 저장용 JSON을 만든다.

사용: python3 -I fetch.py <출력폴더> [--known <db_list 결과 파일>] <링크> [<링크> ...]
  --known: 메모 컬렉션 db_list(as_file) 결과. 그 안의 포스트 번호는 이미 저장된 것으로 보고 건너뛴다 (중복 사전 차단).
출력:
  <출력폴더>/posts.json  - 저장할 메모 목록 (타래 순서대로, 번역 tr 칸은 비어 있음)
  <출력폴더>/img/...     - 내려받은 사진
화면에는 포스트마다 한 줄 요약과 번역이 필요한 글을 찍는다.
"""
import json, os, re, sys, time, urllib.request

API = "https://api.fxtwitter.com"
RE = re.compile(r"(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})/status(?:es)?/(\d+)", re.I)
UA = {"User-Agent": "memo-clipper/1.0"}


def get(url, binary=False):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                b = r.read()
                return b if binary else json.loads(b)
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"{url}: {err}")


def is_ko(t):
    t = re.sub(r"https?://\S+|@\w+|#\S+", "", t or "")
    letters = [c for c in t if c.isalpha()]
    return not letters or sum("가" <= c <= "힣" for c in letters) / len(letters) > 0.5


def expand(t):
    """t.co 링크를 펼친 주소로 바꾸고 사진 자리 링크는 지운다."""
    text = t.get("text") or ""
    for f in (t.get("raw_text") or {}).get("facets") or []:
        o, rep = f.get("original"), f.get("replacement")
        if not o:
            continue
        if f.get("type") == "media":
            text = text.replace(o, "")
        elif rep:
            text = text.replace(o, rep)
    return text.strip()


def body(t):
    text = expand(t)
    q = t.get("quote")
    if q:
        text += f"\n\n↪ @{q['author']['screen_name']}: {expand(q)}"
    m = t.get("media") or {}
    if m.get("videos"):
        text += "\n\n[동영상 — 원문에서 보기]"
    return text.strip()


def main():
    out, links = sys.argv[1], sys.argv[2:]
    known = set()
    if links[:1] == ["--known"]:
        with open(links[1], encoding="utf-8", errors="replace") as f:
            raw = f.read()
        known = set(re.findall(r"status/(\d{5,25})", raw)) | set(re.findall(r'"id":\s*"x(\d{5,25})"', raw))
        links = links[2:]
        print(f"이미 저장된 X 포스트 {len(known)}개 확인")
    skipped = []
    os.makedirs(os.path.join(out, "img"), exist_ok=True)
    posts, seen = [], set()
    for link in links:
        m = RE.search(link)
        if not m:
            print(f"! 링크가 아님: {link}")
            continue
        sid = m.group(2)
        if sid in seen:
            continue
        try:
            d = get(f"{API}/2/thread/{sid}")
            chain = d.get("thread") or [d["status"]]
        except Exception as e:  # noqa: BLE001
            print(f"! 가져오지 못함 {link}: {e}")
            continue
        head_author = chain[0]["author"]["screen_name"]
        # 작성자 본인이 이어 쓴 타래만 (다른 사람 답글 제외), 링크 글보다 앞선 글도 포함
        chain = [t for t in chain if t["author"]["screen_name"].lower() == head_author.lower()]
        parent = None
        for t in chain:
            if t["id"] in known:
                skipped.append(t["id"])
                seen.add(t["id"])
                parent = "x" + t["id"]
                continue
            if t["id"] in seen:
                parent = "x" + t["id"]
                continue
            seen.add(t["id"])
            imgs = []
            for i, p in enumerate(((t.get("media") or {}).get("photos") or [])[:4]):
                u = re.sub(r"\?.*$", "", p["url"]) + "?name=large"
                path = os.path.join(out, "img", f"{t['id']}_{i + 1}.jpg")
                try:
                    with open(path, "wb") as f:
                        f.write(get(u, binary=True))
                    imgs.append(path)
                except Exception as e:  # noqa: BLE001
                    print(f"! 사진 실패 {u}: {e}")
            h = t["author"]["screen_name"]
            text = body(t)
            posts.append({
                "doc": "x" + t["id"],
                "parent": parent,
                "text": text,
                "needs_tr": not is_ko(text),
                "img_files": imgs,
                "img_text_only": not expand(t) and bool(imgs),
                "x": {"u": f"https://x.com/{h}/status/{t['id']}", "h": h, "id": t["id"], "n": t["author"]["name"]},
                "created": t.get("created_timestamp"),
            })
            parent = "x" + t["id"]
    with open(os.path.join(out, "posts.json"), "w") as f:
        json.dump(posts, f, ensure_ascii=False, indent=1)
    with open(os.path.join(out, "upload.json"), "w") as f:  # upload_asset에 이 순서대로 올린다
        json.dump([x for p in posts for x in p["img_files"]], f)
    for p in posts:
        flag = "번역필요" if p["needs_tr"] else ("사진글만" if p["img_text_only"] else "한국어")
        print(f"{p['doc']} @{p['x']['h']} parent={p['parent']} 사진{len(p['img_files'])} [{flag}] {p['text'][:50]!r}")
    for i in skipped:
        print(f"- x{i} 이미 저장됨 (건너뜀)")
    print(f"= 새로 저장할 글 {len(posts)}개 → {os.path.join(out, 'posts.json')}")


def ops():
    """python3 -I fetch.py ops <출력폴더> <uid> [<tr.json>] [<assets.json>]
    tr.json: {"x<번호>": "한국어 번역", ...}
    assets.json: upload_asset 결과 그대로 (assets[] 순서 = img 파일 순서, 이름은 <번호>_<n>.jpg)
    → db_write에 그대로 넣을 ops 배열을 <출력폴더>/ops.json 에 쓴다."""
    out, uid = sys.argv[2], sys.argv[3]
    tr = json.load(open(sys.argv[4])) if len(sys.argv) > 4 and sys.argv[4] != "-" else {}
    amap = {}
    if len(sys.argv) > 5:
        a = json.load(open(sys.argv[5]))
        names = json.load(open(os.path.join(out, "upload.json")))
        for n, asset in zip(names, a.get("assets", a)):
            amap[n] = asset["opaque_id"]
    posts = json.load(open(os.path.join(out, "posts.json")))
    now = int(time.time() * 1000)
    res = []
    for i, p in enumerate(posts):
        d = {"text": p["text"], "t": now + i, "parent": p["parent"],
             "imgs": [amap[f] for f in p["img_files"] if f in amap],
             "liked": 0, "bm": 1, "pin": 0, "et": 0, "sample": 0, "by": None, "x": p["x"], "fl": {}}
        if p["doc"] in tr and tr[p["doc"]].strip():
            d["tr"] = tr[p["doc"]].strip()
        elif p["needs_tr"]:
            print(f"! {p['doc']} 번역이 빠졌어요")
        if len(d["imgs"]) < len(p["img_files"]):
            print(f"! {p['doc']} 사진 {len(p['img_files']) - len(d['imgs'])}장 자산 id 없음")
        res.append({"op": "set", "path": f"data/users/{uid}/profile/memos/{p['doc']}", "data": d})
    with open(os.path.join(out, "ops.json"), "w") as f:
        json.dump(res, f, ensure_ascii=False)
    print(f"ops {len(res)}개 → {os.path.join(out, 'ops.json')}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["ops"]:
        ops()
    else:
        main()
