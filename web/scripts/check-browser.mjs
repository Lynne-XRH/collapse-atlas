import { chromium } from 'playwright-core'
import { extname, join } from 'node:path'
import { readFile, mkdir } from 'node:fs/promises'
import { existsSync } from 'node:fs'
import { tmpdir } from 'node:os'
import assert from 'node:assert/strict'
import { root } from './prepare.mjs'

const chrome =
  process.env.CHROME_PATH ||
  [
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/usr/bin/google-chrome',
    '/usr/bin/chromium',
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  ].find((f) => existsSync(f))
const solo = process.argv.includes('--arena-only')
const dist = join(root, solo ? 'dist-arena' : 'dist')
const output = process.env.ATLAS_SCREENSHOTS || join(tmpdir(), 'collapse-atlas-checks')
const url = 'https://atlas.invalid/collapse-atlas/'
const types = {
  '.css': 'text/css',
  '.js': 'text/javascript',
  '.json': 'application/json',
  '.html': 'text/html',
}
const shots = process.argv.includes('--shots')
await mkdir(output, { recursive: true })
const browser = await chromium.launch({ executablePath: chrome, headless: true })
const errors = []
const cases = []
try {
  async function open(width, hash, transform, locale = 'zh-CN') {
    const page = await browser.newPage({
      viewport: { width, height: width > 900 ? 1030 : 844 },
      locale,
    })
    // Local file downloads can be delayed by host scheduling on busy CI workers.
    // This is a browser wait budget, independent of the code grader's two seconds.
    page.setDefaultTimeout(30000)
    page.on('pageerror', (e) => errors.push(e.message))
    const requested = []
    // No web server, external traffic or access to the project root. Serve only
    // the built files at a subpath to mimic GitHub Pages project hosting.
    await page.route('**/*', async (route) => {
      const req = route.request()
      if (!req.url().startsWith(url) || req.method() !== 'GET') {
        errors.push('Unexpected request: ' + req.url())
        await route.abort()
        return
      }
      const path = req.url().slice(url.length).split(/[?#]/)[0] || 'index.html'
      if (!/^(?:(assets|data)\/)?[\w.-]+$/.test(path)) {
        errors.push(path)
        return route.abort()
      }
      requested.push(path)
      let body = await readFile(join(dist, path))
      if (transform && path === 'data/metrics.json')
        body = Buffer.from(JSON.stringify(transform(JSON.parse(body))))
      await route.fulfill({ contentType: types[extname(path)] + '; charset=utf-8', body })
    })
    await page.goto(url + '#' + hash)
    await page.locator('h1').waitFor()
    return { page, requested }
  }
  const snap = async (page, view) => {
    await page.evaluate(() => document.fonts.ready)
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
    if (shots) await page.screenshot({ path: join(output, view + '.png'), fullPage: true })
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    assert(overflow <= 1, view + ' overflows screen by ' + overflow + 'px')
    assert(await page.locator('.provenance').isVisible(), view + ' missing synthetic warning')
    cases.push(view)
  }
  const pages = {
    overview: '开放解空间总览',
    map: '吸引子星图',
    hivemind: '跨模型相似度',
    scissors: '中英剪刀差',
    intervention: '干预对照',
    game: '博弈策略',
    code: '代码路径',
    svg: '视觉几何',
    arena: '盲测竞技场',
    methods: '方法与局限',
  }
  const show = async (page, tab) => {
    await page.locator('nav a[href="#' + tab + '"]').click()
    await page.getByRole('heading', { level: 1, name: pages[tab] }).waitFor()
  }
  if (!solo)
    for (const width of [1440, 390]) {
      const { page } = await open(width, 'overview')
      for (const tab of Object.keys(pages)) {
        if (tab !== 'overview') await show(page, tab)
        await snap(page, tab + width)
        if (tab === 'overview') {
          assert.equal(await page.locator('.ov-tracks a').count(), 4)
          const rows = page.locator('.aa-table tbody tr')
          const firstScore = rows.first().locator('.aa-num').first()
          assert.equal(await rows.count(), 4)
          assert.equal(await page.locator('.dot-mark').count(), 4)
          assert.equal(await page.locator('.zone-grid article').count(), 4)
          assert.equal(await page.locator('.unobserved').count(), 3)
          // The AA leaderboard shows raw mean VS. The initial filter combines ZH and EN.
          assert.equal(await firstScore.textContent(), '27.52')
          const filter = page.locator('.ov-lang button')
          await filter.nth(1).click()
          assert.equal(await firstScore.textContent(), '29.70')
          await page.locator('.ui-language button[lang="en"]').click()
          assert.equal(await filter.nth(1).getAttribute('aria-pressed'), 'true')
          assert.equal(await firstScore.textContent(), '29.70')
          await snap(page, 'english-overview' + width)
          await page.locator('.ui-language button[lang="zh-CN"]').click()
          await filter.last().click()
          assert.equal(await firstScore.textContent(), '25.34')
          await rows.first().click()
          await page.locator('dialog[open]').waitFor()
          await page.keyboard.press('Escape')
          await page.locator('.theme').click()
          await snap(page, 'dark' + width)
          await page.locator('.theme').click()
        } else if (tab === 'map') {
          assert.equal(await page.locator('select[aria-label="基准题目"] option').count(), 24)
          assert.equal(await page.locator('.sm-term').count(), 5)
          const initial = await page.locator('.sm-text').innerText()
          const spot = page.locator('[data-sample="12"] circle').first()
          await spot.hover({ force: true })
          assert.notEqual(await page.locator('.sm-text').innerText(), initial)
          await spot.click({ force: true })
          await page.locator('button[aria-label="取消固定"]').waitFor()
          await page.getByRole('button', { name: '下一条样本' }).click()
          await page.locator('select[aria-label="模型"]').selectOption('S3_NOISY_REFUSAL')
          await page
            .getByRole('button', { name: /软提醒/ })
            .first()
            .click()
          await snap(page, 'soft' + width)
          await page.getByRole('button', { name: '双模型对比' }).click()
          assert.equal(await page.locator('.sm-card').count(), 2)
          assert.equal(await page.locator('.sm-term').count(), 10)
          await snap(page, 'double' + width)
        } else if (tab === 'hivemind') {
          const cells = page.locator('.pair-heat')
          assert.equal(await cells.count(), 12)
          const first = await cells.first().textContent()
          await page.getByRole('button', { name: '质心余弦' }).click()
          assert.notEqual(first, await cells.first().textContent())
          await cells.last().click()
          await page.getByRole('button', { name: '平均余弦' }).click()
          await page.locator('select[aria-label="语种"]').selectOption('zh')
          assert.equal(await cells.first().textContent(), '0.375')
        } else if (tab === 'scissors') {
          assert.equal(await page.locator('.pair-interval').count(), 4)
          assert.equal(await page.locator('.pair-forest-row').count(), 4)
          await page.locator('.pair-forest-row').last().click()
        } else if (tab === 'intervention') {
          assert.equal(await page.locator('.iv-row').count(), 4)
          await page.getByLabel('模型', { exact: true }).selectOption('S3_NOISY_REFUSAL')
          assert.equal(await page.locator('.iv-missing').count(), 3)
          assert.equal(await page.locator('.iv-measure b').last().innerText(), '66.7%')
        } else if (tab === 'game') {
          const picker = page.getByLabel('赛道题目')
          assert.equal(await page.locator('.strategy-row').count(), 3)
          await picker.selectOption('G1')
          await page.locator('.tr-ranks button').last().click()
          assert.equal(await page.locator('.tr-ranks button strong').last().innerText(), '1.000')
          await picker.selectOption('G3')
          assert.equal(await page.locator('.tr-response').count(), 0)
          await picker.selectOption('G4')
          assert.equal(await page.locator('.strategy-row').count(), 9)
          await snap(page, 'g4-' + width)
        } else if (tab === 'code') {
          assert.equal(await page.locator('.tr-point').count(), 3)
          assert.equal(await page.locator('.frontier').count(), 1)
          assert(
            await page
              .locator('.tr-plot code')
              .evaluateAll((nodes) => nodes.every((n) => n.getBoundingClientRect().height < 20)),
          )
          for (const pid of ['K1', 'K2', 'K3', 'K4']) {
            await page.getByLabel('赛道题目').selectOption(pid)
            await page.locator('.tr-families button').nth(1).click()
            assert.equal(await page.locator('.code-sample .tr-switch button').count(), 5)
            const before = await page.locator('.code-sample pre').innerText()
            await page.locator('.code-sample .tr-switch button').last().click()
            assert.notEqual(await page.locator('.code-sample pre').innerText(), before)
          }
          await page.locator('.tr-point').last().click()
          assert.equal(await page.locator('.code-sample strong').first().innerText(), '40%')
        } else if (tab === 'svg') {
          for (const pid of ['V1', 'V2', 'V3', 'V4']) {
            await page.getByLabel('赛道题目').selectOption(pid)
            assert.equal(await page.locator('.contact img').count(), 30)
            await page
              .locator('.contact img')
              .evaluateAll((imgs) => Promise.all(imgs.map((img) => img.decode())))
            assert.equal(
              await page
                .locator('.contact img')
                .evaluateAll(
                  (imgs) => new Set(imgs.map((img) => Math.round(img.getBoundingClientRect().y))).size,
                ),
              5,
            )
          }
          await page.getByRole('button', { name: '双模型对比' }).click()
          assert.equal(await page.locator('.contact img').count(), 60)
          await snap(page, 'dual-wall' + width)
          await page.locator('.contact button').first().click()
          assert.match(await page.locator('.tr-dialog pre').innerText(), /^<svg /)
          await page.getByText(/DOM 构成/).waitFor()
          await snap(page, 'detail-wall' + width)
          await page.keyboard.press('Escape')
          await page.getByLabel('对照模型').selectOption('T2_NOISY')
          assert.equal(await page.locator('.contact img').count(), 55)
        } else if (tab === 'methods') {
          assert.equal(await page.locator('.cross-point').count(), 4)
          await page.getByLabel('交叉验证题目').selectOption('B2')
          await page.getByRole('button', { name: '真实双后端' }).click()
          await page.locator('.cross-empty').waitFor()
          await page.getByRole('button', { name: '合成 / 离线演示' }).click()
          await page.locator('.cross').scrollIntoViewIfNeeded()
          if (shots)
            await page.locator('.cross').screenshot({ path: join(output, 'cross' + width + '.png') })
          assert.equal(await page.locator('.method-aside a[download]').count(), 3)
          const wait = page.waitForEvent('download')
          await page.getByRole('button', { name: /回答原文/ }).click()
          const file = await wait
          assert.equal((await readFile(await file.path(), 'utf8')).trim().split('\n').length, 240)
        }
      }
      await page.close()
    }
  if (!solo) {
    const { page } = await open(390, 'overview', undefined, 'fr-FR')
    const language = () => page.locator('html').getAttribute('lang')
    assert.equal(await language(), 'en')
    await page.locator('.ui-language button[lang="zh-CN"]').click()
    await page.reload()
    await page.getByRole('heading', { name: pages.overview }).waitFor()
    assert.equal(await language(), 'zh-CN')
    await page.goto(url + '?ui=en#crosscheck')
    await page.locator('#crosscheck').waitFor()
    assert.equal(await language(), 'en')
    await page.goto(url + '#map')
    await page.getByRole('heading', { name: pages.map }).waitFor()
    assert.equal(await language(), 'zh-CN')
    await page.close()
  }
  if (!solo) {
    // Isolated browser fixture only. Never write invented treatment results to a deployment.
    const { page } = await open(390, 'intervention', (m) => {
      const g = m.groups.find((g) => g.model_key === m.groups[0].model_key && g.lang === 'zh')
      g.temperature = 0.9
      for (const intervention of ['high_temp', 'random_anchor', 'verbalized_sampling']) {
        const c = structuredClone(g)
        c.intervention = intervention
        c.temperature = intervention === 'high_temp' ? 1.3 : 0.9
        c.health.clean_rate = 0.8
        c.diversity.vs_ratio = 0.35
        m.groups.push(c)
      }
      return m
    })
    assert.equal(await page.locator('.iv-missing').count(), 0)
    assert.equal(await page.locator('.iv-temp').nth(1).innerText(), '1.3')
    assert.equal(await page.locator('.iv-measure small').last().innerText(), '-20.0 pp')
    await snap(page, 'four-arms-fixture')
    await page.close()
  }
  const { page, requested } = await open(1220, 'arena')
  assert.deepEqual(
    requested.filter((p) => p.endsWith('.json')),
    ['data/arena.json'],
  )
  if (solo) assert.equal(await page.locator('nav').count(), 0)
  const button = page.locator('button.arena-vote')
  for (let i = 0; i < 5; i++) await button.nth(i % 2).click()
  await page.getByRole('heading', { name: '盲测战报' }).waitFor()
  await snap(page, 'report')
  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出选票 JSON' }).click()
  const ballot = JSON.parse(await readFile(await (await download).path(), 'utf8'))
  assert.equal(ballot.votes.length, 5)
  assert.equal(new Set(ballot.votes.flatMap((v) => [...v.left, ...v.right])).size, 50)
  assert(!/model_key|intervention|answers/.test(JSON.stringify(ballot)))
  await page.getByRole('button', { name: '再测一次' }).click()
  const imported = page.locator('input[type=file]')
  const select = async (value) =>
    imported.setInputFiles({
      name: 'mock.json',
      mimeType: 'application/json',
      buffer: Buffer.from(JSON.stringify(value)),
    })
  await select({ bundle_id: 'wrong' })
  await page.getByRole('alert').waitFor()
  // Build disposable labels from public round positions, never read an actual answer key.
  const deck = JSON.parse(await readFile(join(dist, 'data/arena.json'), 'utf8'))
  const fake = { schema_version: 1, run_id: 'mock', bundle_id: deck.bundle_id, answers: {} }
  for (const q of deck.prompts)
    for (const lang of ['zh', 'en']) {
      q.pools[lang].forEach((c, i) => {
        fake.answers[c.id] = {
          prompt_id: q.id,
          lang,
          intervention: 'demo',
          sample_idx: i,
          model_key: 'Fixture A',
        }
      })
      q.matches[lang].forEach((m) => m.right.forEach((id) => (fake.answers[id].model_key = 'Fixture B')))
    }
  await select(fake)
  await page.getByText('本地揭盲已启用').waitFor()
  assert(!(await page.locator('body').innerText()).includes('Fixture A'))
  await button.first().click()
  await page
    .getByText(/Fixture A/)
    .first()
    .waitFor()
  await page.getByRole('button', { name: '下一轮' }).click()
  assert.deepEqual(
    requested.filter((p) => p.endsWith('.json')),
    ['data/arena.json'],
  )
  assert(
    !(await page.evaluate(() => JSON.stringify(localStorage) + JSON.stringify(sessionStorage))).includes(
      'Fixture A',
    ),
  )
  if (solo) {
    const mobile = await open(390, 'svg')
    await snap(mobile.page, 'blind390')
    assert.equal(await mobile.page.locator('nav').count(), 0)
    assert.equal(await mobile.page.locator('.arena-vote').count(), 2)
    assert.deepEqual(
      mobile.requested.filter((p) => p.endsWith('.json')),
      ['data/arena.json'],
    )
    await mobile.page.close()
  }
  assert.deepEqual(errors, [])
  console.log(
    'PASS: ' +
      cases.join(', ') +
      ' · anonymous-only GET, 5 votes, 50 distinct IDs, local reveal, no key persistence.',
  )
  if (shots) console.log(output)
} finally {
  await browser.close()
}
