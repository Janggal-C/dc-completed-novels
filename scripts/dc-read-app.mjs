// 갤 글 본문·댓글을 디시 앱 API로 읽어 출력한다 (점검용 — scripts/gallbody.py 대신).
// 2026-12-31: 모바일 글 주소도 파이썬 요청에 Cloudflare 확인 페이지(403)라 앱 API(gall_view_new·댓글 목록)로 읽는다.
// 사용: bun scripts/dc-read-app.mjs 글번호 [글번호 ...]   (워크플로 gallbody.yml)
// 사람 확인이 나오면 멈춘다(우회하지 않음). 작성자 이름은 출력하지 않는다.
import {DCInside, CaptchaRequiredError} from "@green-1052/dcinside.js";
const dc = new DCInside();
const sleep = ms => new Promise(r => setTimeout(r, ms));
const ent = t => t.replace(/&nbsp;/g, " ").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&");
// 본문이 엔티티로 한 번 감싸여 오기도 해서 엔티티를 먼저 풀고 태그를 지운 뒤 한 번 더 푼다
const text = h => ent(ent(String(h ?? "")).replace(/<br\s*\/?>/gi, " ").replace(/<[^>]+>/g, " ")).replace(/ - dc (official )?App/g, "").replace(/\s+/g, " ").trim();
const links = h => [...ent(String(h ?? "")).matchAll(/https?:\/\/[^\s"'<>]+/g)].map(m => m[0]).filter(u => !/dcinside\.(com|co\.kr)|dcimg/.test(u));
for (const [k, no] of process.argv.slice(2).entries()) {
  if (k) await sleep(2500);
  try {
    let a;
    // 2027-01-01: 첫 글에서 기기 등록(GCM)이 한 번 실패해 그 글을 못 읽었음 → 삭제된 글이 아니면 10초 뒤 두 번 더 시도
    for (let t = 0; ; t++) {
      try { a = await dc.articles.read("genrenovel", +no); break; }
      catch (e) { if (e instanceof CaptchaRequiredError || t >= 2 || /삭제|존재하지/.test(e.message)) throw e; await sleep(10000); }
    }
    const vi = a.view_info ?? {}, vm = a.view_main ?? {};
    console.log(`== ${no} ${ent(String(vi.subject ?? ""))} (${vi.date_time ?? ""})`);
    console.log(text(vm.memo).slice(0, 1500));
    const ls = [...new Set(links(vm.memo))];
    if (ls.length) console.log("  링크:", ls.slice(0, 8).join(" "));
    try {
      const c = await dc.comments.list("genrenovel", +no);
      for (const x of (c.comment_list ?? []).slice(0, 40)) {
        const t = text(x.comment_memo);
        if (t && !/^<?dccon|^\s*$/.test(t)) console.log(`  ㄴ ${t.slice(0, 200)}`);
      }
    } catch (e) { console.log(`  (댓글 오류 ${e.message})`); }
  } catch (e) {
    if (e instanceof CaptchaRequiredError) { console.log("사람 확인 요구 → 멈춤"); process.exit(3); }
    console.log(`== ${no} (오류 ${e.message})`);
  }
  console.log();
}
