#!/usr/bin/env node
// siap_cookie.js — ambil/segarkan cookie SIAP UNDIP via Playwright (SSO + Microsoft OAuth).
//
// Pemakaian:
//   # pakai state lama kalau masih valid (tanpa kredensial)
//   node siap_cookie.js --out /tmp/opencode/siapcheck/state_siap.json \
//        --cookie-file /tmp/opencode/siapcheck/cookie_line.txt
//
//   # login penuh: kredensial dari environment (tidak ditulis ke disk/log)
//   SSO_EMAIL='...' SSO_PASSWORD='...' node siap_cookie.js [--headed] [--print-cookie]
//
// Output:
//   - storageState Playwright (default state_siap.json)
//   - --cookie-file: satu baris "sia_app_session=...; cookiesession1=..." (mode 0600)
//   - --print-cookie: cetak baris cookie ke stdout (hati-hati log terminal)

'use strict';

const fs = require('fs');
const os = require('os');
const path = require('path');

function loadPlaywright() {
  const candidates = [
    'playwright',
    process.env.PLAYWRIGHT_MODULE,
    path.join(os.homedir(), '.config/opencode/mcp-servers/node_modules/playwright'),
  ].filter(Boolean);
  for (const c of candidates) {
    try { return require(c); } catch (_) { /* coba berikutnya */ }
  }
  throw new Error('modul playwright tidak ditemukan; set PLAYWRIGHT_MODULE atau NODE_PATH');
}

function findChromium() {
  if (process.env.CHROME_BIN && fs.existsSync(process.env.CHROME_BIN)) return process.env.CHROME_BIN;
  const root = path.join(os.homedir(), '.cache/ms-playwright');
  try {
    const dirs = fs.readdirSync(root).filter((d) => d.startsWith('chromium-')).sort().reverse();
    for (const d of dirs) {
      for (const rel of ['chrome-linux64/chrome', 'chrome-linux/chrome']) {
        const p = path.join(root, d, rel);
        if (fs.existsSync(p)) return p;
      }
    }
  } catch (_) { /* biarkan playwright cari sendiri */ }
  return undefined;
}

function parseArgs(argv) {
  const args = {
    out: '/tmp/opencode/siapcheck/state_siap.json',
    cookieFile: '',
    headed: false,
    printCookie: false,
  };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--out') args.out = argv[++i];
    else if (a === '--cookie-file') args.cookieFile = argv[++i];
    else if (a === '--headed') args.headed = true;
    else if (a === '--print-cookie') args.printCookie = true;
    else if (a === '--help' || a === '-h') {
      console.log('pemakaian: node siap_cookie.js [--out FILE] [--cookie-file FILE] [--headed] [--print-cookie]');
      process.exit(0);
    } else {
      console.error('argumen tidak dikenal:', a);
      process.exit(2);
    }
  }
  return args;
}

const args = parseArgs(process.argv.slice(2));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const short = (u) => String(u).split('?')[0];
const bodyText = async (page) =>
  (await page.locator('body').innerText().catch(() => '')).replace(/\s+/g, ' ').slice(0, 200);

function log(...parts) { console.log(...parts); }

async function siapCookies(ctx) {
  const all = await ctx.cookies('https://siap.undip.ac.id');
  const out = {};
  for (const c of all) {
    if (c.name === 'sia_app_session' || c.name === 'cookiesession1') out[c.name] = c.value;
  }
  return out;
}

async function hasSiapSession(page, ctx) {
  const ck = await siapCookies(ctx);
  if (!ck.sia_app_session) return false;
  await page.goto('https://siap.undip.ac.id/pages/mhs/dashboard', {
    waitUntil: 'domcontentloaded', timeout: 60000,
  }).catch(() => {});
  await sleep(800);
  return page.url().startsWith('https://siap.undip.ac.id/') && !/\/auth\/user\/login|\/sso\/login/.test(page.url());
}

async function waitStep(page, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  const fields = [
    // Password dicek duluan: halaman "Masukkan sandi" Microsoft tetap menampilkan
    // email (readonly) di sebelah field password.
    ['password', 'input[name="passwd"], input[type="password"]'],
    ['email', 'input[name="loginfmt"], input[type="email"]'],
  ];
  while (Date.now() < deadline) {
    for (const [kind, sel] of fields) {
      const loc = page.locator(sel).first();
      if (await loc.count().catch(() => 0) && await loc.isVisible().catch(() => false)) {
        return { kind, loc };
      }
    }
    const u = page.url();
    // Sudah mendarat di halaman login SSO atau SIAP tanpa input Microsoft.
    if (u.startsWith('https://sso.undip.ac.id/pages/') || u.startsWith('https://siap.undip.ac.id/')) {
      return null;
    }
    await sleep(300);
  }
  return null;
}

async function closeBrowser(browser) {
  try { await Promise.race([browser.close(), sleep(4000)]); } catch (_) {}
}

async function main() {
  const { chromium } = loadPlaywright();
  const email = process.env.SSO_EMAIL || '';
  const password = process.env.SSO_PASSWORD || '';
  const stateExists = fs.existsSync(args.out);
  const browser = await chromium.launch({
    executablePath: findChromium(),
    headless: !args.headed,
    args: ['--no-sandbox', '--disable-dev-shm-usage'],
  });
  const ctx = await browser.newContext({
    storageState: stateExists ? args.out : undefined,
    userAgent: 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    viewport: { width: 1280, height: 900 },
    locale: 'id-ID',
  });
  const page = await ctx.newPage();
  let ok = false;
  let stage = 'cek sesi lama';
  try {
    // 1) Coba sesi lama dulu.
    if (stateExists && await hasSiapSession(page, ctx)) {
      log('sesi SIAP masih valid; tidak perlu login ulang.');
      ok = true;
    } else {
      // 2) Login SSO penuh.
      log('sesi SIAP tidak valid; mulai login SSO ...');
      stage = 'buka halaman login SSO';
      // /auth/user/login langsung bisa redirect-loop (prompt=none tanpa cookie);
      // root "/" memulai alur bersih dan mendarat di form #identity.
      await page.goto('https://sso.undip.ac.id/', {
        waitUntil: 'domcontentloaded', timeout: 60000,
      });
      const idInput = page.locator('#identity').first();
      await idInput.waitFor({ state: 'visible', timeout: 8000 }).catch(() => {});
      if (await idInput.count() && await idInput.isVisible().catch(() => false)) {
        if (!email) throw new Error('SSO_EMAIL belum diset.');
        stage = 'submit identity SSO';
        await idInput.fill(email);
        await Promise.all([
          page.waitForNavigation({ waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {}),
          page.locator('form.form-horizontal button[type="submit"]').click(),
        ]);
        await sleep(1200);
      }

      // Microsoft step 1: email/password (poll; transisi SSO -> Microsoft bisa lambat).
      stage = 'tunggu halaman Microsoft';
      let step = await waitStep(page, 15000);
      if (step && step.kind === 'email') {
        if (!email) throw new Error('SSO_EMAIL belum diset.');
        stage = 'Microsoft: submit email';
        const v = await step.loc.inputValue().catch(() => '');
        if (!v) await step.loc.fill(email);
        await Promise.all([
          page.waitForNavigation({ waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {}),
          page.locator('#idSIButton9').first().click().catch(() => step.loc.press('Enter')),
        ]);
        await sleep(2000);
        step = await waitStep(page, 15000);
      }
      // Microsoft step 2: password.
      if (step && step.kind === 'password') {
        if (!password) throw new Error('SSO_PASSWORD belum diset (Microsoft minta password).');
        stage = 'Microsoft: submit password';
        await step.loc.fill(password);
        await Promise.all([
          page.waitForNavigation({ waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {}),
          page.locator('#idSIButton9').first().click().catch(() => step.loc.press('Enter')),
        ]);
        await sleep(2500);
      }
      // Error kredensial Microsoft.
      const errBox = page.locator('#usernameError, #passwordError, #errorMessage').first();
      if (await errBox.count() && await errBox.isVisible().catch(() => false)) {
        let msg = '';
        try { msg = (await errBox.innerText()).replace(/\s+/g, ' ').slice(0, 160); } catch (_) {}
        if (email) msg = msg.replace(email, '[email]');
        throw new Error('Microsoft login error: ' + msg);
      }
      // Stay signed in / consent / permission.
      stage = 'Microsoft: stay signed in / consent';
      for (let i = 0; i < 8; i++) {
        if (!page.url().includes('login.microsoftonline.com')) break;
        const t = await bodyText(page);
        if (/Stay signed in|Tetap masuk|sign in to stay|Konsen|Consent|izin|permission/i.test(t)) {
          const btn = page.locator(
            '#idSIButton9, button:has-text("Accept"), button:has-text("Terima"), input[type="submit"], button[type="submit"]'
          ).first();
          if (await btn.count() && await btn.isVisible().catch(() => false)) {
            await Promise.all([
              page.waitForNavigation({ waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {}),
              btn.click().catch(() => {}),
            ]);
            await sleep(2000);
            continue;
          }
        }
        await sleep(1200);
      }
      for (let i = 0; i < 25; i++) {
        if (!page.url().includes('login.microsoftonline.com')) break;
        await sleep(1000);
      }
      if (page.url().includes('login.microsoftonline.com')) {
        throw new Error('masih tertahan di Microsoft OAuth: ' + short(page.url()));
      }
      // Masuk SIAP lewat SSO bridge.
      stage = 'buka SSO bridge SIAP';
      const t = Buffer.from(String(Math.floor(Date.now() / 1000))).toString('base64');
      await page.goto('https://siap.undip.ac.id/sso/login?t=' + encodeURIComponent(t), {
        waitUntil: 'domcontentloaded', timeout: 60000,
      });
      for (let i = 0; i < 10; i++) {
        if (page.url().startsWith('https://siap.undip.ac.id/') && !/\/sso\/(login|authen)/.test(page.url())) break;
        await sleep(1200);
      }
      stage = 'buka halaman IRS SIAP';
      await page.goto('https://siap.undip.ac.id/irs/mhs/irs', {
        waitUntil: 'domcontentloaded', timeout: 60000,
      });
      await sleep(1200);
      const ck = await siapCookies(ctx);
      if (!ck.sia_app_session) {
        throw new Error('cookie SIAP tidak muncul setelah login: ' + short(page.url()));
      }
      ok = true;
    }

    // Simpan state + cookie.
    stage = 'simpan state/cookie';
    const ck = await siapCookies(ctx);
    if (!ck.sia_app_session) throw new Error('cookie sia_app_session tidak ditemukan.');
    fs.mkdirSync(path.dirname(args.out), { recursive: true });
    await ctx.storageState({ path: args.out });
    try { fs.chmodSync(args.out, 0o600); } catch (_) {}

    const line = Object.entries(ck).map(([k, v]) => `${k}=${v}`).join('; ');
    if (args.cookieFile) {
      fs.mkdirSync(path.dirname(args.cookieFile), { recursive: true });
      fs.writeFileSync(args.cookieFile, line + '\n', { mode: 0o600 });
      try { fs.chmodSync(args.cookieFile, 0o600); } catch (_) {}
    }
    const names = Object.keys(ck).sort().join(', ');
    log(`OK: cookie SIAP (${names}) tersimpan; state -> ${args.out}`
        + (args.cookieFile ? `; cookie line -> ${args.cookieFile}` : ''));
    if (args.printCookie) console.log(line);
    log(`hasil: ${ok ? 'sesi valid' : 'gagal'}`);
  } catch (err) {
    console.error(`GAGAL [${stage}]:`, err.message.split('\n')[0]);
    await closeBrowser(browser);
    process.exit(1);
  }
  await closeBrowser(browser);
}

main().catch((err) => { console.error('GAGAL:', err.message.split('\n')[0]); process.exit(1); });
