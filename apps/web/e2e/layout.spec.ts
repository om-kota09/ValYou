import { expect, test, type Page } from '@playwright/test'

// Small phones (iPhone SE, older Androids) are 320 CSS pixels wide. Nothing on a page may push the
// document wider than the screen: that shows up as a sideways scroll on every page.
test.use({ viewport: { width: 320, height: 640 } })

const PAGES = ['/', '/nba', '/nba/players', '/nba/compare', '/nba/scenario', '/nba/models', '/nfl', '/nfl/players', '/nfl/models', '/mlb', '/mlb/players', '/mlb/models']

async function sidewaysOverflow(page: Page): Promise<number> {
  await page.waitForLoadState('networkidle')
  await page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished)))
  return page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
}

test.beforeEach(() => {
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
