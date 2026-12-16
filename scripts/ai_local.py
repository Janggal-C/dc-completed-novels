"""Actions의 AI가 멈췄을 때(토큰 폐기·한도), 매일 점검 세션에서 AI 단계만 대신 돌린다.

python -m scripts.ai_local          # 완결 판정 → 새 단어 분류 → 보관된 검색 결과 정리 → AI 검수 → 오류 신고
python -m scripts.ai_local check    # AI가 되는지만 확인

- AI는 이 세션의 `claude -p`를 쓴다(Actions의 CLAUDE_CODE_OAUTH_TOKEN과 별개). 하는 일은 매일 실행과 같아 사용량이 늘지 않는다.
- 구글 검색 키는 없으므로 새로 검색하지 않는다. 밤 실행이 검색만 해 둔 결과(dict/search_raw.json)로 정리한다.
- daily_log에는 쓰지 않는다. 끝나면 결과를 커밋·푸시한다(점검 세션이 직접).
(2026-12-16: Actions 토큰이 폐기돼 완결 판정·새 단어 분류·AI 검수가 멈췄을 때 만듦)
"""
import sys
import time
import traceback

from src import ai


def check():
    r = ai.classify_titles([{"no": 1, "title": "전독시 완결났네"}], "haiku")
    ok = r.get(1, {}).get("label") == "complete"
    print("AI 확인:", "됨" if ok else f"이상함 {r}")
    return ok


def main():
    from src import autoreview, backfill, discover, words
    steps = [("완결 판정", lambda: (backfill.judge(), backfill.review())),
             ("새 단어", lambda: discover.run(max_minutes=20, limit=300)),
             ("검색 결과 정리", words.run),
             ("AI 검수", autoreview.audit),
             ("오류 신고", autoreview.reports)]
    bad = []
    for name, fn in steps:
        print(f"\n===== {name} =====", flush=True)
        t0, n = time.time(), len(ai.FATAL)
        try:
            fn()
            if len(ai.FATAL) > n:
                raise RuntimeError(f"AI 멈춤: {ai.FATAL[-1]}")
        except Exception:
            traceback.print_exc()
            bad.append(name)
        print(f"({round(time.time() - t0)}초)", flush=True)
    print("\nAI 사용량:", ai.USAGE)
    print("실패한 단계:", bad or "없음")


if __name__ == "__main__":
    if sys.argv[1:] == ["check"]:
        sys.exit(0 if check() else 1)
    main()
