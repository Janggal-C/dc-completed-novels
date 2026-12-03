"""급등 감시 (RUNBOOK 체크리스트 4번): 날짜별 작품 언급 수(하루 작성자 수)로 어제가 직전 7일 평균의 3배 넘게 뛴 작품을 뽑는다.

일반어 오탐(새로 들어온 줄임말이 다른 뜻으로 쓰이는 경우)을 빨리 찾으려는 것. 뛴 작품은 어떤 이름으로 걸렸는지와 제목 예시를 함께 보여 준다.
실행: python -m scripts.surge [날짜(기본: 어제)] [--min 5]
실제 데이터는 안 건드리고 출력만 한다.
"""
import sys
from collections import Counter
from datetime import date, timedelta

sys.path.insert(0, ".")
from src.common import ALIASES, WORKS, read_json, now_kst  # noqa: E402
from src.fullcrawl import load_titles  # noqa: E402
from src.matcher import Matcher  # noqa: E402
from src.mentions import compute  # noqa: E402


def surges(daily, day, ratio=3.0, min_n=5, base_days=7):
    d0 = date.fromisoformat(day)
    base = [(d0 - timedelta(days=i)).isoformat() for i in range(1, base_days + 1)]
    out = []
    for wid, days in daily.items():
        n = days.get(day, 0)
        if n < min_n:
            continue
        avg = sum(days.get(b, 0) for b in base) / base_days
        if n >= ratio * max(avg, 1):
            out.append((wid, n, avg))
    return sorted(out, key=lambda x: -x[1] / max(x[2], 1))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    min_n = int(sys.argv[sys.argv.index("--min") + 1]) if "--min" in sys.argv else 5
    if "--min" in sys.argv:
        args = [a for a in args if a != str(min_n)]
    day = args[0] if args else (now_kst().date() - timedelta(days=1)).isoformat()
    daily, _ = compute()
    hits = surges(daily, day, min_n=min_n)
    works = read_json(WORKS, {})
    aliases = read_json(ALIASES, {})
    m = Matcher(aliases)
    by_wid = {}
    names = {}
    for row in load_titles().values():
        if row["date"][:10] != day:
            continue
        for wid in m.find(row["title"]):
            by_wid.setdefault(wid, []).append(row["title"])
    for a, wid in aliases.items():
        names.setdefault(wid, []).append(a)
    print(f"{day} 급등(직전 7일 평균의 3배 이상, 작성자 {min_n}명 이상): {len(hits)}개")
    for wid, n, avg in hits:
        ts = by_wid.get(wid, [])
        hit_names = Counter(a for t in ts for a in names.get(wid, []) if a.replace(" ", "") in t.replace(" ", ""))
        print(f"- {works.get(wid, {}).get('title', wid)}: {n}명 (평균 {avg:.1f}) 걸린 이름 {dict(hit_names.most_common(4))}")
        for t in ts[:6]:
            print("    ", t)


if __name__ == "__main__":
    main()
