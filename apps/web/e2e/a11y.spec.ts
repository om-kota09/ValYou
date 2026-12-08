import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'

// Every main page, checked against WCAG 2.1 A and AA rules. Serious and critical findings fail.
const PAGES = [
  '/',
  '/nba',
  '/nba/players',
  '/nba/compare',
  '/nba/scenario',
  '/nba/models',
  '/nfl',
  '/nfl/players',
  '/nfl/models',
  '/mlb',
  '/mlb/players',
  '/mlb/models',
]

async function seriousViolations(page: Page): Promise<string[]> {
  await page.waitForLoadState('networkidle')
  // Let entrance animations settle: mid-fade text would be measured at partial opacity.
  await page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished)))
  const result = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
  return result.violations
    .filter((v) => v.impact === 'serious' || v.impact === 'critical')
    .map((v) => `${page.url()} ${v.id}: ${v.help} (${v.nodes.length}) e.g. ${v.nodes[0]?.target.join(' ')}`)
}

for (const path of PAGES) {
  test(`no serious accessibility violations on ${path}`, async ({ page }) => {
    await page.goto(path)
    await expect(page.locator('main h1').first()).toBeVisible()
    expect(await seriousViolations(page)).toEqual([])
  })
}

test('no serious accessibility violations on a player profile', async ({ page, request }) => {
  const r = await request.get('/api/v1/players?page_size=1')
  const id = (await r.json()).items[0].player_id
  await page.goto(`/nba/players/${id}`)
  await expect(page.getByText(/Worth this season/i).first()).toBeVisible()
  expect(await seriousViolations(page)).toEqual([])
})

test('no serious accessibility violations in the dark theme', async ({ page }) => {
  test.setTimeout(PAGES.length * 20_000)
  await page.emulateMedia({ colorScheme: 'dark' })
  for (const path of PAGES) {
    await page.goto(path)
    await expect(page.locator('main h1').first()).toBeVisible()
    expect(await seriousViolations(page)).toEqual([])
  }
})

test('no serious accessibility violations on an NFL player profile', async ({ page, request }) => {
  const meta = await (await request.get('/api/v1/nfl/meta')).json()
  test.skip(!meta.available, 'no NFL build on this server')
  const r = await request.get(`/api/v1/nfl/players?season=${meta.default_season}&page_size=1`)
  await page.goto(`/nfl/players/${(await r.json()).items[0].id}`)
  await expect(page.getByText(/Season by season/)).toBeVisible()
  expect(await seriousViolations(page)).toEqual([])
})

test('no serious accessibility violations on an MLB player profile', async ({ page, request }) => {
  const meta = await (await request.get('/api/v1/mlb/meta')).json()
  test.skip(!meta.available, 'no MLB build on this server')
  const r = await request.get(`/api/v1/mlb/players?season=${meta.default_season}&page_size=1`)
  await page.goto(`/mlb/players/${(await r.json()).items[0].id}`)
  await expect(page.getByText(/Season by season/)).toBeVisible()
  expect(await seriousViolations(page)).toEqual([])
})
