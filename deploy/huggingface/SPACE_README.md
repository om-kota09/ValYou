---
title: ValYou
emoji: 🏀
colorFrom: indigo
colorTo: blue
sdk: docker
app_port: 8080
pinned: false
short_description: NBA player valuation from public historical data
---

# ValYou · NBA player valuation

Estimates each NBA player's on-court contribution, converts it to a dollar value and compares it
with salary, from a dated public snapshot of the 2010-11 to 2023-24 seasons. Nothing here is live.

Data: box scores from [NocturneBear/NBA-Data-2010-2024](https://github.com/NocturneBear/NBA-Data-2010-2024),
RAPTOR ratings by FiveThirtyEight (CC BY 4.0), and community-compiled salaries through 2019-20.
Estimates are model outputs with stated uncertainty, not official figures. Source code and
methodology: see the project repository.

This Space is built by `deploy/huggingface/deploy.py`; edit the repository, not this Space.
