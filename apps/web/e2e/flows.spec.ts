import { expect, test, type APIRequestContext } from '@playwright/test'

// End-to-end flows against a running API with ingested data and a promoted model. They pick
// players from the API, so they work against the historical snapshot and the synthetic demo.
async function topPlayers(request: APIRequestContext) {
  const meta = await (await request.get('/api/v1/meta')).json()
  const season = meta.default_season as string
  const res = await (await request.get(`/api/v1/players?season=${season}&sort=value&page_size=5`)).json()
  return { season, players: res.items as { player_id: number; name: string }[] }
}

test('overview loads with headline numbers', async ({ page }) => {
  await page.goto('/nba')
  await expect(page.getByRole('heading', { level: 1, name: /What NBA players are worth/ })).toBeVisible()
  await expect(page.getByText('valyou').filter({ visible: true }).first()).toBeVisible()
  await expect(page.locator('table.data tbody tr').first()).toBeVisible()
  // Every season has a comparison chart: against salary, or against the market estimate.
  await expect(page.getByText(/Who is underpaid, who is overpaid|Worth against typical pay/).first()).toBeVisible()
  await expect(page.locator('.recharts-scatter-symbol').first()).toBeVisible()
  await page.screenshot({ path: 'e2e/out/overview.png', fullPage: true })
})

test('search opens a player profile and window change updates the URL', async ({ page, request }) => {
  const { players } = await topPlayers(request)
  const name = players[0].name
  await page.goto('/nba')
  await page.getByPlaceholder(/Search any player/).fill(name.slice(0, 6))
  await page.getByRole('option', { name: new RegExp(name) }).first().click()
  await expect(page).toHaveURL(/\/nba\/players\/\d+/)
  await expect(page.getByRole('heading', { name })).toBeVisible()
  await expect(page.getByText(/Worth this season/i).first()).toBeVisible()
  await page.screenshot({ path: 'e2e/out/profile.png', fullPage: true })
  await page.getByRole('radio', { name: /Last 30 days/i }).click()
  await expect(page).toHaveURL(/window=last_30_days/)
  await expect(page.getByText(/Worth this season/i).first()).toBeVisible()
})

test('overview links keep the season, and the top table leads to its full ranking', async ({ page }) => {
  // The NBA demo has salaries through 2019-20, so 2018-19 shows the "Most underpaid" table.
  await page.goto('/nba?season=2018-19')
  const card = page.locator('section.card').filter({ has: page.getByRole('heading', { name: 'Most underpaid', exact: true }) })
  const first = card.locator('table.data tbody tr').first().getByRole('link')
  const name = (await first.textContent())!.trim()
  await first.click()
  await expect(page).toHaveURL(/\/nba\/players\/\d+\?season=2018-19/)
  await expect(page.locator('.eyebrow').first()).toContainText('2018-19')
  await page.goBack()
  await card.getByRole('link', { name: /See the full ranking/ }).click()
  await expect(page).toHaveURL(/\/nba\/players\?/)
  await expect(page).toHaveURL(/season=2018-19/)
  await expect(page).toHaveURL(/sort=surplus/)
  await expect(page).toHaveURL(/order=desc/)
  await expect(page).toHaveURL(/min_games=20/)
  await expect(page.locator('table.data tbody tr').first().getByRole('link').first()).toHaveText(name)
})

test('players table lists the league', async ({ page }) => {
  await page.goto('/nba/players')
  await expect(page.locator('table.data tbody tr').first()).toBeVisible()
  await page.screenshot({ path: 'e2e/out/players.png', fullPage: true })
})

test('compare aligns two players', async ({ page, request }) => {
  const { season, players } = await topPlayers(request)
  await page.goto(`/nba/compare?ids=${players[0].player_id},${players[1].player_id}&season=${season}`)
  await expect(page.getByRole('cell', { name: 'Worth', exact: true })).toBeVisible()
  await page.screenshot({ path: 'e2e/out/compare.png', fullPage: true })
})

test('compare suggests players when none are chosen', async ({ page }) => {
  await page.goto('/nba/compare')
  await page.getByRole('button', { name: 'Compare the top 3' }).click()
  await expect(page.getByRole('cell', { name: 'Worth', exact: true })).toBeVisible()
})

test('scenario lab runs a simulation', async ({ page, request }) => {
  const { season, players } = await topPlayers(request)
  await page.goto(`/nba/scenario?player=${players[0].player_id}&season=${season}`)
  await page.getByRole('button', { name: /Run scenario/i }).click()
  await expect(page.getByText(/P10/).first()).toBeVisible({ timeout: 45_000 })
  await expect(page.getByText(/stale/)).toHaveCount(0)
  await page.screenshot({ path: 'e2e/out/scenario.png', fullPage: true })
})

test('models and data page shows the champion and coverage', async ({ page }) => {
  await page.goto('/nba/models')
  await expect(page.getByRole('heading', { name: /Models & Data/ })).toBeVisible()
  await expect(page.getByText(/champion/i).first()).toBeVisible()
  await page.screenshot({ path: 'e2e/out/models.png', fullPage: true })
})

test('the league switch opens the NFL pages, with or without NFL data', async ({ page, request }) => {
  const meta = await (await request.get('/api/v1/nfl/meta')).json()
  await page.goto('/')
  await page.getByRole('group', { name: 'League' }).getByRole('link', { name: 'NFL' }).click()
  await expect(page).toHaveURL(/\/nfl$/)
  if (!meta.available) {
    // The demo build has no NFL data: every NFL page says so instead of failing.
    await expect(page.getByRole('heading', { level: 1, name: /NFL data is not loaded/ })).toBeVisible()
    await page.goto('/nfl/models')
    await expect(page.getByRole('heading', { level: 1, name: /NFL data is not loaded/ })).toBeVisible()
    return
  }
  await expect(page.getByRole('heading', { level: 1, name: /What NFL players are worth/ })).toBeVisible()
  await page.goto('/nfl/players')
  await page.locator('table.data tbody a').first().click()
  await expect(page).toHaveURL(/\/nfl\/players\//)
  await expect(page.getByText(/Season by season/)).toBeVisible()
})

test('the home page leads to all three leagues, and old NBA links still work', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1, name: /What players are worth/ })).toBeVisible()
  for (const name of [/NBA players/, /NFL players/, /MLB players/]) await expect(page.getByRole('heading', { name })).toBeVisible()
  await page.screenshot({ path: 'e2e/out/home.png', fullPage: true })
  await page.goto('/players')
  await expect(page).toHaveURL(/\/nba\/players$/)
})

test('the MLB pages load, with or without MLB data', async ({ page, request }) => {
  const meta = await (await request.get('/api/v1/mlb/meta')).json()
  await page.goto('/')
  await page.getByRole('group', { name: 'League' }).getByRole('link', { name: 'MLB' }).click()
  await expect(page).toHaveURL(/\/mlb$/)
  if (!meta.available) {
    await expect(page.getByRole('heading', { level: 1, name: /MLB data is not loaded/ })).toBeVisible()
    return
  }
  await expect(page.getByRole('heading', { level: 1, name: /What MLB players are worth/ })).toBeVisible()
  await page.goto('/mlb/players')
  await page.locator('table.data tbody a').first().click()
  await expect(page).toHaveURL(/\/mlb\/players\//)
  await expect(page.getByText(/Season by season/)).toBeVisible()
  await page.goto('/mlb/models')
  await expect(page.getByText(/copyrighted by Retrosheet/)).toBeVisible()
})
