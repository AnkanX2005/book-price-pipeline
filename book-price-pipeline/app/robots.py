"""Reads the site's robots.txt so we only fetch what we are allowed to."""
from urllib.parse import urljoin
from urllib.robotparser import RobotFileParser

import httpx


async def load_robots(start_url: str, user_agent: str, timeout: float,
                      transport=None) -> RobotFileParser:
    robots = RobotFileParser()
    try:
        async with httpx.AsyncClient(
            headers={"User-Agent": user_agent}, timeout=timeout,
            follow_redirects=True, transport=transport,
        ) as client:
            response = await client.get(urljoin(start_url, "/robots.txt"))
    except httpx.HTTPError:
        robots.disallow_all = True      # cannot check the rules: do not scrape
        return robots

    if response.status_code == 200:
        robots.parse(response.text.splitlines())
    elif 400 <= response.status_code < 500:
        robots.allow_all = True         # no robots.txt file: nothing is forbidden
    else:
        robots.disallow_all = True      # server trouble: be careful
    return robots
