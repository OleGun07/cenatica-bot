"""Anonymous, low-rate diagnostic probe for the public Perekrestok website.

The probe uses a clean Chromium context and ordinary visible UI controls.\nA commit message containing [probe] enables its one-time GitHub Actions run. It does
not sign in, solve CAPTCHAs, reuse cookies, call private APIs, or circumvent
anti-bot/access controls. Product extraction is performed only after the
requested delivery address is visibly confirmed.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from playwright.async_api import (
    Browser,
    Locator,
    Page,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
)

START_URL = "https://www.perekrestok.ru/"
DELIVERY_ADDRESS = "Москва, Строгинский бульвар, 1"
ADDRESS_PARTS = ("строгинский", "1")
PRICE_RE = re.compile(r"(?<!\d)(\d[\d\s\u00a0]*(?:[,.]\d{1,2})?)\s*₽")
BLOCK_RE = re.compile(
    r"captcha|капч|проверка браузера|доступ ограничен|unusual traffic|access denied|проблемы со связью|проверьте настройки интернета|service_connect@x5",
    re.IGNORECASE,
)


async def visible_text(locator: Locator, limit: int = 500) -> str:
    try:
        if await locator.is_visible():
            return (await locator.inner_text(timeout=1200)).strip()[:limit]
    except Exception:
        pass
    return ""


async def inspect_controls(page: Page) -> dict[str, list[dict[str, str]]]:
    fields: list[dict[str, str]] = []
    for index, field in enumerate(await page.locator("input:visible, textarea:visible").all()):
        try:
            fields.append({
                "index": str(index),
                "tag": await field.evaluate("(el) => el.tagName.toLowerCase()"),
                "type": (await field.get_attribute("type") or ""),
                "placeholder": (await field.get_attribute("placeholder") or ""),
                "aria_label": (await field.get_attribute("aria-label") or ""),
                "name": (await field.get_attribute("name") or ""),
            })
        except Exception:
            continue

    buttons: list[dict[str, str]] = []
    for button in (await page.locator("button:visible, [role=button]:visible, a:visible").all())[:80]:
        try:
            text = (await button.inner_text(timeout=700)).strip()
            if text:
                buttons.append({
                    "tag": await button.evaluate("(el) => el.tagName.toLowerCase()"),
                    "text": text[:100],
                    "aria_label": (await button.get_attribute("aria-label") or "")[:100],
                })
        except Exception:
            continue
    return {"inputs": fields[:30], "buttons": buttons[:50]}


async def click_text_candidate(page: Page, labels: list[str]) -> str | None:
    for label in labels:
        candidates = page.get_by_text(label, exact=False)
        try:
            count = min(await candidates.count(), 8)
        except Exception:
            continue
        for index in range(count):
            candidate = candidates.nth(index)
            try:
                if not await candidate.is_visible():
                    continue
                await candidate.click(timeout=2500)
                await page.wait_for_timeout(900)
                return label
            except Exception:
                continue
    return None


async def select_delivery_address(page: Page, report: dict[str, Any]) -> bool:
    # First open the same address selector a normal visitor uses.
    clicked = await click_text_candidate(
        page,
        [
            "Доставка или самовывоз",
            "Введите адрес",
            "Выберите адрес",
            "Адрес доставки",
        ],
    )
    report["address_picker_trigger"] = clicked

    controls_before = await inspect_controls(page)
    report["controls_before_address_entry"] = controls_before

    fields = await page.locator("input:visible, textarea:visible").all()
    if not fields:
        # Some layouts open the address drawer through a generic delivery label.
        second_click = await click_text_candidate(page, ["Доставка"])
        report["secondary_picker_trigger"] = second_click
        fields = await page.locator("input:visible, textarea:visible").all()

    if not fields:
        report["address_result"] = "no_visible_address_input"
        return False

    chosen: Locator | None = None
    for field in fields:
        try:
            meta = " ".join(
                filter(None, [
                    await field.get_attribute("placeholder"),
                    await field.get_attribute("aria-label"),
                    await field.get_attribute("name"),
                ])
            ).casefold()
            if any(word in meta for word in ("адрес", "улиц", "дом", "город", "street", "address")):
                chosen = field
                break
        except Exception:
            continue

    # If the page provides only one visible field in the delivery drawer, use it.
    if chosen is None and len(fields) == 1:
        chosen = fields[0]

    if chosen is None:
        report["address_result"] = "address_input_not_identified"
        return False

    try:
        await chosen.fill(DELIVERY_ADDRESS, timeout=4000)
        await page.wait_for_timeout(1800)
    except Exception as exc:
        report["address_result"] = f"address_input_fill_failed:{type(exc).__name__}"
        return False

    # Capture only public, visible suggestion text; do not inspect storage or cookies.
    suggestion_texts: list[str] = []
    for selector in [
        "[role=option]:visible",
        "[role=listbox]:visible",
        "[class*=suggest]:visible",
        "[class*=Suggest]:visible",
        "[class*=autocomplete]:visible",
    ]:
        try:
            for item in await page.locator(selector).all()[:20]:
                text = await visible_text(item, 220)
                if text and text not in suggestion_texts:
                    suggestion_texts.append(text)
        except Exception:
            continue
    report["address_suggestions"] = suggestion_texts[:20]

    # Click only a visible suggestion that matches the requested street and house.
    selected_suggestion = False
    options = page.locator("[role=option]:visible, li:visible, [class*=suggest]:visible, [class*=Suggest]:visible")
    try:
        for option in await options.all()[:40]:
            text = await visible_text(option, 300)
            normalized = text.casefold().replace("ё", "е")
            if "строгин" in normalized and re.search(r"(^|\D)1($|\D)", normalized):
                await option.click(timeout=3000)
                selected_suggestion = True
                await page.wait_for_timeout(900)
                break
    except Exception:
        pass
    report["matching_suggestion_clicked"] = selected_suggestion

    if not selected_suggestion:
        # Do not silently accept the first or a geographically different suggestion.
        report["address_result"] = "no_exact_visible_address_suggestion"
        return False

    confirmed = await click_text_candidate(
        page,
        ["Подтвердить", "Сохранить адрес", "Выбрать адрес", "Продолжить"],
    )
    report["address_confirmation_control"] = confirmed
    await page.wait_for_timeout(2500)

    body = (await page.locator("body").inner_text(timeout=5000)).casefold().replace("ё", "е")
    address_visible = "строгин" in body and bool(re.search(r"(^|\D)1($|\D)", body))
    report["address_visible_after_selection"] = address_visible
    report["address_result"] = (
        "selected_visible" if address_visible else "selection_not_visibly_confirmed"
    )
    return address_visible


async def extract_visible_products(page: Page, max_products: int = 40) -> list[dict[str, Any]]:
    """Extract small, visible product-card text samples; never invent missing fields."""
    raw_cards = await page.evaluate(
        """() => {
          const selectors = [
            'article',
            '[data-testid*="product" i]',
            '[class*="ProductCard"]',
            '[class*="product-card"]',
            '[class*="productCard"]'
          ];
          const seen = new Set();
          const cards = [];
          for (const selector of selectors) {
            for (const el of document.querySelectorAll(selector)) {
              if (!el || !el.getClientRects().length) continue;
              const text = (el.innerText || '').replace(/\\s+/g, ' ').trim();
              if (text.length < 20 || text.length > 900 || !/₽/.test(text)) continue;
              const key = text.slice(0, 260);
              if (seen.has(key)) continue;
              seen.add(key);
              const link = el.querySelector('a[href]');
              const image = el.querySelector('img[alt]');
              cards.push({
                text: text.slice(0, 700),
                href: link ? link.href : null,
                image_alt: image ? image.alt : null
              });
            }
          }
          return cards.sort((a, b) => a.text.length - b.text.length).slice(0, 80);
        }"""
    )

    products: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for card in raw_cards:
        text = str(card.get("text") or "")
        price_matches = [m.group(1).replace("\u00a0", " ").strip() for m in PRICE_RE.finditer(text)]
        if not price_matches:
            continue
        name = text.split(" Цена ")[0].strip()[:180]
        key = f"{name.casefold()}|{price_matches[0]}"
        if key in seen_keys:
            continue
        seen_keys.add(key)
        products.append({
            "visible_text": text,
            "price_strings_rub": price_matches[:4],
            "product_name_candidate": name or None,
            "url": card.get("href"),
            "image_alt": card.get("image_alt"),
        })
        if len(products) >= max_products:
            break
    return products


async def run_probe(output_dir: Path, *, headed: bool = False) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {
        "source": "https://www.perekrestok.ru/",
        "address_requested": DELIVERY_ADDRESS,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "mode": "anonymous_visible_browser_headed" if headed else "anonymous_visible_browser_headless",
        "login_attempted": False,
        "captcha_bypass_attempted": False,
    }

    async with async_playwright() as playwright:
        browser: Browser = await playwright.chromium.launch(headless=not headed)
        context = await browser.new_context(
            locale="ru-RU",
            timezone_id="Europe/Moscow",
            viewport={"width": 1440, "height": 1100},
            color_scheme="light",
        )
        page = await context.new_page()
        page.set_default_timeout(6000)
        response = None
        try:
            response = await page.goto(
                START_URL, wait_until="domcontentloaded", timeout=60000
            )
            await page.wait_for_timeout(6000)
            report["http_status"] = response.status if response else None
            report["final_url"] = page.url
            report["page_title"] = await page.title()
            initial_text = (await page.locator("body").inner_text(timeout=8000))[:7000]
            report["initial_page_text"] = initial_text
            if BLOCK_RE.search(initial_text):
                report["status"] = "access_challenge_or_block_detected"
                report["details"] = "The site displayed an access challenge; the probe stopped without attempting to bypass it."
            elif response and response.status >= 400:
                report["status"] = "retailer_access_denied_403" if response.status == 403 else "http_error"
                report["details"] = "The retailer returned an HTTP error before the address selector could be used."
            else:
                report["controls_on_landing"] = await inspect_controls(page)
                selected = await select_delivery_address(page, report)
                report["final_url_after_address"] = page.url
                report["controls_after_address"] = await inspect_controls(page)
                final_text = (await page.locator("body").inner_text(timeout=8000))[:9000]
                report["page_text_after_address"] = final_text

                if selected:
                    products = await extract_visible_products(page)
                    report["products_found_in_visible_dom"] = len(products)
                    report["products_sample"] = products
                    report["status"] = "address_selected_products_visible" if products else "address_selected_no_product_cards_found"
                else:
                    report["products_found_in_visible_dom"] = 0
                    report["products_sample"] = []
                    report["status"] = report.get("address_result", "address_not_selected")
        except PlaywrightTimeoutError as exc:
            report["status"] = report.get("status", "page_timeout")
            report["error"] = f"Playwright timeout: {str(exc)[:300]}"
        except Exception as exc:
            report["status"] = "probe_error"
            report["error"] = f"{type(exc).__name__}: {str(exc)[:400]}"
        finally:
            try:
                await page.screenshot(path=str(output_dir / "perekrestok-page.png"), full_page=True)
            except Exception:
                pass
            report["finished_at"] = datetime.now(timezone.utc).isoformat()
            await context.close()
            await browser.close()

    (output_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Probe Perekrestok public delivery catalog")
    parser.add_argument("--output-dir", default="probe-artifacts")
    parser.add_argument("--headed", action="store_true", help="Show the browser window on a local desktop")
    args = parser.parse_args()
    asyncio.run(run_probe(Path(args.output_dir), headed=args.headed))


if __name__ == "__main__":
    main()
