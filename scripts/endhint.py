"""'완결' 낱말 없는 끝남 글 찾기 (RUNBOOK 체크리스트 5번 보조, AI 안 씀).

완결 판정은 제목에 '완결'이 든 글만 보므로 "오 시정탑 엔딩났네"처럼 '엔딩났네'·'끝났네'로만 쓴 글은 빠진다
(2026-12-24: 시간 정지 능력으로 탑 등반이 12-22 완결인데 '완결' 글 작성자 2명뿐이라 연재중으로 남음).
최근 N일 제목 중 그런 글을 사전 작품과 함께 뽑고, 그 작품의 지금 판정을 보여 준다 → 완결이 아니면 갤 글로 확인해 done_date.
실행: python -m scripts.endhint [일수(기본 7)]
실제 데이터는 안 건드리고 출력만 한다.
"""
import re
import sys
from datetime import timedelta

sys.path.insert(0, ".")
from src.common import ALIASES, DATA, WORKS, read_json, now_kst  # noqa: E402
from src.fullcrawl import load_titles  # noqa: E402
from src.matcher import Matcher  # noqa: E402

END = re.compile(r"엔딩\s*(났|냈|나버)|(끝|막)\s*(났네|났다|났구나|났노)")
# 질문·회차/에피소드 끝·웹툰·바람은 뺀다
SKIP = re.compile(r"[?？]|에피|파트|회차|챕터|이번\s*편|이번화|웹툰|갱신|정주행|으면|면\s*좋|시대|강점기")


def main():
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 7
    since = (now_kst().date() - timedelta(days=days)).isoformat()
    works = read_json(WORKS, {})
    st = read_json(DATA / "statuses.json", {})
    m = Matcher(read_json(ALIASES, {}))
    rows = [r for r in load_titles().values()
            if r["date"][:10] >= since and "완결" not in r["title"] and END.search(r["title"]) and not SKIP.search(r["title"])]
    print(f"{since}부터 '완결' 없는 끝남 글 {len(rows)}개 — 아래는 사전 작품이 걸린 것만")
    for r in sorted(rows, key=lambda r: r["date"]):
        for wid in m.find(r["title"]):
            s = st.get(wid) or {}
            mark = "" if s.get("status") == "완결" else "  ← 확인"
            print(f"- {r['date'][:10]} {r['no']} {r['title']} → {works.get(wid, {}).get('title', wid)}"
                  f" [{s.get('status', '?')} {s.get('date', '')}]{mark}")


if __name__ == "__main__":
    main()
