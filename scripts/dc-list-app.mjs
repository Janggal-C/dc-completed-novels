// 디시 앱 API로 갤 글 목록을 받아 한 줄에 글 하나씩 JSON으로 출력한다 (제목 수집용).
// 2026-12-31: PC 목록이 GitHub 서버에 403, 모바일 목록은 Cloudflare 확인 페이지 → 앱 API 목록(gall_list_new.php)으로 받는다.
// 사용: bun scripts/dc-list-app.mjs <갤id> <시작쪽> <끝쪽> [멈출 글번호]
//   멈출 글번호를 주면 그 번호 이하 글이 쪽의 절반 이상이면 멈춘다(증분).
// 출력: {"page":n,"no":..,"date":"YYYY-MM-DD HH:MM:SS","title":..,"wkey":..,"replies":..} — wkey는 파이썬 쪽에서 바로 해시함
// 사람 확인(CaptchaRequiredError)이 나오면 멈춘다(우회하지 않음). 기기 정보는 DC_DEVICE(JSON) 있으면 재사용.
import {DCInside, CaptchaRequiredError} from "@green-1052/dcinside.js";
import fs from "node:fs";

const [gid, p0 = "1", p1 = "1", stopNo = "0"] = process.argv.slice(2);
const devPath = process.env.DC_DEVICE_FILE;
let creds;
try { if (devPath && fs.existsSync(devPath)) creds = JSON.parse(fs.readFileSync(devPath, "utf8")); } catch {}
const dc = new DCInside(creds ? {credentials: creds} : {});
const sleep = ms => new Promise(r => setTimeout(r, ms));
const pad = n => String(n).padStart(2, "0");

function dateOf(it) {
  const s = String(it.date_time ?? it.date ?? "").trim();
  let m = s.match(/^(\d{4})[.\-](\d{2})[.\-](\d{2})$/);   // 지난 날 글: '2026.12.30' (2026-12-31 확인)
  if (m) return `${m[1]}-${m[2]}-${m[3]} 00:00:00`;
  m = s.match(/^(\d{4})[.\-](\d{2})[.\-](\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?/);
  if (m) return `${m[1]}-${m[2]}-${m[3]} ${m[4]}:${m[5]}:${m[6] ?? "00"}`;
  m = s.match(/^(\d{2})[.\-](\d{2})[.\-](\d{2})?[ ]?(\d{2}):(\d{2})/);
  if (m) return `20${m[1]}-${m[2]}-${m[3]} ${m[4]}:${m[5]}:00`;
  const k = new Date(Date.now() + 9 * 3600e3);
  m = s.match(/^(\d{1,2}):(\d{2})$/);
  if (m) return `${k.getUTCFullYear()}-${pad(k.getUTCMonth() + 1)}-${pad(k.getUTCDate())} ${pad(m[1])}:${m[2]}:00`;
  m = s.match(/^(\d{2})\.(\d{2})$/);
  if (m) {
    const y = (+m[1] * 100 + +m[2]) <= ((k.getUTCMonth() + 1) * 100 + k.getUTCDate()) ? k.getUTCFullYear() : k.getUTCFullYear() - 1;
    return `${y}-${m[1]}-${m[2]} 00:00:00`;
  }
  return "";
}

let printedRaw = process.env.DC_LIST_DEBUG === "1";
for (let page = +p0; page <= +p1; page++) {
  let res;
  for (let a = 0; ; a++) {
    try { res = await dc.articles.list({gallery: gid, page}); break; }
    catch (e) {
      if (e instanceof CaptchaRequiredError) { console.error("사람 확인 요구 → 멈춤"); process.exit(3); }
      if (a >= 3) { console.error(`쪽 ${page} 실패: ${e.message}`); process.exit(2); }
      console.error(`쪽 ${page} 오류(${e.message}), 재시도`); await sleep(10000 * (a + 1));
    }
  }
  if (devPath && !creds) { try { fs.writeFileSync(devPath, JSON.stringify(dc.auth.exportCredentials())); creds = 1; } catch {} }
  const items = (res.gall_list ?? []).filter(it => it.no && !/notice|공지/i.test(String(it.notice ?? it.headtext ?? "")) );
  if (printedRaw && items[0]) {
    // 필드 이름·날짜 형식만 보여 준다(작성자 값은 안 찍음)
    const it = items[0];
    console.error("필드:", Object.keys(it).join(","), "| date_time:", it.date_time, "| 끝 글 date_time:", items[items.length-1].date_time);
    printedRaw = false;
  }
  if (!items.length) break;
  let old = 0, bad = 0;
  for (const it of items) {
    if (!dateOf(it)) { if (!bad++) console.error(`쪽 ${page}: 날짜 형식 모름 '${it.date_time}'`); }
    const no = +it.no;
    if (+stopNo && no <= +stopNo) old++;
    const wkey = String(it.user_id || it.ip || it.name || "");
    console.log(JSON.stringify({page, no, date: dateOf(it), title: String(it.subject ?? ""), wkey, replies: +(it.total_comment ?? 0) || 0}));
  }
  if (+stopNo && old * 2 >= items.length) break;
  await sleep(1500 + Math.random() * 1500);
}
