"""Дымовой тест на отдельном стенде с исходными данными. python -m pip install playwright"""

import os
from playwright.sync_api import sync_playwright

base = os.getenv("TEST_URL", "http://127.0.0.1:8000")


def browser_run(engine):
    exe = (
        os.getenv("CHROME_PATH")
        if engine.name == "chromium"
        else engine.executable_path
    )
    browser = engine.launch(executable_path=exe)
    print(engine.name, browser.version, flush=True)
    page = browser.new_page(viewport={"width": 360, "height": 800})
    page.set_default_timeout(7000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def validate():
        page.evaluate("document.fonts.ready")
        assert page.evaluate(
            "document.documentElement.scrollWidth <= innerWidth"
        ), page.url
        assert not errors, errors

    page.goto(base)
    validate()
    page.locator(".font").click()
    validate()
    page.locator(".font").click()
    page.locator("[name=day]").select_option("2")
    page.locator("[name=cost]").select_option("free")
    page.locator("[name=q]").fill("ходьба")
    page.locator("[name=q]").press("Enter")
    page.wait_for_selector(".card")
    assert page.locator(".card").count() == 1
    page.locator(".demo").click()
    validate()
    page.get_by_text("Подтвердить запись").click()
    page.wait_for_selector("#item-poles")
    assert "3 600" in page.locator(".sum").inner_text().replace("\xa0", " ")
    validate()
    page.get_by_text("Добавить в корзину").click()
    assert "4 200" in page.locator(".sum").inner_text().replace("\xa0", " ")
    page.locator("#item-flask button[value=own]").click()
    page.wait_for_selector("#item-flask button[value=need]")
    page.get_by_text("Открыть корзину").click()
    validate()
    page.get_by_text("Поделиться корзиной").click()
    url = page.locator("input[readonly]").input_value()
    validate()
    guest = browser.new_page()
    guest.set_default_timeout(7000)
    assert guest.goto(url).status == 200
    assert "Север П2" in guest.inner_text("body")
    guest.get_by_text("Купить через СБП").click()
    checkout = guest.url
    guest.get_by_text("Отменить оплату").click()
    guest.get_by_text("Оплата отменена.", exact=False).wait_for()
    page.get_by_text("Отозвать").click()
    assert guest.goto(url).status == 410 and guest.goto(checkout).status == 410
    page.get_by_text("Мои записи").click()
    validate()
    page.get_by_text("Отменить запись").click()
    page.get_by_role("button", name="Отменить запись").click()
    page.get_by_text("У вас пока нет записей").wait_for()
    page.get_by_text("Выйти", exact=True).click()
    browser.close()
    print("OK", flush=True)


with sync_playwright() as pw:
    for engine in (pw.chromium, pw.firefox, pw.webkit):
        browser_run(engine)
