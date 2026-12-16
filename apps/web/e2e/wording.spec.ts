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

// A past season is not "this season": the hero names the season it shows.
test('an earlier NBA season on a profile is named, not called this season', async ({ page, request }) => {
  const id = (await (await request.get('/api/v1/players?page_size=1')).json()).items[0].player_id
  const info = await (await request.get(`/api/v1/players/${id}`)).json()
  const played = (info.seasons as { season: string; games: number }[]).filter((s) => s.games > 0).map((s) => s.season).sort()
  test.skip(played.length < 2, 'needs a player with two played seasons')
  const s = played[0]
  await page.goto(`/nba/players/${id}?season=${s}`)
  const hero = page.getByTestId('profile-hero')
  await expect(hero).toContainText(`in ${s}`, { timeout: 20_000 })
  await expect(hero).not.toContainText('this season')
})

// A deferred contract with no salary on file once read "Unavailable" and "Paid this season; the
// rest is deferred" in the same card. The demo has no MLB data, so the player is served from a fixture.
test('an MLB profile without a salary does not call it paid and deferred', async ({ page }) => {
  const season = 2025
  const row = {
    season, team: 'AAA', teams: ['AAA'], position: 'DH', role: null, games: 150, pa: 600, bf: 0, runs_bat: 40, runs_pit: 0,
    salary: null, salary_known: false, salary_note: 'Most of his contract is deferred: he is paid a small part now and the rest after it ends.',
    games_by_position: {}, stats: {}, in_pool: true, jobs: [], rar: 50, value: 40e6, value_lo: 30e6, value_hi: 50e6, surplus: null,
    market_estimate: 30e6, market_lo: 20e6, market_hi: 40e6,
  }
  const player = { id: 'testd001', name: 'Test Deferred', position: 'DH', role: null, birth_date: null, debut_season: 2018, latest_team: 'AAA', mlbam_id: null, bbref_id: null, latest_season: season, last_salary_season: 2024, not_valued_reason: null, seasons: [row] }
  const meta = { available: true, latest_season: season, last_salary_season: 2024, default_season: season, seasons: [{ season, players: 1, payroll: null, salary_known: false }] }
  await page.route('**/api/v1/mlb/meta', (route) => route.fulfill({ json: meta }))
  await page.route('**/api/v1/mlb/players/testd001*', (route) => route.fulfill({ json: player }))
  await page.goto('/mlb/players/testd001')
  await expect(page.getByRole('heading', { level: 1, name: 'Test Deferred' })).toBeVisible({ timeout: 20_000 })
  const paid = page.locator('.label').filter({ hasText: /^Paid \(salary\)/ }).locator('..')
  await expect(paid).toBeVisible()
  await expect(paid).not.toContainText('deferred')
  await expect(page.getByTestId('profile-hero').getByTestId('salary-note')).toHaveText(/^His /)
})
