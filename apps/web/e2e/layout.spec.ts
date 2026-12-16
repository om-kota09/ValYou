import { expect, test, type Page } from '@playwright/test'

// Small phones (iPhone SE, older Androids) are 320 CSS pixels wide. Nothing on a page may push the
// document wider than the screen: that shows up as a sideways scroll on every page.
test.use({ viewport: { width: 320, height: 640 } })

const PAGES = ['/', '/nba', '/nba/players', '/nba/compare', '/nba/scenario', '/nba/models', '/nba/offseason', '/nba/nope', '/nfl', '/nfl/players', '/nfl/models', '/mlb', '/mlb/players', '/mlb/models']

async function sidewaysOverflow(page: Page): Promise<number> {
  await page.waitForLoadState('networkidle')
  await page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished)))
  return page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
}

test.beforeEach(() => {
  if (test.info().titlePath.includes('chart axes')) return
  test.skip(test.info().project.name !== 'desktop', 'the viewport is set here; one project is enough')
})

test('no page scrolls sideways at 320px', async ({ page }) => {
  test.setTimeout(PAGES.length * 20_000)
  const wide: string[] = []
  for (const path of PAGES) {
    await page.goto(path)
    await expect(page.locator('main h1').first()).toBeVisible()
    const extra = await sidewaysOverflow(page)
    if (extra > 0) wide.push(`${path}: ${extra}px too wide`)
  }
  expect(wide).toEqual([])
})

// Real names can be one long word ("Wembanyama", "Giannis Antetokounmpo"). The demo league's names
// are short, so the profile is served with a long one.
const LONG = 'Giannis Antetokounmpo-Wembanyamaovich'

test('a player profile with a long name fits at 320px', async ({ page, request }) => {
  const r = await request.get('/api/v1/players?page_size=1')
  const id = (await r.json()).items[0].player_id
  await page.route(`**/api/v1/players/${id}`, async (route) => {
    const res = await route.fetch()
    await route.fulfill({ response: res, json: { ...(await res.json()), name: LONG } })
  })
  await page.goto(`/nba/players/${id}`)
  await expect(page.getByRole('heading', { level: 1, name: LONG })).toBeVisible()
  expect(await sidewaysOverflow(page)).toBe(0)
})

test('MLB and NFL profiles with a long name fit at 320px', async ({ page, request }) => {
  for (const league of ['mlb', 'nfl'] as const) {
    const meta = await (await request.get(`/api/v1/${league}/meta`)).json()
    if (!meta.available) continue
    const list = await (await request.get(`/api/v1/${league}/players?season=${meta.default_season}&page_size=1`)).json()
    const id = list.items[0].id
    await page.route(`**/api/v1/${league}/players/${id}*`, async (route) => {
      const res = await route.fetch()
      await route.fulfill({ response: res, json: { ...(await res.json()), name: LONG } })
    })
    await page.goto(`/${league}/players/${id}`)
    await expect(page.getByRole('heading', { level: 1, name: LONG })).toBeVisible()
    expect(await sidewaysOverflow(page), league).toBe(0)
  }
})

// Real profiles carry the longest verdicts ("Worth $30.1M more than typical"), which once ran past
// the stat card on a 2025 MLB profile.
test('the first profiles in each league fit at 320px', async ({ page, request }) => {
  test.setTimeout(120_000)
  const wide: string[] = []
  const nba = await (await request.get('/api/v1/players?page_size=5')).json()
  const urls: string[] = nba.items.map((i: { player_id: number }) => `/nba/players/${i.player_id}`)
  for (const league of ['mlb', 'nfl'] as const) {
    const meta = await (await request.get(`/api/v1/${league}/meta`)).json()
    if (!meta.available) continue
    const list = await (await request.get(`/api/v1/${league}/players?season=${meta.default_season}&page_size=5`)).json()
    urls.push(...list.items.map((i: { id: string }) => `/${league}/players/${i.id}`))
  }
  for (const url of urls) {
    await page.goto(url)
    await expect(page.locator('main h1').first()).toBeVisible()
    const extra = await sidewaysOverflow(page)
    if (extra > 0) wide.push(`${url}: ${extra}px too wide`)
  }
  expect(wide).toEqual([])
})

// A table must never clip its own cells: the overview tables sit in half-width cards on a laptop,
// and a clipped verdict ("Underpaid by $60") misstates the figure. The first underpaid row is
// served with a long name and the salary warning, the widest row a real season can produce.
test('overview tables fit their cards on 1280 and 1440 px laptops', async ({ page }) => {
  await page.route('**/api/v1/overview*', async (route) => {
    const res = await route.fetch()
    const body = await res.json()
    if (body.favorable?.[0]) body.favorable[0] = { ...body.favorable[0], name: LONG, salary_quality_flag: 'repeated_salary' }
    await route.fulfill({ response: res, json: body })
  })
  for (const viewport of [
    { width: 1280, height: 800 },
    { width: 1440, height: 900 },
  ]) {
    await page.setViewportSize(viewport)
    await page.goto('/nba')
    await expect(page.getByRole('link', { name: LONG }).first()).toBeVisible()
    await page.waitForLoadState('networkidle')
    const clipped = await page.locator('main .table-wrap').evaluateAll((els) =>
      els.map((el, i) => ({ i, extra: el.scrollWidth - el.clientWidth })).filter((t) => t.extra > 1),
    )
    expect(clipped, `${viewport.width}px`).toEqual([])
    const firstVerdict = page.locator('main table:has(caption:text-matches("Most underpaid|above typical")) tbody tr').first().locator('td').last()
    await expect(firstVerdict).toHaveText(/^(Underpaid|Overpaid) \$|About right|typical/)
    await expect(firstVerdict).not.toHaveText(/ by \$|Worth .* (more|less) than typical/)
  }
})

test('money in the NBA players list is set in the mono face', async ({ page }) => {
  await page.goto('/nba/players')
  const worth = page.locator('main table.data tbody tr').first().locator('td').nth(1)
  await expect(worth).toHaveText(/\$/)
  expect(await worth.evaluate((el) => getComputedStyle(el).fontFamily)).toContain('Mono')
})

// Axis ticks are round dollar figures ($0, $20M, $40M), never "$77.2M" or "$20.0M", and none is
// cut off at the chart's edge. Runs in both projects at their own screen size.
test.describe('chart axes', () => {
  const TICK = /^\$0$|^\$\d+(\.\d{1,2})?[KMB]$/
  const TRAILING_ZERO = /\.\d?0[KMB]$/

  test.beforeEach(async ({ page }) => {
    const vp = test.info().project.use.viewport
    if (vp) await page.setViewportSize(vp)
  })

  async function ticksOf(page: Page) {
    return page.locator('main svg.recharts-surface').evaluateAll((svgs) =>
      svgs.flatMap((svg) => {
        const box = svg.getBoundingClientRect()
        return [...svg.querySelectorAll('.recharts-cartesian-axis-tick-value')].map((t) => {
          const r = t.getBoundingClientRect()
          const inside = r.left >= box.left - 0.5 && r.right <= box.right + 0.5 && r.top >= box.top - 0.5 && r.bottom <= box.bottom + 0.5
          return { text: (t.textContent ?? '').trim(), inside, money: (t.textContent ?? '').includes('$') }
        })
      }),
    )
  }

  function badTicks(ticks: { text: string; inside: boolean; money: boolean }[]) {
    return ticks.filter((t) => t.text && (!t.inside || (t.money && (!TICK.test(t.text) || TRAILING_ZERO.test(t.text))))).map((t) => `${t.text}${t.inside ? '' : ' (clipped)'}`)
  }

  test('the NBA overview scatter has round ticks inside the chart, a Worth label and no tab stop', async ({ page }) => {
    await page.goto('/nba')
    await expect(page.locator('main .recharts-scatter-symbol').first()).toBeAttached()
    await page.waitForLoadState('networkidle')
    const ticks = await ticksOf(page)
    expect(ticks.filter((t) => t.text.startsWith('$')).length).toBeGreaterThan(4)
    expect(badTicks(ticks)).toEqual([])
    // Recharts 3 draws axis labels in a layer of their own, outside .recharts-yAxis.
    const worth = page.locator('main svg.recharts-surface text.recharts-label').filter({ hasText: /^Worth$/ })
    await expect(worth).toHaveCount(1)
    await expect(worth).toHaveAttribute('transform', /rotate\(-90/)
    await expect(page.locator('main svg.recharts-surface[tabindex]')).toHaveCount(0)
  })

  test('the first NBA profile has round ticks on its charts and range bar', async ({ page, request }) => {
    const id = (await (await request.get('/api/v1/players?page_size=1')).json()).items[0].player_id
    await page.goto(`/nba/players/${id}`)
    await expect(page.locator('main .recharts-cartesian-axis-tick-value').first()).toBeAttached()
    await page.waitForLoadState('networkidle')
    const ticks = await ticksOf(page)
    expect(ticks.filter((t) => t.text.startsWith('$')).length).toBeGreaterThan(2)
    expect(badTicks(ticks)).toEqual([])
    const bar = (await page.locator('main figure .font-mono > span').allTextContents()).map((t) => t.trim())
    expect(bar.length).toBeGreaterThan(2)
    expect(bar.filter((t) => !TICK.test(t) || TRAILING_ZERO.test(t))).toEqual([])
    await expect(page.locator('main svg.recharts-surface[tabindex]')).toHaveCount(0)
  })

  test('the overview scatter card hugs its chart on a 1440 px laptop', async ({ page }) => {
    test.skip(test.info().project.name !== 'desktop', 'the side-by-side layout is desktop only')
    await page.setViewportSize({ width: 1440, height: 900 })
    await page.goto('/nba')
    const svg = page.locator('main .recharts-scatter-symbol').first().locator('xpath=ancestor::*[local-name()="svg"][1]')
    await expect(svg).toBeAttached()
    await page.waitForLoadState('networkidle')
    const gap = await svg.evaluate((el) => {
      let card: Element | null = el.parentElement
      while (card && !card.classList.contains('card')) card = card.parentElement
      const c = (card ?? el.closest('section') ?? el.parentElement!).getBoundingClientRect()
      return c.bottom - el.getBoundingClientRect().bottom
    })
    expect(gap).toBeLessThan(80)
  })
})
