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

test('compare suggests players when none are chosen', async ({ page }, testInfo) => {
  await page.goto('/nba/compare')
  await page.getByRole('button', { name: 'Compare the top 3' }).click()
  await expect(page.getByRole('cell', { name: 'Worth', exact: true })).toBeVisible()
  // Every worth bar draws its likely range, and every player keeps an x-axis label.
  await expect(page.locator('[data-testid=range-whisker]')).toHaveCount(3)
  await expect(page.locator('.recharts-xAxis-tick-labels .recharts-cartesian-axis-tick-value').filter({ visible: true })).toHaveCount(3)
  // Driver rows show readable names, not raw feature codes such as pts_100.
  await expect(page.getByRole('cell', { name: /_100\b/ })).toHaveCount(0)
  if (testInfo.project.name !== 'desktop') return
  const bar = page.locator('.recharts-bar-rectangle').first()
  await bar.hover()
  const tip = page.locator('[data-testid=chart-tip]')
  await expect(tip).toContainText('likely')
  await page.getByRole('button', { name: 'Switch to dark theme' }).click()
  await page.mouse.move(0, 0)
  await bar.hover()
  await expect(tip).toBeVisible()
  expect(await tip.evaluate((el) => getComputedStyle(el).backgroundColor)).not.toBe('rgb(255, 255, 255)')
})

test('compare keeps four player names apart on a 320px phone', async ({ page, request }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop', 'sets its own viewport')
  const items = (await (await request.get('/api/v1/players?sort=value&order=desc&min_games=20&page_size=4')).json()).items as { player_id: number }[]
  await page.setViewportSize({ width: 320, height: 800 })
  await page.goto(`/nba/compare?ids=${items.map((r) => r.player_id).join(',')}`)
  const ticks = page.locator('.recharts-xAxis-tick-labels .recharts-cartesian-axis-tick-value').filter({ visible: true })
  await expect(ticks).toHaveCount(4)
  await expect(page.locator('[data-testid=range-whisker]')).toHaveCount(4)
  const boxes = await ticks.evaluateAll((els) => els.map((el) => el.getBoundingClientRect()).map((r) => ({ left: r.left, right: r.right })))
  boxes.sort((x, y) => x.left - y.left)
  for (let i = 1; i < boxes.length; i++) expect(boxes[i].left).toBeGreaterThanOrEqual(boxes[i - 1].right)
})

test('compare names a single chosen player', async ({ page, request }) => {
  const first = (await (await request.get('/api/v1/players?page_size=1')).json()).items[0] as { player_id: number; name: string }
  await page.goto(`/nba/compare?ids=${first.player_id}`)
  await expect(page.getByRole('button', { name: `Remove ${first.name}` })).toBeVisible()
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

// The first screen shows the product working: each loaded league names its top player of the
// season, with his worth and the verdict, and a wide screen draws that player's likely range.
test('the home page names each league top player and links to his season', async ({ page, request }, testInfo) => {
  const meta = await (await request.get('/api/v1/meta')).json()
  const season = meta.default_season as string
  const salaried = (meta.seasons as { id: string; has_salary: boolean }[]).find((s) => s.id === season)?.has_salary
  const sort = salaried ? 'surplus' : 'value_vs_market'
  const top = (await (await request.get(`/api/v1/players?season=${season}&sort=${sort}&order=desc&min_games=20&page_size=1`)).json()).items[0] as { player_id: number; name: string }
  await page.goto('/')
  const link = page.getByRole('link', { name: new RegExp(top.name) })
  await expect(link).toHaveAttribute('href', new RegExp(`^/nba/players/${top.player_id}\\?season=${season}$`))
  // Without salaries the verdict compares worth with typical pay.
  if (!salaried) await expect(link).toContainText(/typical/)
  const nfl = await (await request.get('/api/v1/nfl/meta')).json()
  const mlb = await (await request.get('/api/v1/mlb/meta')).json()
  if (!mlb.available) await expect(page.getByText(/MLB 20\d\d/)).toHaveCount(0)
  if (!nfl.available) await expect(page.getByText(/NFL 20\d\d/)).toHaveCount(0)
  const range = page.locator('figure[aria-label*="likely"]')
  if (testInfo.project.name === 'desktop') await expect(range).toBeVisible()
  else await expect(range).toHaveCount(0)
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

// The demo server has no NFL or MLB build, so these list checks answer meta and players from
// fixtures: they pin the page's behaviour, and the API side is pinned by pytest.
const MLB_ROW = { team: 'AAA', label: '1B', position: '1B', role: null, games: 150, pa: 600, bf: 0, salary: null, in_pool: true, runs_per_pa: 0.02, rar: 10, value_lo: 4e6, value_hi: 8e6, surplus: null, market_lo: 1e6, market_hi: 2e6 }
const NFL_ROW = { team: 'AAA', position: 'QB', games: 17, plays: 600, offense_share: 1, defense_share: null, snap_share: 1, cap_number: 30e6, in_pool: true, epa_per_play: 0.1, shrunk_epa_per_play: 0.1, par: 100, value_lo: 30e6, value_hi: 50e6, market_lo: 25e6, market_hi: 45e6 }

async function mockLeagueList(page: import('@playwright/test').Page, league: 'mlb' | 'nfl') {
  const season = 2025
  const meta =
    league === 'mlb'
      ? { available: true, latest_season: season, last_salary_season: 2024, default_season: season, seasons: [{ season: 2024, players: 2, payroll: null, salary_known: true }, { season, players: 2, payroll: null, salary_known: false }] }
      : { available: true, latest_season: season, latest_week: 18, default_season: season, seasons: [{ season, players: 2, salary_cap: 279.2e6, scheduled_games: 17, in_progress: false }] }
  const items =
    league === 'mlb'
      ? [{ ...MLB_ROW, id: 'testa001', name: 'Test Plus', value: 6e6, market_estimate: 1e6 }, { ...MLB_ROW, id: 'testb001', name: 'Test Minus', value: 20e6, market_estimate: 23e6 }]
      : [{ ...NFL_ROW, id: '00-T1', name: 'Test Passer', value: 41e6, surplus: 11e6, market_estimate: 35e6 }]
  await page.route(`**/api/v1/${league}/meta`, (route) => route.fulfill({ json: meta }))
  await page.route(
    (url) => url.pathname === `/api/v1/${league}/players`,
    (route) => route.fulfill({ json: { season, ...(league === 'mlb' ? { salary_known: false } : {}), total: items.length, items } }),
  )
}

for (const league of ['mlb', 'nfl'] as const) {
  test(`the ${league.toUpperCase()} list sorts names A to Z on the first click`, async ({ page }) => {
    await mockLeagueList(page, league)
    await page.goto(`/${league}/players`)
    await expect(page.locator('table.data tbody tr').first()).toBeVisible()
    await page.getByRole('columnheader', { name: 'Player' }).getByRole('button').click()
    await expect(page).toHaveURL(/sort=name/)
    await expect(page).toHaveURL(/order=asc/)
    await page.getByRole('columnheader', { name: 'Verdict' }).getByRole('button').click()
    await expect(page).toHaveURL(/sort=surplus/)
    await expect(page).toHaveURL(/order=desc/)
  })
}

test('the MLB list has no Salary column in a season without salaries', async ({ page }) => {
  await mockLeagueList(page, 'mlb')
  await page.goto('/mlb/players')
  await expect(page.locator('table.data tbody tr').first()).toBeVisible()
  await expect(page.getByRole('columnheader', { name: 'Verdict' })).toBeVisible()
  await expect(page.getByRole('columnheader', { name: 'Salary' })).toHaveCount(0)
  await expect(page.locator('table.data tbody tr').first().locator('td')).toHaveCount(8)
})

test('a page whose code fails to load shows an error under the header, without a reload loop', async ({ page }, testInfo) => {
  // A reload for this path already happened (the guard is set), so the boundary shows its message.
  await page.addInitScript(() => sessionStorage.setItem('valyou-chunk-reload', '/nba/scenario'))
  // Dev serves /src/pages/ScenarioLab.tsx, a build serves assets/ScenarioLab-*.js: abort both.
  await page.route((url) => /\/ScenarioLab[^/]*$/.test(url.pathname), (route) => route.abort())
  let loads = 0
  page.on('load', () => loads++)
  await page.goto('/nba')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  if (testInfo.project.name !== 'desktop') await page.getByRole('button', { name: 'Menu' }).click()
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Scenario Lab' }).click()
  await expect(page).toHaveURL(/\/nba\/scenario$/)
  await expect(page.getByRole('alert')).toContainText('problem')
  await expect(page.getByRole('button', { name: 'Reload' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'ValYou home' })).toBeVisible()
  if (testInfo.project.name === 'desktop') await expect(page.getByRole('navigation', { name: 'Main' })).toBeVisible()
  expect(loads).toBe(1)
})

test('a server that is waking up gets plain error copy', async ({ page }) => {
  await page.route('**/api/v1/overview*', (route) => route.fulfill({ status: 502, body: '<html>' }))
  await page.goto('/nba')
  // Server errors are retried three times (about 7 seconds) before the message shows.
  await expect(page.getByText(/waking up/).first()).toBeVisible({ timeout: 20_000 })
  await expect(page.getByText(/backend/)).toHaveCount(0)
  await expect(page.getByText(/502/)).toHaveCount(0)
})

test('the NFL and MLB pages say plainly when their data is not loaded', async ({ page, request }) => {
  for (const league of ['nfl', 'mlb'] as const) {
    const meta = await (await request.get(`/api/v1/${league}/meta`)).json()
    if (meta.available) continue
    await page.goto(`/${league}`)
    await expect(page.getByText(/not loaded on this site yet/).first()).toBeVisible()
    await expect(page.getByText(/Run `|valyou /)).toHaveCount(0)
  }
})

test('a bad address lands on a not-found page with a search and links onward', async ({ page }) => {
  await page.goto('/nba/nope')
  await expect(page.getByRole('heading', { level: 1, name: /not found/i })).toBeVisible()
  await expect(page.locator('main').getByRole('combobox')).toBeVisible()
  await expect(page.locator('main a[href="/nba"]')).toBeVisible()
  await expect(page.locator('main a[href="/nba/players"]')).toBeVisible()
  await expect(page).toHaveTitle(/not found/i)
})

test('an unknown player id shows the not-found page, without a Retry that cannot work', async ({ page }) => {
  await page.goto('/nba/players/99999999')
  // The page waits for the API's 404, which a cold dev server can take several seconds to send.
  await expect(page.getByRole('heading', { level: 1, name: /not found/i })).toBeVisible({ timeout: 20_000 })
  await expect(page.locator('main').getByRole('combobox')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Retry' })).toHaveCount(0)
  await expect(page).toHaveTitle(/not found/i)
})

test('a player id that is not a number sends no request and shows no validation text', async ({ page }) => {
  const bad: string[] = []
  page.on('request', (r) => {
    if (/\/api\/v1\/players\/(NaN|abc)/.test(r.url())) bad.push(r.url())
  })
  await page.goto('/nba/players/abc')
  await expect(page.getByRole('heading', { level: 1, name: /not found/i })).toBeVisible({ timeout: 20_000 })
  await page.waitForLoadState('networkidle')
  await expect(page.getByText(/int_parsing/)).toHaveCount(0)
  expect(bad).toEqual([])
})

test('the off-season page always has a heading, and its tab is hidden while there are no moves', async ({ page, request }, testInfo) => {
  const meta = await (await request.get('/api/v1/meta')).json()
  await page.goto('/nba/offseason')
  await expect(page.getByRole('heading', { level: 1, name: /off-season moves/i })).toBeVisible()
  // The tab waits for the meta; the footer shows the meta's game date once it has arrived.
  await expect(page.getByRole('contentinfo').getByText(/Games through/)).toBeVisible()
  if (testInfo.project.name !== 'desktop') await page.getByRole('button', { name: 'Menu' }).click()
  const nav = page.getByRole('navigation', { name: 'Main' })
  await expect(nav.getByRole('link', { name: 'Players' })).toBeVisible()
  const hasMoves = meta.freshness?.latest_move_date != null || meta.freshness?.upcoming_season != null
  await expect(nav.getByRole('link', { name: 'Off-season' })).toHaveCount(hasMoves ? 1 : 0)
})

test('a new page opens at the top with focus on it, and Back keeps the place', async ({ page }) => {
  await page.goto('/nba/players')
  const last = page.locator('table.data tbody tr').last().getByRole('link').first()
  await last.scrollIntoViewIfNeeded()
  expect(await page.evaluate(() => scrollY)).toBeGreaterThan(0)
  await last.click()
  await expect(page).toHaveURL(/\/nba\/players\/\d+/)
  // The list can stay on screen for a moment after the address changes, while the profile's code loads.
  await expect(page.locator('main h1')).toBeVisible()
  await expect(page.locator('main h1')).not.toHaveText('Every player in the league pool')
  await expect(page.locator('main')).toBeFocused()
  await expect.poll(() => page.evaluate(() => scrollY)).toBe(0)
  await page.goBack()
  await expect(page.locator('table.data tbody tr').last()).toBeVisible()
  await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(0)
})

test('a page change is announced by its title', async ({ page }, testInfo) => {
  await page.goto('/nba')
  // The overview's data can be slow on a cold server; the header works without it.
  if (testInfo.project.name !== 'desktop') await page.getByRole('button', { name: 'Menu' }).click()
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Players' }).click()
  await expect(page).toHaveURL(/\/nba\/players$/)
  await expect(page.getByRole('status').filter({ hasText: 'Players' })).toBeAttached()
})

test('a profile tab is titled with the player name', async ({ page, request }) => {
  const first = (await (await request.get('/api/v1/players?page_size=1')).json()).items[0] as { player_id: number; name: string }
  await page.goto(`/nba/players/${first.player_id}`)
  const escaped = first.name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  await expect(page).toHaveTitle(new RegExp(`^${escaped} ·`), { timeout: 20_000 })
})

test('typing in the Players name filter keeps focus and the scroll position', async ({ page }) => {
  await page.goto('/nba/players')
  await expect(page.locator('table.data tbody tr').first()).toBeVisible()
  const input = page.getByLabel('Name')
  await input.click()
  const before = await page.evaluate(() => scrollY)
  await input.pressSequentially('jo', { delay: 50 })
  await expect(page).toHaveURL(/q=jo/)
  await expect(input).toBeFocused()
  expect(await page.evaluate(() => scrollY)).toBe(before)
})

test('every page footer links to the source code, the API docs and the method', async ({ page }) => {
  for (const path of ['/', '/nba', '/nba/nope']) {
    await page.goto(path)
    const footer = page.getByRole('contentinfo')
    await expect(footer.locator('a[href*="github.com/om-kota09/ValYou"]').first()).toBeVisible()
    await expect(footer.getByRole('link', { name: /^API$/ })).toHaveAttribute('href', '/api/v1/docs')
    if (path === '/nba') await expect(footer.locator('a[href="/nba/models"]')).toBeVisible()
  }
})

test('a shared link unfurls into a card with an image, and robots.txt is a real file', async ({ page, request }) => {
  await page.goto('/')
  await expect(page.locator('meta[property="og:image"]')).toHaveAttribute('content', /^https:\/\/.+\/og\.png$/)
  await expect(page.locator('meta[name="twitter:card"]')).toHaveAttribute('content', 'summary_large_image')
  expect(await page.content()).not.toContain('%SITE_URL%')
  const og = await request.get('/og.png')
  expect(og.status()).toBe(200)
  expect(og.headers()['content-type']).toContain('image/png')
  const robots = await request.get('/robots.txt')
  expect(robots.status()).toBe(200)
  expect(robots.headers()['content-type']).not.toContain('html')
})

// The core answer, worth against pay and who comes out ahead, sits in the profile hero, where a
// phone shows it without scrolling. Verdict words are set in the sans face, dollar figures in mono.
test('the profile hero shows worth, pay and the verdict above the fold', async ({ page, request }, testInfo) => {
  const id = (await (await request.get('/api/v1/players?page_size=1')).json()).items[0].player_id
  await page.goto(`/nba/players/${id}`)
  const hero = page.getByTestId('profile-hero')
  const verdict = hero.getByTestId('hero-verdict')
  await expect(verdict).toContainText(/Underpaid|Overpaid|Paid about right|typical/, { timeout: 20_000 })
  const pay = hero.getByTestId('hero-pay')
  await expect(pay).toContainText(/^(Paid|Typical pay) \$/)
  const box = (await verdict.boundingBox())!
  const avatar = (await page.getByTestId('profile-avatar').filter({ visible: true }).boundingBox())!
  if (testInfo.project.name === 'mobile') {
    expect(box.y + box.height).toBeLessThan(page.viewportSize()!.height)
    expect(avatar.height).toBeLessThanOrEqual(64)
  } else {
    expect(avatar.height).toBe(112)
  }
  const font = (l: import('@playwright/test').Locator) => l.evaluate((el) => getComputedStyle(el).fontFamily)
  expect(await font(verdict)).not.toContain('Mono')
  expect(await font(pay.locator('.figure'))).toContain('Mono')
  // The season card drops the repeated verdict but keeps the pay detail the hero has no room for.
  const card = page.locator('section.card').filter({ hasText: 'Impact on the court' })
  await expect(card.locator('.label').filter({ hasText: /^Verdict$/ })).toHaveCount(0)
  await expect(card.locator('.label').filter({ hasText: /^Paid$/ })).toHaveCount(1)
})

// The breakdown rebuilds worth from the valuation payload, so its last row must land on the hero figure.
test('the profile shows how its dollar figure is built, ending on the hero figure', async ({ page, request }) => {
  const id = (await (await request.get('/api/v1/players?page_size=1')).json()).items[0].player_id
  await page.goto(`/nba/players/${id}`)
  const worth = page.getByTestId('hero-worth')
  await expect(worth).toHaveText(/^\$/, { timeout: 20_000 })
  const details = page.getByTestId('value-breakdown')
  await expect(details).not.toHaveAttribute('open', '')
  const summary = details.locator('summary')
  await expect(summary).toContainText('How this figure is built')
  await summary.focus()
  await page.keyboard.press('Enter')
  await expect(details).toHaveAttribute('open', '')
  const total = details.getByTestId('breakdown-total')
  await expect(total).toBeVisible()
  await expect(total).toHaveText((await worth.textContent())!.trim())
  await expect(details.locator('[data-testid=breakdown-step]')).toHaveCount(5)
  const font = await details.locator('[data-testid=breakdown-step] .figure').first().evaluate((el) => getComputedStyle(el).fontFamily)
  expect(font).toContain('Mono')
})

test('a player at or below replacement level is shown getting the baseline', async ({ page, request }) => {
  const id = (await (await request.get('/api/v1/players?page_size=1')).json()).items[0].player_id
  await page.route(/\/api\/v1\/players\/\d+\/valuation/, async (route) => {
    const res = await route.fetch()
    const body = await res.json()
    body.value.points_above_replacement = -12
    body.value.estimate = body.assumptions.baseline_salary
    await route.fulfill({ response: res, json: body })
  })
  await page.goto(`/nba/players/${id}`)
  await expect(page.getByTestId('hero-worth')).toHaveText(/^\$/, { timeout: 20_000 })
  const details = page.getByTestId('value-breakdown')
  await details.locator('summary').click()
  await expect(details).toContainText('At or below replacement level, so he gets the baseline')
  await expect(details.getByTestId('breakdown-total')).toHaveText((await page.getByTestId('hero-worth').textContent())!.trim())
})
