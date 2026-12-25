"""지운 이름 되짚기 (RUNBOOK 체크리스트 3번 보조, AI 안 씀).

`dict/removed.json`의 이름은 자동으로 다시 들어오지 않는다. 그런데 지운 기록(`autoreview_log` remove·결정-기록)이 없는
이름 중에 갤에서 아주 많이 쓰는 작품 이름이 섞여 있었다
(2026-12-25: 랫따싶 — 갤 제목 2,606개·작성자 543명, 초기 일괄 정리 때 지운 듯하고 이유가 남아 있지 않음).
지운 이름을 사전과 같은 대조 규칙으로 전체 제목에 맞춰, 작성자 많은 순으로 지운 기록 유무와 함께 보여 준다.
기록 없는 큰 이름은 갤 예시로 다시 보고, 그 작품 얘기가 90% 이상이면 `python -m src.manual "이름 = 정식 제목"`.
실행: python -m scripts.removedcheck [최소 작성자 수(기본 30)]
실제 데이터는 안 건드리고 출력만 한다.
"""
import json
import sys
from collections import defaultdict

sys.path.insert(0, ".")
from src.common import ALIASES, DATA, read_json  # noqa: E402
from src.fullcrawl import load_titles  # noqa: E402
from src.matcher import Matcher  # noqa: E402


def logged_removals():
    out = {}
    p = DATA / "autoreview_log.jsonl"
    if p.exists():
        for line in p.open(encoding="utf-8"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("alias") and r.get("kind") in ("remove", "report_change", "manual"):
                out[r["alias"]] = f"{r.get('date', '')[:10]} {r.get('kind')}: {(r.get('why') or '')[:40]}"
    return out


def commit_mentions(names):
    """Claude 커밋 메시지에서 이름이 처음 나온 커밋 — src.manual 제거는 2026-12-26 전엔 autoreview_log에 안 남았음"""
    import subprocess
    try:
        log = subprocess.run(["git", "log", "--author=Claude", "--format=%x00%h %ad %B", "--date=short"],
                             capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    out = {}
    for entry in reversed(log.split("\x00")):   # 오래된 커밋부터
        if not entry.strip():
            continue
        head = entry.split(" ", 2)
        for n in names:
            if n not in out and len(n) >= 2 and n in entry and ("제거" in entry or "지움" in entry or "뺌" in entry):
                out[n] = f"(이름 나온 제거 커밋) {head[0]} {head[1] if len(head) > 1 else ''}: {entry.split(chr(10))[0][len(head[0]) + 12:][:40]}"
    return out


def main():
    min_w = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    removed = read_json(ALIASES.parent / "removed.json", [])
    aliases = read_json(ALIASES, {})
    names = [n for n in removed if n not in aliases]
    m = Matcher({n: n for n in names})
    writers, count = defaultdict(set), defaultdict(int)
    for r in load_titles().values():
        for n in m.find(r["title"]):
            count[n] += 1
            writers[n].add(r.get("writer"))
    log = logged_removals()
    rest = [n for n in count if n not in log and len(writers[n]) >= min_w]
    log.update(commit_mentions(rest))
    rows = sorted(((len(writers[n]), count[n], n) for n in count if len(writers[n]) >= min_w), reverse=True)
    print(f"지운 이름 {len(names)}개 중 작성자 {min_w}명+ {len(rows)}개 (작성자·제목 수, 지운 기록)")
    for w, c, n in rows:
        print(f"- {n}: {w}명 {c}개  {log.get(n, '← 기록 없음')}")


if __name__ == "__main__":
    main()
