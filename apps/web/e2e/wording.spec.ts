import { expect, test, type Page } from '@playwright/test'

// Dollar figures are written $59.9M, $715K, $1.27B everywhere. A sentence that lowercased the
// verdict once printed "underpaid by about $59.9m".
async function lowercaseAmounts(page: Page): Promise<string[]> {
  await expect(page.getByText(/^His play was worth/).first()).toBeVisible({ timeout: 20_000 })
  const text = await page.locator('main').innerText()
  return text.match(/\$[\d.,]+[kmb]\b/g) ?? []
}

test.beforeEach(() => {
  test.skip(test.info().project.name !== 'desktop', 'text only; one project is enough')
})

test('NBA profile writes dollar amounts with capital units', async ({ page, request }) => {
  const r = await request.get('/api/v1/players?page_size=5')
  for (const item of (await r.json()).items.slice(0, 3)) {
    await page.goto(`/nba/players/${item.player_id}`)
    expect(await lowercaseAmounts(page), `player ${item.player_id}`).toEqual([])
  }
})

test('MLB and NFL profiles write dollar amounts with capital units', async ({ page, request }) => {
  for (const league of ['mlb', 'nfl'] as const) {
    const meta = await (await request.get(`/api/v1/${league}/meta`)).json()
    if (!meta.available) continue
    const season = league === 'mlb' ? meta.last_salary_season ?? meta.default_season : meta.default_season
    const list = await (await request.get(`/api/v1/${league}/players?season=${season}&page_size=3`)).json()
    for (const item of list.items) {
      await page.goto(`/${league}/players/${item.id}?season=${season}`)
      expect(await lowercaseAmounts(page), `${league} ${item.id}`).toEqual([])
    }
  }
})
