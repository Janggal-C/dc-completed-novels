"""갤러리 전체 글 제목 수집 (본문 X, AI X).

- 초기 수집: 최신 글(1페이지)부터 목록을 100개씩 넘기며 기준일(cutoff)까지 거슬러 올라간다.
- 페이지 밀림: 새 글이 올라오면 기존 글이 뒤 페이지로 밀려 '중복'만 생긴다.
  '지금까지 본 가장 작은 글번호(cursor)'보다 작은 글만 새로 받고, 페이지 전체가 이미 본 글이면 건너뛴다.
  (삭제로 앞당겨져 경계에서 몇 개 놓치는 경우는 새 글 유입보다 훨씬 드물어 무시할 수준)
- 이어받기: 페이지마다 진행 상태 저장, 10분마다 저장소에 커밋. 시간 제한·차단 시 그 자리에서 멈추고 다음 실행 때 계속.
- 매일 증분(초기 수집 완료 후): 1페이지부터 지난번 가장 최신 글번호를 만날 때까지만.

저장: data/titles/YYYY-MM-DD.jsonl.gz  (no, title, date, writer해시)
"""
import gzip
import json
import sys
import time
from datetime import timedelta
from pathlib import Path

from .common import FULL_STATE, TITLES_DIR, checkpoint, load_config, now_kst, read_json, write_json
from .crawl import AppClient, Blocked, Client


def _path(day, tag=""):
    return TITLES_DIR / (f"{day}.{tag}.jsonl.gz" if tag else f"{day}.jsonl.gz")


def _read_file(p):
    if not p.exists():
        return {}
    with gzip.open(p, "rt", encoding="utf-8") as f:
        return {r["no"]: r for r in (json.loads(l) for l in f if l.strip())}


def _read_day(day, tag=""):
    return _read_file(_path(day, tag))


def save_rows(rows, tag=""):
    """날짜별 파일에 글번호 기준 병합 저장"""
    by_day = {}
    for r in rows:
        by_day.setdefault(r["date"][:10], []).append(
            {"no": r["no"], "title": r["title"], "date": r["date"], "writer": r["writer"]})
    TITLES_DIR.mkdir(parents=True, exist_ok=True)
    for day, new in by_day.items():
        cur = _read_day(day, tag)
        for r in new:
            cur[r["no"]] = r
        tmp = _path(day, tag).with_suffix(".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=9) as f:
            for r in sorted(cur.values(), key=lambda r: -r["no"]):
                f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
        tmp.replace(_path(day, tag))


def load_titles():
    """전체 제목 → {no: row}"""
    out = {}
    for p in sorted(Path(TITLES_DIR).glob("*.jsonl.gz")):   # 구간별 파일(YYYY-MM-DD.sN.jsonl.gz)까지 전부 합침
        out.update(_read_file(p))
    return out


class Lister:
    def __init__(self, cfg):
        self.cfg = cfg
        self.client = Client(cfg)
        self.gid = cfg["gallery_id"]
        self.app = None   # PC 목록이 막히면(403) 이 실행 동안 앱 API 목록으로 바꿔 받는다 (2026-12-31, crawl.AppClient)

    def page(self, n):
        if self.app is None:
            try:
                rows, _ = self.client.fetch({"id": self.gid, "list_num": 100, "page": n})
            except Blocked as e:
                if self.client.requests > 1:
                    raise  # 쪽 크기가 달라(PC 100·앱 30) 중간에 바꾸면 쪽 번호가 어긋남 → 다음 실행에서 처음부터 모바일
                print(f"  PC 목록 막힘({e}) → 앱 API 목록으로 받음", file=sys.stderr, flush=True)
                self.app = AppClient(self.cfg)
        if self.app is not None:
            rows = self.app.list_page(self.gid, n)
        if len(rows) >= 10:
            # 고정글 등 번호가 동떨어진 글 제거 (한 페이지 글번호는 보통 수백 안쪽으로 붙어 있음)
            mid = sorted(r["no"] for r in rows)[len(rows) // 2]
            rows = [r for r in rows if abs(r["no"] - mid) < 20000]
        return rows


def run(max_minutes=None, verbose=False):
    cfg = load_config()
    fc = cfg["fullcrawl"]
    max_minutes = max_minutes or fc["minutes_per_run"]
    deadline = time.time() + max_minutes * 60
    st = read_json(FULL_STATE, {})
    if not st:
        st = {"cutoff": fc["cutoff"], "page": 1, "cursor": None, "newest": None, "done": False, "pages_done": 0}
    L = Lister(cfg)
    stats = {"pages": 0, "rows": 0, "new": 0}
    buf = []

    try:
        # 1) 초기 수집 이후라면: 최신 글 증분
        if st["done"]:
            buf, n = [], 1
            while time.time() < deadline:
                rows = L.page(n)
                fresh = [r for r in rows if r["no"] > (st["newest"] or 0)]
                buf += fresh
                stats["pages"] += 1
                # 지난번 최신 글을 만난 페이지에서 멈춘다. 단 새 글 사이에 번호가 작은 글이 한두 개 끼는 일이
                # 있어서(2026-12-01: 3·5페이지에서 일찍 멈춰 17~22시·4~7시 글 약 1,100개를 놓침)
                # 페이지의 절반 이상이 이미 본 글일 때만 멈춘다 (경계 페이지 다음 한 장을 더 볼 뿐)
                if not rows or (len(rows) - len(fresh)) * 2 >= len(rows):
                    break
                n += 1
            if buf:
                save_rows(buf)
                st["newest"] = max(r["no"] for r in buf)
                stats["new"] = len(buf)
            write_json(FULL_STATE, st)
            print(f"전체 제목 증분: 새 글 {stats['new']}개, {stats['pages']}페이지")
            return stats

        # 2) 초기 수집: cursor(지금까지 본 가장 작은 글번호) 아래로 계속
        n = st["page"]
        while time.time() < deadline:
            rows = L.page(n)
            stats["pages"] += 1
            if not rows:
                print(f"  {n}페이지가 비어 있음 → 끝으로 판단", flush=True)
                st["done"] = True
                break
            if st["newest"] is None:
                st["newest"] = rows[0]["no"]
                print(f"  시작: 1페이지 #{rows[0]['no']} {rows[0]['date']} ~ #{rows[-1]['no']} {rows[-1]['date']}", flush=True)
            bottom = rows[-1]["no"]
            cur = st["cursor"]
            if verbose:
                print(f"  p{n}: {len(rows)}개 #{rows[0]['no']}~#{bottom} {rows[-1]['date']} cursor={st['cursor']}", flush=True)
            if cur is not None and bottom >= cur:
                # 새 글 때문에 밀려서 이미 본 구간 → 다음 페이지로 (밀린 만큼 건너뛰기)
                n += max(1, (sum(1 for r in rows if r["no"] >= cur)) // 100)
                continue
            new = [r for r in rows if cur is None or r["no"] < cur]
            keep = [r for r in new if r["date"][:10] >= st["cutoff"]]
            buf += keep
            stats["rows"] += len(keep)
            st["cursor"] = min(r["no"] for r in rows) if cur is None else min(cur, min(r["no"] for r in rows))
            st["page"] = n + 1
            st["pages_done"] = st.get("pages_done", 0) + 1
            st["oldest_date"] = rows[-1]["date"][:10]
            if len(keep) < len(new):
                st["done"] = True
                print(f"  기준일 {st['cutoff']} 도달 → 초기 수집 완료", flush=True)
                break
            if len(buf) >= 2000:
                save_rows(buf)
                buf = []
                write_json(FULL_STATE, st)
            if stats["pages"] % 20 == 0:
                print(f"  {n}페이지 · 현재 {st['oldest_date']} (목표 {st['cutoff']}) · 이번 실행 {stats['rows']:,}개", flush=True)
            if stats["pages"] == 20 and buf:
                save_rows(buf)
                buf = []
                write_json(FULL_STATE, st)
                checkpoint(f"전체 제목 수집 ~{st['oldest_date']} (첫 저장)", force=True, report=False)
            checkpoint(f"전체 제목 수집 ~{st['oldest_date']}", report=False)
            n += 1
    except Blocked as e:
        print(f"❌ 디시 차단 신호: {e} → 저장 후 중단", file=sys.stderr)
        stats["blocked"] = str(e)
    except RuntimeError as e:
        print(f"⚠️ 접속 실패: {e} → 저장 후 중단", file=sys.stderr)
        stats["error"] = str(e)
    finally:
        if buf:
            save_rows(buf)
        st["last_run"] = now_kst().strftime("%Y-%m-%d %H:%M")
        write_json(FULL_STATE, st)
    print(f"전체 제목 수집: 이번 {stats['pages']}페이지 {stats['rows']:,}개 · 진행 {st.get('oldest_date')} · "
          f"{'완료' if st['done'] else '진행 중'}")
    return stats


SEG_DIR = FULL_STATE.parent / "fullcrawl"


def _seg_path(k):
    return SEG_DIR / f"seg{k}.json"


def find_page(L, pred, lo=1, hi=20000):
    """pred(rows)가 처음 True가 되는 페이지를 이진 탐색 (페이지 번호가 클수록 오래된 글)"""
    while lo < hi:
        mid = (lo + hi) // 2
        rows = L.page(mid)
        if not rows or pred(rows):
            hi = mid
        else:
            lo = mid + 1
    return lo


def init_segments(n):
    """남은 구간(현재 진행 위치 ~ 기준일)을 글번호로 n등분"""
    cfg = load_config()
    L = Lister(cfg)
    st = read_json(FULL_STATE, {})
    cutoff = cfg["fullcrawl"]["cutoff"]
    top = st.get("cursor")
    if top is None:
        top = L.page(1)[0]["no"] + 1
        st["newest"] = top - 1
    p = find_page(L, lambda rows: rows[-1]["date"][:10] < cutoff)
    bottom = L.page(p)[-1]["no"]
    step = (top - bottom) // n
    SEG_DIR.mkdir(parents=True, exist_ok=True)
    segs = []
    for k in range(n):
        upper = top - k * step
        lower = top - (k + 1) * step if k < n - 1 else None
        seg = {"k": k, "upper": upper, "lower": lower, "cursor": upper, "page": None,
               "cutoff": cutoff, "done": False, "rows": 0}
        write_json(_seg_path(k), seg)
        segs.append(seg)
    st["segments"] = n
    write_json(FULL_STATE, st)
    print(f"구간 나눔: #{top} ~ #{bottom} (기준일 {cutoff}, {p}페이지 부근) → {n}개")
    for g in segs:
        print(f"  구간{g['k']}: #{g['upper']} 아래 ~ {('#' + str(g['lower'])) if g['lower'] else cutoff}")
    return segs


def run_segment(k, max_minutes=None, verbose=False):
    cfg = load_config()
    max_minutes = max_minutes or cfg["fullcrawl"]["minutes_per_run"]
    deadline = time.time() + max_minutes * 60
    seg = read_json(_seg_path(k), None)
    if not seg:
        print(f"구간{k} 없음")
        return {}
    if seg["done"]:
        print(f"구간{k} 이미 완료")
        return {"done": True}
    L = Lister(cfg)
    tag = f"s{k}"
    stats = {"pages": 0, "rows": 0}
    buf = []
    try:
        if not seg["page"]:
            seg["page"] = find_page(L, lambda rows: rows[-1]["no"] < seg["cursor"])
            print(f"구간{k}: #{seg['cursor']} 위치 = {seg['page']}페이지", flush=True)
        n = seg["page"]
        while time.time() < deadline:
            rows = L.page(n)
            stats["pages"] += 1
            if not rows:
                seg["done"] = True
                break
            cur = seg["cursor"]
            if verbose:
                print(f"  구간{k} p{n}: #{rows[0]['no']}~#{rows[-1]['no']} {rows[-1]['date']} cursor={cur}", flush=True)
            if rows[-1]["no"] >= cur:              # 새 글 때문에 밀려서 이미 본 구간
                n += 1
                continue
            new = [r for r in rows if r["no"] < cur]
            keep = [r for r in new if (seg["lower"] is None or r["no"] >= seg["lower"]) and r["date"][:10] >= seg["cutoff"]]
            buf += keep
            stats["rows"] += len(keep)
            seg["cursor"] = min(cur, rows[-1]["no"])
            seg["page"] = n + 1
            seg["rows"] = seg.get("rows", 0) + len(keep)
            seg["oldest_date"] = rows[-1]["date"][:10]
            if len(keep) < len(new):               # 구간 아래 끝(또는 기준일) 도달
                seg["done"] = True
                break
            if len(buf) >= 2000 or stats["pages"] == 20:
                save_rows(buf, tag)
                buf = []
                write_json(_seg_path(k), seg)
                checkpoint(f"전체 제목 구간{k} ~{seg['oldest_date']}", force=stats["pages"] == 20, report=False)
            if stats["pages"] % 20 == 0:
                print(f"  구간{k} {n}페이지 · {seg['oldest_date']} · 이번 {stats['rows']:,}개", flush=True)
            checkpoint(f"전체 제목 구간{k} ~{seg['oldest_date']}", report=False)
            n += 1
    except (Blocked, RuntimeError) as e:
        print(f"❌ 구간{k} 중단: {e}", file=sys.stderr)
        stats["error"] = str(e)
    finally:
        if buf:
            save_rows(buf, tag)
        seg["last_run"] = now_kst().strftime("%Y-%m-%d %H:%M")
        write_json(_seg_path(k), seg)
    # 모든 구간이 끝나면 전체 상태도 완료로
    segs = [read_json(_seg_path(i), {}) for i in range(read_json(FULL_STATE, {}).get("segments", 0))]
    if segs and all(g.get("done") for g in segs):
        st = read_json(FULL_STATE, {})
        st["done"] = True
        write_json(FULL_STATE, st)
    print(f"구간{k}: 이번 {stats['pages']}페이지 {stats['rows']:,}개 · 진행 {seg.get('oldest_date')} · {'완료' if seg['done'] else '진행 중'}")
    return stats


def fill_gaps(min_gap=40, recent_days=10):
    """저장된 제목에서 글번호가 크게 빈 구간을 찾아 그 부분만 다시 받는다.
    평소 삭제로 생기는 번호 틈은 40 안쪽이라(2026-12-01 전체 기준 40 넘는 틈 4개뿐) 40 넘으면 수집 구멍으로 본다.
    오래된 틈(대량 삭제)은 이미 다시 받아 봤으니 최근 며칠 것만 본다 (전에는 300 넘는 것만 → 2.5시간 144개 구멍을 못 채움)"""
    t = load_titles()
    nos = sorted(t)
    since = str(now_kst().date() - timedelta(days=recent_days))
    gaps = [(nos[i], nos[i + 1]) for i in range(len(nos) - 1)
            if nos[i + 1] - nos[i] > min_gap and t[nos[i + 1]]["date"][:10] >= since]
    print(f"빈 구간 {len(gaps)}개: {gaps}")
    L = Lister(load_config())
    total = 0
    for lo, hi in gaps:
        n = find_page(L, lambda rows: rows[-1]["no"] < hi)
        got = []
        for _ in range(60 if L.app is None else 200):   # 앱 목록은 한 쪽 30개라 더 많이 넘김
            rows = L.page(n)
            if not rows:
                break
            got += [r for r in rows if lo < r["no"] < hi]
            if rows[-1]["no"] <= lo:
                break
            n += 1
        save_rows(got, "gap")
        total += len(got)
        print(f"  #{lo}~#{hi}: {len(got)}개 채움 (실제 글이 없으면 삭제된 글)")
    print(f"채운 글 {total}개")


def probe(depth_pages):
    """깊은 페이지 접근 테스트: 1페이지와 depth 페이지를 받아 비교"""
    L = Lister(load_config())
    a = L.page(1)
    b = L.page(depth_pages)
    print(f"1페이지: {len(a)}개 #{a[0]['no'] if a else '-'} {a[0]['date'] if a else ''}")
    print(f"{depth_pages}페이지: {len(b)}개 #{b[0]['no'] if b else '-'} {b[0]['date'] if b else ''}")
    ok = bool(a and b and b[0]["no"] < a[-1]["no"])
    print("✅ 깊은 페이지 접근 가능" if ok else "❌ 깊은 페이지 접근 불가")
    return ok


def quick_test():
    """1·2페이지만 받아서 그대로 출력 (저장 안 함)"""
    L = Lister(load_config())
    for n in (1, 2):
        t = time.time()
        rows = L.page(n)
        print(f"[{n}페이지] {len(rows)}개, {time.time() - t:.1f}초")
        for r in rows[:3] + rows[-2:]:
            print(f"   #{r['no']} {r['date']} {r['title'][:30]}")
    import os
    os.environ.pop("GITHUB_ACTIONS", None)   # 커밋 안 함
    print("--- 수집 로직 1분 ---")
    run(max_minutes=1, verbose=True)
    print("상태:", read_json(FULL_STATE, {}))
    print("날짜 파일:", sorted(p.name for p in Path(TITLES_DIR).glob("*.gz")))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "fillgaps":
        fill_gaps()
        sys.exit(0)
    if len(sys.argv) > 2 and sys.argv[1] == "init":
        init_segments(int(sys.argv[2]))
        sys.exit(0)
    if len(sys.argv) > 2 and sys.argv[1] == "seg":
        st = read_json(FULL_STATE, {})
        if st.get("done"):
            if sys.argv[2] == "0":
                run()          # 전부 끝났으면 0번 작업이 새 글 증분만
            sys.exit(0)
        run_segment(int(sys.argv[2]), verbose=len(sys.argv) > 3)
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] == "segtest":
        import os
        os.environ.pop("GITHUB_ACTIONS", None)
        init_segments(3)
        for k in range(3):
            run_segment(k, max_minutes=0.15, verbose=True)
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        quick_test()
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] == "probe":
        sys.exit(0 if probe(int(sys.argv[2]) if len(sys.argv) > 2 else 15000) else 1)
    run()
