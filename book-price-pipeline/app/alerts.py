"""Notices when a scrape looks broken, usually because the site's HTML changed."""
import logging

import httpx

log = logging.getLogger(__name__)

MAX_INVALID_RATIO = 0.2   # more than 20% rejected items is suspicious
MIN_ITEM_RATIO = 0.5      # fewer than half of last run's items is suspicious


def check_health(stats, previous_items: int | None) -> list[str]:
    alerts = []
    valid = stats.items["new"] + stats.items["changed"] + stats.items["unchanged"]
    invalid = stats.items["invalid"]

    if stats.pages_failed:
        alerts.append(f"{stats.pages_failed} page(s) failed to download or process")
    if stats.empty_pages:
        alerts.append(f"no items found on {len(stats.empty_pages)} page(s),"
                      f" e.g. {stats.empty_pages[0]}: HTML may have changed")
    if invalid and invalid / (valid + invalid) > MAX_INVALID_RATIO:
        alerts.append(f"{invalid} of {valid + invalid} items failed validation")
    if previous_items and valid < previous_items * MIN_ITEM_RATIO:
        alerts.append(f"item count dropped from {previous_items} to {valid}")
    return alerts


async def send_alerts(alerts: list[str], webhook_url: str) -> None:
    for alert in alerts:
        log.error("ALERT: %s", alert)
    if not alerts or not webhook_url:
        return
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            text = "Scraper alert:\n" + "\n".join(alerts)
            response = await client.post(webhook_url, json={"text": text, "content": text})
            response.raise_for_status()
    except httpx.HTTPError:
        log.exception("could not deliver the alert to the webhook")
