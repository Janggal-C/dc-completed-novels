"""갤 글 본문·댓글 읽기 (점검용): python -m scripts.gallbody 글번호 [글번호 ...]

PC 주소(gall.dcinside.com)는 2026-12-23부터 'Just a moment' 확인 페이지가 나와
모바일 주소(m.dcinside.com)로 읽는다. 확인 페이지가 나오면 그 글은 건너뛴다(우회하지 않음). 403이 나오면 그날은 그만 읽는다.
"""
import html
import re
import sys
import time
import urllib.request

UA = "Mozilla/5.0 (Linux; Android 12)"


def comments(raw):
    """모바일 글 페이지에 함께 오는 댓글(class="txt…")을 뽑는다 — 'X 원래 제목 뭐임' 글은 답이 댓글에 있다(2026-12-30 랫따싶)."""
    out = []
    for m in re.finditer(r'class="txt[^"]*"[^>]*>(.*?)</', raw, re.S):
        c = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(1)))).strip()
        if "더블콘" in c:   # 댓글 목록 끝 — 뒤는 메뉴 글자
            break
        if c and c not in ("메인에서 열림 상태를 유지합니다.", "추천검색", "댓글") and "디시콘" not in c:
            out.append(c.replace(" - dc App", ""))
    return out


def body(no):
    req = urllib.request.Request(f"https://m.dcinside.com/board/genrenovel/{no}", headers={"User-Agent": UA})
    t = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "replace")
    if "Just a moment" in t[:2000]:
        return "", "(확인 페이지 — 건너뜀)", []
    cm = comments(re.sub(r"<script.*?</script>|<style.*?</style>", "", t, flags=re.S))
    tit = re.search(r"<title>(.*?)</title>", t, re.S)
    t = re.sub(r"<script.*?</script>|<template.*?</template>|<style.*?</style>", "", t, flags=re.S)
    i = t.find("thum-txtin")
    if i < 0:
        return (tit.group(1) if tit else ""), "(본문 못 찾음)", cm
    s = t[i + len('thum-txtin">'):]
    s = s.split("추천검색")[0]
    s = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s))).strip()
    title = html.unescape(tit.group(1).strip()).replace(" - 장르소설 마이너 갤러리", "") if tit else ""
    return title, s, cm


if __name__ == "__main__":
    for k, n in enumerate(sys.argv[1:]):
        if k:
            time.sleep(3)   # 연달아 6개쯤 읽으면 403 — 천천히, 하루 몇십 개 안쪽
        try:
            title, s, cm = body(n)
        except Exception as e:  # noqa: BLE001
            title, s, cm = "", f"(오류 {e})", []
        print(f"== {n} {title}\n{s[:1500]}")
        for c in cm[:30]:
            print(f"  ㄴ {c[:200]}")
        print()
