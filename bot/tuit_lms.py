"""OneID/QR orqali TUIT LMS'ga kirish va login qilingandan keyingi
ma'lumotlarni (fanlar, vazifalar, NB) yig'ish.

Mantiq ``tuit_lms_qr_ui.py`` desktop dasturidagi Playwright kodidan olingan,
lekin bot to'liq asyncio ustida ishlagani uchun ``playwright.async_api``ga
o'tkazilgan.

DIQQAT — "NB" bo'limi: TUIT sahifasida "NB" uchun aniq endpoint hali birga
tekshirilmagan. Hozircha ``extract_nb_items`` davomat (attendance) yozuvlarini
NB o'rniga vaqtinchalik ishlatadi, shunda bot to'liq ishlaydi va keyinchalik
haqiqiy manba topilganda faqat shu funksiyani almashtirish kifoya qiladi.
Xuddi shunday, ``extract_tasks`` amaliy/ma'ruza turini qator matnidan taxmin
qiladi (aniq maydon nomi tasdiqlangach to'g'rilanadi).
"""

from __future__ import annotations

import asyncio
import json
import mimetypes
import re
from collections.abc import Awaitable, Callable
from io import BytesIO
from typing import Any

from PIL import Image
from playwright.async_api import BrowserContext, Page

from . import browser_pool

QR_IMAGE_SIZE = 480
QR_IMAGE_PADDING = 28


def _prettify_qr_image(png: bytes) -> bytes:
    """QR skrinshotini (odatda sahifadagi juda kichik o'lchamda olingan)
    kattalashtirib, atrofiga oq hoshiya qo'shib, Telegram'da chiroyli
    ko'rinadigan qilib qaytadan chizadi."""
    try:
        img = Image.open(BytesIO(png)).convert("RGB")
    except Exception:
        return png
    inner = QR_IMAGE_SIZE - 2 * QR_IMAGE_PADDING
    img = img.resize((inner, inner), Image.NEAREST)
    canvas = Image.new("RGB", (QR_IMAGE_SIZE, QR_IMAGE_SIZE), "white")
    canvas.paste(img, (QR_IMAGE_PADDING, QR_IMAGE_PADDING))
    out = BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()

LOGIN_URL = "https://lms.tuit.uz/auth/login"
MY_COURSES_URL = "https://lms.tuit.uz/student/my-courses"

COLLECT_SCRIPT = r"""
async (requestedSemesterId) => {
  const clean = (v) => (v || '').replace(/\s+/g, ' ').trim();
  const getText = (el) => clean(el ? el.textContent : '');
  const isLoginUrl = (u) => /\/auth\/login|id\.egov\.uz/i.test(u || '');
  const getPage = async (url) => {
    try {
      const r = await fetch(url, {credentials: 'include'});
      return {status: r.status, url: r.url, text: await r.text()};
    } catch (e) {
      return {status: 0, url: '', text: ''};
    }
  };
  const parseDoc = (html) => new DOMParser().parseFromString(html, 'text/html');
  const unauth = (p) => p.status === 401 || p.status === 403 || isLoginUrl(p.url);

  const home = await getPage('/student/my-courses');
  // Faqat fetch natijasiga qaraymiz: sahifaning o'zi ataylab /auth/login'da
  // ochiladi, shuning uchun location.href login belgisi EMAS.
  if (unauth(home)) {
    return {authenticated: false, reason: 'Sessiya tugagan yoki login talab qilinyapti.'};
  }
  const homeDoc = parseDoc(home.text);

  let semesterId = '';
  let semester = '';
  const selected = homeDoc.querySelector('select option:checked, select option[selected]');
  if (selected) {
    semesterId = selected.value || '';
    semester = getText(selected);
  }
  if (!semesterId) {
    const m = home.text.match(/semester_id\s*[:=]\s*["']?(\d+)/i) || home.text.match(/semesterId\s*[:=]\s*["']?(\d+)/i);
    if (m) semesterId = m[1];
  }
  if (requestedSemesterId) {
    semesterId = requestedSemesterId;
    const chosen = homeDoc.querySelector('select option[value="' + requestedSemesterId.replace(/"/g, '\\"') + '"]');
    if (chosen) semester = getText(chosen);
  }

  const courseResp = await getPage('/student/my-courses/data?semester_id=' + encodeURIComponent(semesterId) + '&draw=1&start=0&length=500');
  if (unauth(courseResp)) return {authenticated: false, reason: 'Sessiya tugagan.'};
  let courseJson = {data: []};
  try { courseJson = JSON.parse(courseResp.text); } catch (_) {
    return {authenticated: false, reason: 'Fanlar ro\'yxati o\'qilmadi (sessiya tugagan bo\'lishi mumkin).'};
  }
  const attResp = await getPage('/student/attendance/data?semester_id=' + encodeURIComponent(semesterId) + '&draw=1&start=0&length=1000');
  let attendanceJson = {data: [], recordsTotal: 0};
  let attendanceOk = false;
  try {
    attendanceJson = JSON.parse(attResp.text);
    attendanceOk = attResp.status === 200 && Array.isArray(attendanceJson.data);
  } catch (_) {}
  const allAttendance = Array.isArray(attendanceJson.data) ? attendanceJson.data : [];
  const courses = Array.isArray(courseJson.data) ? courseJson.data : [];

  // ---- Vazifalar jadvali: ustunlarni sarlavha bo'yicha aniqlaymiz.
  const COLS = {
    kind: /дарс\s*тури|dars\s*turi|тип\s*занят|вид/i,
    teacher: /ўқитувчи|укитувчи|o.qituvchi|преподав|учител/i,
    deadline: /муддат|muddat|срок|deadline/i,
    grade: /балл|ball|баҳо|baho|оценк/i,
    file: /файл|fayl|file/i,
    title: /топшири|topshiri|задани|вазифа|vazifa/i,
  };
  const parseTasks = (doc) => {
    const tables = [...doc.querySelectorAll('table')];
    const table = doc.querySelector('#simple-table1') || doc.querySelector('table.sc-table')
      || tables.find(t => /топшири|topshiri|муддат|muddat/i.test(getText(t.querySelector('thead') || t)));
    if (!table) return {ok: false, items: []};
    const headCells = [...table.querySelectorAll('thead th, thead td')];
    const idx = {};
    headCells.forEach((th, i) => {
      const t = getText(th);
      for (const [key, re] of Object.entries(COLS)) {
        if (idx[key] === undefined && re.test(t)) {
          if (key === 'title' && COLS.deadline.test(t)) continue;
          idx[key] = i; break;
        }
      }
    });
    const width = headCells.length || 6;
    const fallback = {kind: 0, teacher: 1, title: 2, deadline: 3, grade: 4, file: 5};
    for (const k of Object.keys(fallback)) if (idx[k] === undefined && fallback[k] < width) idx[k] = fallback[k];

    const items = [];
    let carry = [];
    const bodyRows = table.tBodies.length ? [...table.tBodies].flatMap(b => [...b.rows]) : [...table.rows].slice(1);
    for (let rIdx = 0; rIdx < bodyRows.length; rIdx++) {
      const row = bodyRows[rIdx];
      const cls = row.className || '';
      if (/criteria/i.test(cls)) continue;            // baholash mezoni qatorlari — vazifa emas
      let cells = [...row.cells];
      if (!cells.length) continue;
      if (cells.length === 1 && cells[0].colSpan > 1) continue;  // "ma'lumot yo'q" kabi qatorlar
      // rowspan bo'lsa (masalan "Dars turi"), chap ustunlar oldingi qatordan olinadi
      if (cells.length < width && carry.length === width) {
        cells = carry.slice(0, width - cells.length).concat(cells);
      }
      carry = cells;
      const cellAt = (k) => (idx[k] !== undefined ? cells[idx[k]] : null);
      const sampleLinks = [...row.querySelectorAll('a[href*="/uploads/samples/"]')].map(a => ({name: getText(a) || 'Topshiriq fayli', url: a.href}));
      const myLinks = [...row.querySelectorAll('a[href*="/uploads/activities/"]')].map(a => ({name: getText(a) || 'Mening faylim', url: a.href}));
      const otherLinks = [...row.querySelectorAll('a[href]')]
        .filter(a => !/\/uploads\/(samples|activities)\//.test(a.href) && /\/uploads\//.test(a.href))
        .map(a => ({name: getText(a) || 'Fayl', url: a.href}));
      const idEl = row.querySelector('[data-id]');
      const titleCell = cellAt('title');
      let title = '';
      if (titleCell) {
        const c = titleCell.cloneNode(true);
        c.querySelectorAll('a, button, .badge, .btn').forEach(x => x.remove());
        title = getText(c);
      }
      if (!title && sampleLinks.length) title = sampleLinks[0].name;
      const kindText = getText(cellAt('kind'));
      const deadline = getText(cellAt('deadline'));
      const gradeText = getText(cellAt('grade'));
      if (!title && !deadline && !sampleLinks.length && !idEl) continue;
      items.push({
        order_index: rIdx,
        task_id: idEl ? (idEl.getAttribute('data-id') || '') : '',
        kind_text: kindText,
        teacher: getText(cellAt('teacher')),
        title,
        deadline,
        grade_text: gradeText,
        sample_files: sampleLinks,
        my_files: myLinks,
        other_files: otherLinks,
      });
    }
    return {ok: true, items};
  };

  const parsePlan = (doc) => {
    const plan = [];
    for (const pane of doc.querySelectorAll('.tab-pane')) {
      const kind = pane.id || 'other';
      for (const item of pane.querySelectorAll('.cal-item')) {
        const resources = [...item.querySelectorAll('a.cal-res')].map(a => ({
          name: getText(a.querySelector('.cal-res-name')) || getText(a),
          url: a.href || ''
        }));
        const title = getText(item.querySelector('.cal-title'));
        const date = getText(item.querySelector('.cal-date'));
        const number = getText(item.querySelector('.cal-num'));
        if (title || date) plan.push({kind, number, title, date, resources});
      }
    }
    return plan;
  };

  // Har bir fan sahifalari PARALLEL olinadi — ketma-ketga qaraganda ancha tez.
  const output = await Promise.all(courses.map(async (c) => {
    const courseId = c.id || c.course_id || c.courseId;
    const subjectId = c.subject_id || c.subjectId;
    const [cal, taskPage] = await Promise.all([
      getPage('/student/calendar/' + courseId),
      getPage('/student/my-courses/show/' + courseId),
    ]);
    const tasks = (taskPage.status === 200 && !isLoginUrl(taskPage.url))
      ? parseTasks(parseDoc(taskPage.text)) : {ok: false, items: []};
    return {
      course_id: courseId,
      subject_id: subjectId,
      subject: c.subject || c.name || 'Nomaʼlum fan',
      streams: c.streams || '',
      teachers: c.teachers || '',
      failed: !!c.failed,
      summary_attendance: Number(c.attendance || 0),
      attendance: allAttendance.filter(a => String(a.subject_id) === String(subjectId)),
      task_items: tasks.items,
      tasks_ok: tasks.ok,
      plan: cal.status === 200 ? parsePlan(parseDoc(cal.text)) : [],
    };
  }));

  return {
    authenticated: true,
    semester_id: String(semesterId),
    semester: semester || 'Joriy semestr',
    attendance_total: Number(attendanceJson.recordsTotal || allAttendance.length || 0),
    attendance_ok: attendanceOk,
    courses: output,
    collected_at: new Date().toISOString()
  };
}
"""

LIST_SEMESTERS_SCRIPT = r"""
async () => {
  const clean = (v) => (v || '').replace(/\s+/g, ' ').trim();
  const getText = (el) => clean(el ? el.textContent : '');
  const r = await fetch('/student/my-courses', {credentials: 'include'});
  if (r.status === 401 || r.status === 403 || /auth\/login/i.test(location.pathname)) {
    return {authenticated: false};
  }
  const doc = new DOMParser().parseFromString(await r.text(), 'text/html');
  const select = doc.querySelector('select');
  const options = select
    ? [...select.querySelectorAll('option')].map(o => ({id: o.value, label: getText(o)})).filter(o => o.id)
    : [];
  const selected = select ? select.querySelector('option:checked, option[selected]') : null;
  return {
    authenticated: true,
    options,
    current_id: selected ? (selected.value || '') : ''
  };
}
"""


class LmsLogin:
    """Bitta login urinishi: umumiy puldan yengil context oladi, QR
    skrinshotlarini beradi."""

    def __init__(self) -> None:
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._pinned = False

    async def __aenter__(self) -> "LmsLogin":
        return await self.open()

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()

    async def open(self) -> "LmsLogin":
        browser_pool.pin()
        self._pinned = True
        try:
            self._context = await browser_pool.new_context()
            self._page = await self._context.new_page()
            self._page.set_default_timeout(15000)
            await self._page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=45000)
        except BaseException:
            # Sahifa ochilmasa ham brauzer context'i va "pin" oqib ketmasin.
            await self.close()
            raise
        return self

    async def close(self) -> None:
        if self._context:
            try:
                await self._context.close()
            except Exception:
                pass
            self._context = None
        if getattr(self, "_pinned", False):
            self._pinned = False
            browser_pool.unpin()

    # ------------------------------------------------ login/parol va telefon

    async def goto_oneid(self, tab_patterns: list[str]) -> None:
        """TUIT login sahifasidan OneID'ga o'tib, kerakli tabni ochadi."""
        if "id.egov.uz" not in self._page.url:
            # start_qr ham OneID tugmasini bosadi (QR tabiga o'tadi) — keyin tabni almashtiramiz.
            await self.start_qr()
        await self._click_text(tab_patterns)
        await self._page.wait_for_timeout(1200)

    async def _visible(self, selector: str) -> bool:
        loc = self._page.locator(selector)
        try:
            return await loc.count() > 0 and await loc.first.is_visible()
        except Exception:
            return False

    async def _page_error(self) -> str:
        """OneID sahifasidagi xato matni (noto'g'ri parol, kod va h.k.)."""
        for sel in ("[role=alert]", ".MuiAlert-message", ".Mui-error.MuiFormHelperText-root",
                    ".MuiFormHelperText-root.Mui-error", ".Toastify__toast-body", ".notistack-Snackbar",
                    ".error-message", ".invalid-feedback"):
            loc = self._page.locator(sel)
            try:
                for i in range(min(await loc.count(), 5)):
                    item = loc.nth(i)
                    if await item.is_visible():
                        text = " ".join((await item.inner_text() or "").split())
                        if text:
                            return text[:200]
            except Exception:
                continue
        return ""

    async def _await_outcome(self, ignore: tuple[str, ...] = (), timeout: float = 30) -> tuple[str, str]:
        """Yuborishdan keyingi natija: ("ok"|"2fa"|"otp"|"error"|"timeout", xabar)."""
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        await self._page.wait_for_timeout(1200)
        while loop.time() < end:
            if self.is_logged_in():
                return "ok", ""
            if "2fa" not in ignore and await self._visible("input[name=smsCode]"):
                return "2fa", ""
            if "otp" not in ignore and await self._visible("input[name=otpCode]"):
                return "otp", ""
            err = await self._page_error()
            if err:
                return "error", err
            await self._page.wait_for_timeout(700)
        return "timeout", ""

    async def _submit(self, patterns: list[str]) -> None:
        """Forma yuborish: mos tugma -> submit tugma -> Enter (faqat bittasi)."""
        if not await self._click_text(patterns):
            btn = self._page.locator("button[type=submit]:visible")
            if await btn.count():
                await btn.first.click()
            else:
                await self._page.keyboard.press("Enter")

    async def password_login(self, login: str, password: str) -> tuple[str, str]:
        await self.goto_oneid([r"^\s*login\s*$", r"^\s*логин\s*$"])
        await self._page.locator("input[name=login]").fill(login)
        await self._page.locator("input[name=password]").fill(password)
        await self._submit([r"^\s*kirish\s*$", r"^\s*войти\s*$", r"^\s*tizimga kirish\s*$"])
        return await self._await_outcome()

    async def submit_2fa(self, code: str) -> tuple[str, str]:
        field = self._page.locator("input[name=smsCode]")
        await field.fill("")
        await field.press_sequentially(code, delay=60)
        await self._submit([r"tasdiq", r"подтверд", r"^\s*kirish\s*$", r"^\s*войти\s*$", r"davom"])
        return await self._await_outcome(ignore=("2fa",))

    async def phone_send_sms(self, phone9: str) -> tuple[str, str]:
        # Mobile ID tabiga o'tishda bir necha xil matn bo'lishi mumkin
        await self.goto_oneid([
            r"mobile.?id",
            r"телефон",
            r"phone",
            r"sms",
            r"смс",
        ])
        # Maydon nomini bir nechta selector bilan topamiz
        field = None
        for sel in ("input[name=phone]", "input[type=tel]", "input[placeholder*='998' i]",
                    "input[placeholder*='telefon' i]", "input[placeholder*='phone' i]"):
            loc = self._page.locator(sel)
            try:
                if await loc.count() > 0 and await loc.first.is_visible():
                    field = loc.first
                    break
            except Exception:
                continue
        if field is None:
            # Sahifa skrinshotini diagnostika uchun ko'rsatamiz
            err = await self._page_error() or "OneID sahifasi noto'g'ri yuklangan."
            return "error", f"Telefon raqam maydoni topilmadi. {err}"
        await field.click()
        # Avval maydonni tozalaymiz (maska qolmasligi uchun)
        await field.press("Control+a")
        await field.press("Delete")
        await self._page.wait_for_timeout(300)
        # Maskali maydon — fill() maskani buzadi, shuning uchun raqamma-raqam yozamiz.
        await field.press_sequentially(phone9, delay=80)
        await self._page.wait_for_timeout(500)
        # Yuborish: mos tugma, bo'lmasa submit tugma, bo'lmasa Enter — faqat
        # BITTA usul ishlatiladi (aks holda SMS ikki marta so'ralardi).
        await self._submit([r"sms\s*kod", r"kod\s*ol", r"yubor", r"отправ", r"получ", r"davom", r"kirish"])
        return await self._await_outcome()

    async def phone_submit_code(self, code: str) -> tuple[str, str]:
        field = self._page.locator("input[name=otpCode]")
        await field.click()
        await field.press_sequentially(code, delay=70)
        await self._submit([r"tasdiq", r"подтверд", r"^\s*kirish\s*$", r"^\s*войти\s*$", r"davom"])
        return await self._await_outcome(ignore=("otp",))

    async def finish(self) -> dict:
        try:
            await self._page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:
            pass
        return await self.storage_state()

    async def _click_text(self, patterns: list[str]) -> bool:
        pattern = re.compile("|".join(patterns), re.I)
        candidates = self._page.locator("button, a, input[type=button], input[type=submit], [role=button]")
        count = min(await candidates.count(), 80)
        for i in range(count):
            item = candidates.nth(i)
            try:
                if not await item.is_visible():
                    continue
                text = (await item.inner_text() or "") + " " + (await item.get_attribute("value") or "")
                if pattern.search(text):
                    await item.click(timeout=3000)
                    return True
            except Exception:
                continue
        return False

    async def start_qr(self) -> None:
        await self._click_text([r"oneid", r"qr", r"qr.?код", r"qr orqali"])
        try:
            await self._page.wait_for_load_state("domcontentloaded", timeout=5000)
        except Exception:
            pass
        await self._page.wait_for_timeout(1000)
        await self._click_text([r"qr", r"qr.?код", r"scan"])
        await self._page.wait_for_timeout(1500)

    async def screenshot_qr(self) -> bytes | None:
        selectors = [
            "svg[viewBox='0 0 49 49']",
            "svg[width='200'][height='200']",
            "canvas",
            "img[src*='qr' i]",
            "img[alt*='qr' i]",
            "[class*='qr' i] svg",
            "[class*='qr' i] canvas",
            "[class*='qr' i] img",
            "[id*='qr' i] svg",
            "[id*='qr' i] canvas",
            "[id*='qr' i] img",
        ]
        for selector in selectors:
            candidates = self._page.locator(selector)
            count = min(await candidates.count(), 10)
            for i in range(count):
                item = candidates.nth(i)
                try:
                    if await item.is_visible():
                        raw = await item.screenshot(type="png")
                        return _prettify_qr_image(raw)
                except Exception:
                    continue
        return None

    async def refresh_qr(self) -> bool:
        """OneID'da QR muddati tugaganda chiqadigan "yangilash" tugmasini bosadi."""
        clicked = await self._click_text([r"yangila", r"обнов", r"refresh", r"qayta", r"повтор"])
        if clicked:
            await self._page.wait_for_timeout(1500)
        return clicked

    async def screenshot_page(self) -> bytes:
        return await self._page.screenshot(type="png", full_page=True)

    async def page_content(self) -> str:
        return await self._page.content()

    def current_url(self) -> str:
        return self._page.url

    def is_logged_in(self) -> bool:
        url = self._page.url
        return "lms.tuit.uz" in url and ("/student/" in url or "/dashboard" in url)

    async def storage_state(self) -> dict:
        return await self._context.storage_state()


async def run_qr_login(
    on_qr: Callable[[bytes, int], Awaitable[None]],
    on_status: Callable[[int], Awaitable[None]],
    should_cancel: Callable[[], bool],
    on_missing: Callable[[bytes, str, str], Awaitable[None]] | None = None,
    timeout_seconds: int = 300,
    poll_seconds: int = 2,
    status_every: int = 5,
    qr_lifetime: int = 30,
) -> dict | None:
    """QR orqali login jarayonini boshqaradi.

    OneID har bir QR kodni ``qr_lifetime`` (~30) soniya amal qildiradi, so'ng
    yangisini chiqaradi yoki "yangilash" tugmasini ko'rsatadi. Shuning uchun:

    - on_qr(png, seconds_left): QR birinchi marta chiqqanda va OneID uni
      YANGILAGANDA (rasm haqiqatan o'zgarganda) chaqiriladi; ``seconds_left``
      — yangi QR ning to'liq umri (hisoblagich qaytadan boshlanadi).
    - on_status(seconds_left): har ``status_every`` soniyada JORIY QR ning
      qolgan vaqti bilan chaqiriladi (umumiy sessiya vaqti emas!).
    - QR muddati tugab yangisi chiqmasa, "yangilash" tugmasi avtomatik bosiladi.
    - Umumiy oyna ``timeout_seconds`` — shu vaqt ichida QR'lar almashib
      turadi, keyin jarayon yopiladi.
    - Login muvaffaqiyatli bo'lsa ``storage_state`` qaytadi, aks holda None.
    """
    import hashlib

    loop = asyncio.get_running_loop()

    async def report_missing(login: "LmsLogin") -> None:
        if on_missing:
            await on_missing(await login.screenshot_page(), await login.page_content(), login.current_url())

    async def finish(login: "LmsLogin") -> dict:
        try:
            await login._page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:
            pass
        return await login.storage_state()

    async with LmsLogin() as login:
        await login.start_qr()
        png = await login.screenshot_qr()
        if not png:
            await login.refresh_qr()
            png = await login.screenshot_qr()
        if not png:
            if login.is_logged_in():
                return await finish(login)
            await report_missing(login)
            return None

        deadline = loop.time() + timeout_seconds
        last_hash = hashlib.sha1(png).hexdigest()
        qr_born = loop.time()          # joriy QR qachon paydo bo'lgan
        await on_qr(png, qr_lifetime)
        last_status = loop.time()

        def qr_left() -> int:
            return max(0, qr_lifetime - int(loop.time() - qr_born))

        while loop.time() < deadline:
            if should_cancel():
                return None
            if login.is_logged_in():
                return await finish(login)
            await asyncio.sleep(poll_seconds)
            if should_cancel():
                return None
            if login.is_logged_in():
                return await finish(login)

            # QR o'zgarganini har tsiklda tekshiramiz — yangi QR kechikmasdan
            # ko'rsatilsin va hisoblagich aniq bo'lsin.
            fresh = await login.screenshot_qr()
            expired = qr_left() == 0
            if fresh is None or (expired and loop.time() - qr_born > qr_lifetime + poll_seconds * 2):
                # QR yo'qoldi yoki muddati o'tdi-yu, OneID o'zi yangilamadi —
                # "yangilash" tugmasini bosamiz.
                await login.refresh_qr()
                fresh = await login.screenshot_qr()
            if fresh:
                h = hashlib.sha1(fresh).hexdigest()
                if h != last_hash:
                    last_hash = h
                    qr_born = loop.time()
                    last_status = loop.time()
                    await on_qr(fresh, qr_lifetime)
                    continue
            if loop.time() - last_status >= status_every:
                last_status = loop.time()
                await on_status(qr_left())
        return None


async def check_session_valid(storage_state: dict) -> tuple[bool, dict | None]:
    """Sessiya hali kuchdami tekshiradi. Kuchda bo'lsa, TUIT (Laravel) odatda
    javobda cookie'ni yangi muddat bilan qayta beradi — shu yangilangan
    ``storage_state`` ham qaytariladi, uni chaqiruvchi qayta saqlashi kerak
    (aks holda eski cookie o'z muddatida tugab qoladi, garchi server sessiyasi
    tirik bo'lsa ham)."""
    context = await browser_pool.new_context(storage_state)
    page = await context.new_page()
    page.set_default_timeout(15000)
    try:
        await page.goto(MY_COURSES_URL, wait_until="domcontentloaded")
        url = page.url
        valid = "lms.tuit.uz" in url and ("/student/" in url or "/dashboard" in url)
        fresh_state = await context.storage_state() if valid else None
        return valid, fresh_state
    except Exception:
        return False, None
    finally:
        await context.close()


async def collect_lms_data(
    storage_state: dict, semester_id: str | None = None
) -> tuple[dict[str, Any], dict]:
    """LMS ma'lumotlarini yig'adi va yangilangan (cookie muddati cho'zilgan)
    ``storage_state``ni ham qaytaradi — sessiyani "band" tutish uchun buni
    darhol bazaga qayta saqlash kerak.

    ``semester_id`` berilsa, aynan o'sha davr (semestr) uchun ma'lumot
    olinadi; berilmasa TUIT sahifasidagi joriy (default) davr ishlatiladi.
    """
    context = await browser_pool.new_context(storage_state)
    page = await context.new_page()
    page.set_default_timeout(20000)
    try:
        await page.goto(LOGIN_URL, wait_until="commit", timeout=45000)
        result = await page.evaluate(COLLECT_SCRIPT, semester_id or "")
        fresh_state = await context.storage_state()
        return result, fresh_state
    finally:
        await context.close()


async def list_semesters(storage_state: dict) -> dict:
    """Fan sahifasidagi davr (semestr) tanlash ro'yxatini qaytaradi:
    {"authenticated": bool, "options": [{"id","label"}], "current_id": str}."""
    context = await browser_pool.new_context(storage_state)
    page = await context.new_page()
    page.set_default_timeout(15000)
    try:
        await page.goto(LOGIN_URL, wait_until="commit", timeout=45000)
        return await page.evaluate(LIST_SEMESTERS_SCRIPT)
    finally:
        await context.close()


async def download_resource(storage_state: dict, url: str) -> tuple[bytes, str]:
    """Fanning reja/mavzu sahifasidagi biriktirilgan faylni (bytes, content_type)
    ko'rinishida yuklab oladi — sessiya cookie orqali autentifikatsiya qilinadi."""
    context = await browser_pool.new_context(storage_state)
    try:
        response = await context.request.get(url)
        body = await response.body()
        content_type = response.headers.get("content-type", "application/octet-stream")
        return body, content_type
    finally:
        await context.close()


def guess_filename(name: str, content_type: str) -> str:
    name = (name or "fayl").strip() or "fayl"
    if "." in name:
        return name
    ext = mimetypes.guess_extension((content_type or "").split(";")[0].strip())
    return f"{name}{ext or ''}"


async def upload_task_file(
    storage_state: dict, task_id: str, file_bytes: bytes, filename: str, course_id: str = ""
) -> dict:
    """Vazifa faylini LMS'ga yuboradi — sayt o'zi ishlatadigan so'rov bilan bir xil:
    POST /student/my-courses/upload, multipart: ``id`` (tugmaning data-id'si) + ``file``,
    CSRF token ``X-CSRF-TOKEN`` sarlavhasida (assets/js/student.upload.js).

    Muvaffaqiyatli bo'lsa {"ok": True}, aks holda {"ok": False, "reason": str}.
    """
    context = await browser_pool.new_context(storage_state)
    try:
        referer = f"{MY_COURSES_URL}/show/{course_id}" if course_id else MY_COURSES_URL
        resp = await context.request.get(referer)
        body = await resp.text()
        if resp.status != 200 or "/auth/login" in resp.url:
            return {"ok": False, "reason": "LMS sessiyasi tugagan — qayta kiring."}
        m = re.search(r'<meta\s+name=["\']csrf-token["\']\s+content=["\']([^"\']+)["\']', body)
        if not m:
            return {"ok": False, "reason": "CSRF token topilmadi (sessiya tugagan bo'lishi mumkin)."}

        result = await context.request.post(
            UPLOAD_URL,
            headers={
                "X-CSRF-TOKEN": m.group(1),
                "X-Requested-With": "XMLHttpRequest",
                "Accept": "application/json, text/javascript, */*; q=0.01",
                "Referer": referer,
            },
            multipart={
                "id": str(task_id),
                "file": {
                    "name": filename,
                    "mimeType": mimetypes.guess_type(filename)[0] or "application/octet-stream",
                    "buffer": file_bytes,
                },
            },
            timeout=180000,
        )
        text = await result.text()
        try:
            rjson = json.loads(text)
        except ValueError:
            rjson = None

        def _errors(obj) -> str:
            errs = obj.get("errors") if isinstance(obj, dict) else None
            if isinstance(errs, dict):
                flat = [str(x) for v in errs.values() for x in (v if isinstance(v, list) else [v])]
                if flat:
                    return "; ".join(flat)
            if isinstance(obj, dict) and obj.get("message"):
                return str(obj["message"])
            return ""

        if result.status == 200 and isinstance(rjson, dict) and rjson.get("status") != "error":
            return {"ok": True}
        reason = _errors(rjson) or f"HTTP {result.status}: {text[:150]}"
        return {"ok": False, "reason": reason}
    except Exception as exc:
        return {"ok": False, "reason": str(exc)}
    finally:
        await context.close()


STUDENT_INFO_URL = "https://lms.tuit.uz/student/info"
UPLOAD_URL = "https://lms.tuit.uz/student/my-courses/upload"

STUDENT_PROFILE_SCRIPT = r"""
() => {
  const clean = v => (v || "").replace(/\s+/g, " ").trim();
  const getText = el => clean(el ? el.textContent : "");
  const doc = document;
  
  const nameEl = doc.querySelector(".si-student-name") || doc.querySelector(".profile-name") || doc.querySelector("h3.user-name");
  const name = getText(nameEl);
  const idEl = doc.querySelector(".si-student-id");
  const studentId = getText(idEl);
  
  const fields = {};
  doc.querySelectorAll(".si-field").forEach(f => {
    const l = getText(f.querySelector(".si-field-label")).toUpperCase();
    const v = getText(f.querySelector(".si-field-value"));
    if (l) fields[l] = v;
  });
  
  const info = {};
  doc.querySelectorAll(".si-info-item").forEach(it => {
    const l = getText(it.querySelector(".si-field-label")).toUpperCase();
    const v = getText(it.querySelector(".si-field-value"));
    if (l) info[l] = v;
  });
  
  const contractYear = getText(doc.querySelector(".si-contract-badge"));
  const contractTotal = getText(doc.querySelector(".si-stat.total .si-stat-amount"));
  const contractPaid = getText(doc.querySelector(".si-stat.paid .si-stat-amount"));
  const contractDebt = getText(doc.querySelector(".si-stat.debt .si-stat-amount"));
  const contractPct = getText(doc.querySelector(".si-progress-pct"));
  
  const prevYears = [];
  doc.querySelectorAll(".si-acc-item summary").forEach(s => {
    const t = getText(s);
    if (t) prevYears.push(t);
  });
  
  const imgEl = doc.querySelector(".si-avatar img, img[alt=\"photo\"], .profile-image img");
  const photo = imgEl ? imgEl.src : "";
  
  return {
    ok: true,
    name,
    studentId,
    group: info["GURUH"] || fields["GURUH"] || "",
    year: info["KURS"] || fields["KURS"] || "",
    direction: info["YÖNALIŞ"] || info["YO‘NALISH"] || fields["YÖNALIŞ"] || "",
    degree: info["DARAJASI"] || "",
    education_type: info["TA’LIM ŞAKLI"] || "",
    supervisor: info["MURABBIY"] || "",
    contract: {
      year: contractYear,
      total: contractTotal,
      paid: contractPaid,
      debt: contractDebt,
      pct: contractPct,
      prev_years: prevYears
    },
    birth_date: fields["TUĞILGAN SANASI"] || "",
    photo
  };
}
"""


STUDY_PLAN_SCRIPT = r"""
async () => {
  const clean = v => (v || "").replace(/\s+/g, " ").trim();
  const r = await fetch('/student/study-plan', {credentials: 'include'});
  if (r.status !== 200) return [];
  const doc = new DOMParser().parseFromString(await r.text(), 'text/html');
  return [...doc.querySelectorAll('.semester-card')].map(card => ({
    semester: clean((card.querySelector('.semester-num') || {}).textContent),
    rows: [...card.querySelectorAll('tbody tr')].map(tr => ({
      subject: clean((tr.querySelector('.td-subject') || {}).textContent),
      credit: clean((tr.querySelector('.td-credit') || {}).textContent),
    })).filter(x => x.subject),
  })).filter(c => c.rows.length);
}
"""


def subject_credits(subject_names: list[str], study_plan: list[dict] | None) -> dict[str, int]:
    """Fan nomi -> kredit (LMS "O'quv reja" sahifasidan).

    Nomi aynan mos kelgan fanlar to'g'ridan-to'g'ri olinadi. Tanlov fanlari
    rejada "IT/Mutaxassislik tanlov fani" kabi umumiy nom bilan turadi —
    ular o'sha semestrdagi mos kelmagan qatorlarning krediti bir xil
    bo'lsagina shu qiymatni oladi. Aniqlab bo'lmasa — fan lug'atga kirmaydi.
    """
    def norm(t: str) -> str:
        return " ".join((t or "").casefold().split())

    def to_int(t: str) -> int | None:
        m = re.search(r"\d+", t or "")
        return int(m.group()) if m else None

    wanted = {norm(n): n for n in subject_names}
    best: tuple[int, dict[str, int], list[int]] | None = None
    for card in study_plan or []:
        matched: dict[str, int] = {}
        rest: list[int] = []
        for row in card.get("rows", []):
            credit = to_int(row.get("credit", ""))
            if credit is None:
                continue
            key = norm(row.get("subject", ""))
            if key in wanted and wanted[key] not in matched:
                matched[wanted[key]] = credit
            else:
                rest.append(credit)
        if matched and (best is None or len(matched) > best[0]):
            best = (len(matched), matched, rest)
    if best is None:
        return {}
    _, result, rest = best
    result = dict(result)
    missing = [n for n in subject_names if n not in result]
    if missing and len(rest) >= len(missing) and len(set(rest)) == 1:
        for n in missing:
            result[n] = rest[0]
    return result


async def fetch_student_profile(storage_state: dict) -> dict:
    """Talabaning shaxsiy ma'lumotlarini LMS /student/info sahifasidan oladi."""
    context = await browser_pool.new_context(storage_state)
    page = await context.new_page()
    page.set_default_timeout(20000)
    try:
        resp = await page.goto(STUDENT_INFO_URL, wait_until="networkidle", timeout=30000)
        if not resp or resp.status != 200 or "/student/" not in page.url:
            return {"ok": False, "error": "Sessiya tugagan yoki sahifa ochilmadi"}
        profile = await page.evaluate(STUDENT_PROFILE_SCRIPT)
        try:
            profile["study_plan"] = await page.evaluate(STUDY_PLAN_SCRIPT)
        except Exception:
            profile["study_plan"] = []
        return profile
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        await context.close()


async def refresh_session(storage_state: dict) -> tuple[bool, dict | None]:
    """Sessiya cookie'larini TUIT LMS bilan aloqa qilib yangilaydi (refresh).

    Muntazam chaqirilganda sliding session muddatini uzaytiradi va yangi
    storage_state qaytaradi.
    """
    context = await browser_pool.new_context(storage_state)
    page = await context.new_page()
    page.set_default_timeout(20000)
    try:
        resp = await page.goto(MY_COURSES_URL, wait_until="networkidle", timeout=30000)
        if resp and resp.status == 200 and "/student/" in page.url:
            fresh_state = await context.storage_state()
            return True, fresh_state
        return False, None
    except Exception:
        return False, None
    finally:
        await context.close()


def extract_subjects(data: dict) -> list[dict]:
    return [
        {
            "course_id": str(c.get("course_id", "")),
            "subject": c.get("subject", ""),
            "teachers": c.get("teachers", ""),
            "streams": c.get("streams", ""),
            "attendance_summary": c.get("summary_attendance", 0),
        }
        for c in data.get("courses", [])
    ]


_PRACTICE_GROUP_RE = re.compile(r"-\d+$")


def stream_kind(group_code: str) -> str:
    """TUIT guruh kodi konvensiyasi: oxiri "-<raqam>" bilan tugasa amaliyot
    guruhi, aks holda ma'ruza guruhi (masalan "GTC002" — ma'ruza,
    "GTC002-1" — amaliyot)."""
    return "amaliyot" if _PRACTICE_GROUP_RE.search(group_code.strip()) else "maruza"


def split_stream_groups(streams: str, teachers: str) -> list[dict]:
    """TUIT "###" bilan ajratilgan guruh/o'qituvchi ro'yxatlarini
    ma'ruza/amaliyot juftliklariga ajratadi."""
    stream_list = [s.strip() for s in (streams or "").split("###") if s.strip()]
    teacher_list = [t.strip() for t in (teachers or "").split("###") if t.strip()]
    pairs = []
    for i, code in enumerate(stream_list):
        teacher = teacher_list[i] if i < len(teacher_list) else (teacher_list[0] if teacher_list else "")
        pairs.append({"code": code, "kind": stream_kind(code), "teacher": teacher})
    return pairs


def extract_topics(data: dict) -> list[dict]:
    """Har bir fan uchun reja/mavzular ro'yxati (fayllar bilan birga)."""
    topics: list[dict] = []
    for course in data.get("courses", []):
        course_id = str(course.get("course_id", ""))
        subject = course.get("subject", "")
        for i, item in enumerate(course.get("plan", [])):
            topics.append({
                "course_id": course_id,
                "subject": subject,
                "position": i,
                "kind": item.get("kind", ""),
                "number": item.get("number", ""),
                "title": item.get("title", ""),
                "date": item.get("date", ""),
                "resources": item.get("resources", []),
            })
    return topics


_GRADE_RE = re.compile(r"(\d+(?:[.,]\d+)?)?\s*/\s*(\d+(?:[.,]\d+)?)")
_NUM_RE = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*$")
_DEADLINE_FORMATS = ("%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M",
                     "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d-%m-%Y", "%d.%m.%Y")


def _task_kind(text: str) -> str:
    lower = (text or "").casefold()
    if any(k in lower for k in ("маъруза", "маруза", "ma'ruza", "maruza", "лекц", "lecture")):
        return "maruza"
    if any(k in lower for k in ("амалий", "amaliy", "практ", "лаборатор", "laborator", "семинар", "seminar")):
        return "amaliy"
    return "boshqa"


def parse_grade(text: str) -> tuple[str, str]:
    """"4 / 5" -> ("4", "5"); "/ 5" -> ("", "5"); "4" -> ("4", "")."""
    text = (text or "").strip()
    m = _GRADE_RE.search(text)
    if m:
        return (m.group(1) or "").replace(",", "."), (m.group(2) or "").replace(",", ".")
    m = _NUM_RE.match(text)
    if m:
        return m.group(1).replace(",", "."), ""
    return "", ""


def parse_deadline(text: str) -> str:
    """TUIT muddatini ISO ko'rinishga o'tkazadi (bo'lmasa bo'sh)."""
    from datetime import datetime

    text = " ".join((text or "").split())
    for fmt in _DEADLINE_FORMATS:
        try:
            return datetime.strptime(text, fmt).isoformat()
        except ValueError:
            continue
    return ""


def _task_key(course_id: str, item: dict, kind: str) -> str:
    """Barqaror kalit: TUIT'ning data-id'si yoki (tur + nom + topshiriq fayli).
    Baho, mening faylim va muddat KALITGA KIRMAYDI — aks holda baho
    qo'yilganda yoki fayl yuklanganda vazifa "yangi" bo'lib qoladi."""
    import hashlib

    if item.get("task_id"):
        return f"v2:{course_id}:id{item['task_id']}"
    samples = ",".join(sorted(f.get("url", "") for f in item.get("sample_files", [])))
    basis = f"{kind}|{item.get('title', '')}|{samples}"
    if not item.get("title") and not samples:
        basis += f"|{item.get('deadline', '')}"
    return f"v2:{course_id}:h{hashlib.sha1(basis.encode('utf-8')).hexdigest()[:16]}"


def extract_tasks(data: dict) -> tuple[list[dict], set[str]]:
    """(vazifalar, sahifasi muvaffaqiyatli o'qilgan course_id'lar)."""
    tasks: list[dict] = []
    ok_courses: set[str] = set()
    for course in data.get("courses", []):
        subject = course.get("subject", "")
        course_id = str(course.get("course_id", ""))
        if course.get("tasks_ok"):
            ok_courses.add(course_id)
        for item in course.get("task_items", []):
            kind = _task_kind(item.get("kind_text", ""))
            grade, max_grade = parse_grade(item.get("grade_text", ""))
            submitted = bool(item.get("my_files"))
            payload = {
                "order_index": item.get("order_index", 0),
                "teacher": item.get("teacher", ""),
                "kind_text": item.get("kind_text", ""),
                "deadline": item.get("deadline", ""),
                "deadline_iso": parse_deadline(item.get("deadline", "")),
                "grade": grade,
                "max_grade": max_grade,
                "sample_files": item.get("sample_files", []),
                "my_files": item.get("my_files", []),
                "other_files": item.get("other_files", []),
                "task_id": item.get("task_id", ""),
            }
            tasks.append({
                "task_key": _task_key(course_id, item, kind),
                "course_id": course_id,
                "subject": subject,
                "kind": kind,
                "title": item.get("title") or "Vazifa",
                "payload_json": json.dumps(payload, ensure_ascii=False),
                "grade": grade,
                "submitted": submitted,
                "deadline_iso": payload["deadline_iso"],
                "max_grade": max_grade,
            })
    return tasks, ok_courses


def extract_nb_items(data: dict) -> list[dict]:
    """VAQTINCHALIK manba: TUIT'da NB uchun aniq sahifa hali tasdiqlanmagan,
    shuning uchun davomat (attendance) yozuvlari NB o'rnini bosadi."""
    items: list[dict] = []
    for course in data.get("courses", []):
        subject = course.get("subject", "")
        for att in course.get("attendance", []):
            key = f"{subject}:{att.get('date', '')}:{att.get('theme_number', '')}:{att.get('type', '')}"
            items.append({
                "item_key": key,
                "subject": subject,
                "payload_json": json.dumps(att, ensure_ascii=False),
            })
    return items
