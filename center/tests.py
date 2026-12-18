import os
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from threading import Barrier
from time import perf_counter
from unittest.mock import patch
from urllib.request import build_opener, ProxyHandler, Request
from urllib.parse import urlencode

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connections
from django.test import (
    TestCase,
    TransactionTestCase,
    Client,
    LiveServerTestCase,
    override_settings,
)
from django.utils import timezone
from django.contrib.auth.models import User

from .models import Activity, Profile, Booking, Product, Kind, Share
from .services import enroll, cancel, plan, choose, rules_for
from .importer import load_catalog


def participant(name):
    u = User.objects.create_user(name)
    return Profile.objects.create(
        user=u, age=68, height=170, size=41, budget=4000, shock=True
    )


def seed():
    call_command("seed", verbosity=0)
    return Activity.objects.get(picture="walk")


class Cases(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.group = seed()
        cls.p = participant("visitor")

    def setUp(self):
        self.client.force_login(self.p.user)
        self.url = f"/activities/{self.group.pk}/"

    def book(self):
        self.client.post(self.url)
        return Booking.objects.get(user=self.p.user)

    def test_01_find_once(self):
        response = self.client.get(
            "/api/activities/",
            {"day": 2, "cost": "free", "q": "СКАНДИНАВСКАЯ", "district": "Сокольники"},
        )
        self.assertEqual([x["id"] for x in response.json()["results"]], [self.group.pk])
        first = self.book()
        self.assertEqual(first, self.book())
        self.group.refresh_from_db()
        self.assertEqual(self.group.free, 7)

    def test_03_example(self):
        b = self.book()
        b.owned = ["gloves"]
        b.save()
        with patch(
            "socket.create_connection", side_effect=AssertionError("Внешнее соединение")
        ):
            r = plan(b, self.p)
            self.assertEqual([x["code"] for x in r["items"]], ["П2", "О41"])
            self.assertEqual((r["total"], r["rest"]), (3600, 400))
            self.assertEqual(
                (r["rows"][-1]["with_extra"], r["rows"][-1]["excess"]), (4200, 200)
            )
            self.assertEqual(plan(b, self.p)["items"], r["items"])

    def test_04_height(self):
        b = self.book()
        self.client.post("/profile/", {"age": 68, "height": "", "size": 41})
        self.p.refresh_from_db()
        self.assertIsNone(self.p.height)
        self.assertIn("Укажите рост", plan(b, self.p)["rows"][0]["reason"])
        result = self.client.post("/profile/", {"age": 68, "height": -10})
        self.assertTrue(result.context["form"].has_error("height"))
        self.p.refresh_from_db()
        self.assertIsNone(self.p.height)

    def test_05_budget(self):
        b = self.book()
        b.owned = ["gloves"]
        b.save()
        url = f"/bookings/{b.pk}/"
        self.client.post(url, {"kind": "flask", "action": "add"})
        b.refresh_from_db()
        self.assertEqual(plan(b, self.p)["total"], 4200)
        self.client.post(url, {"kind": "flask", "action": "own"})
        self.client.post(
            "/profile/",
            {"age": 68, "height": 170, "size": 41, "budget": 2000, "shock": "on"},
        )
        b.refresh_from_db()
        self.p.refresh_from_db()
        r = plan(b, self.p)
        self.assertEqual((r["total"], r["required_excess"]), (3600, 1600))
        self.assertIn("flask", b.owned)
        self.assertNotIn("flask", b.extras)

    def test_06_shared_link(self):
        b = self.book()
        other = Client()
        for revoke in (True, False):
            start = timezone.now()
            self.client.post(f"/cart/{b.pk}/share/")
            link = Share.objects.latest("id")
            self.assertLess(abs((link.expires - start).total_seconds() - 86400), 5)
            path = f"/s/{link.token}/"
            response = other.get(path)
            self.assertContains(response, "Север П2")
            self.assertNotContains(response, "visitor")
            self.assertNotContains(response, "Скандинавская ходьба")
            self.assertEqual(
                set(link.items[0]),
                {"seller", "seller_id", "product_id", "title", "price", "code"},
            )
            if revoke:
                self.client.post(f"/cart/{link.token}/revoke/")
            else:
                link.expires = timezone.now() - timedelta(seconds=1)
                link.save()
            self.assertEqual(other.get(path).status_code, 410)
            self.assertEqual(
                other.get(path + f"pay/{link.items[0]['seller_id']}/").status_code, 410
            )

    def test_07_sbp(self):
        b = self.book()
        b.owned = ["gloves"]
        b.save()
        result = plan(b, self.p)
        url = f"/cart/{b.pk}/pay/{result['items'][0]['seller_id']}/"
        order = self.client.get(url).context["order"]
        self.assertEqual([x["item"] for x in order["lines"]], result["items"])
        self.assertEqual(order["total"], 3600)
        self.client.post(url, {"action": "cancel"})
        self.assertTrue(Booking.objects.filter(pk=b.pk).exists())
        stamp = self.client.get(url).context["stamp"]
        self.assertContains(
            self.client.post(url, {"action": "confirm", "stamp": stamp}, follow=True),
            "Учебный заказ подтверждён",
        )
        Product.objects.filter(code="П2").update(price=1234)
        self.assertContains(
            self.client.post(url, {"action": "confirm", "stamp": stamp}, follow=True),
            "Состав заказа изменился",
        )

    def test_independent_profile(self):
        b = self.book()
        p2 = participant("second")
        self.client.force_login(p2.user)
        self.client.post(
            "/profile/", {"user": self.p.user_id, "age": 70, "height": 189}
        )
        self.p.refresh_from_db()
        self.assertEqual(self.p.height, 170)
        for url in (
            f"/bookings/{b.pk}/",
            f"/api/kit/{b.pk}/",
            f"/bookings/{b.pk}/cancel/",
        ):
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(f"/cart/{b.pk}/share/").status_code, 404)

    def test_stock_tie_discount(self):
        rule = self.group.rules.get(kind="poles")
        for height, code in [(165, "П1"), (180, "П2"), (170, "П2")]:
            self.p.height = height
            self.assertEqual(choose(self.p, rule)[0].code, code)
        Product.objects.filter(code="П2").update(stock=False)
        self.assertIsNone(choose(self.p, rule)[0])
        x = Product.objects.get(code="П2")
        for code in ("Z02", "Z01"):
            x.pk = None
            x.stock = True
            x.code = code
            x.price = 1300
            x.discount = 150
            x.terms = "Льгота"
            x.confirmed = True
            x.save()
        self.assertEqual(choose(self.p, rule)[0].code, "Z01")
        Product.objects.filter(code="Z01").update(confirmed=False)
        self.assertEqual(choose(self.p, rule)[0].code, "Z02")

    def test_season_age_and_shoes(self):
        self.p.age = 35
        self.assertIsNone(enroll(self.p, self.group.pk)[0])
        self.assertNotIn(
            "gloves", [r.kind for r in rules_for(Activity.objects.get(picture="water"))]
        )
        for month in range(1, 13):
            self.group.date = date(2026, month, 1)
            self.assertEqual(
                "gloves" in [x.kind for x in rules_for(self.group)], month in (12, 1, 2)
            )
        Product.objects.filter(code="О41").update(grip=False)
        self.assertIsNone(choose(self.p, self.group.rules.get(kind="shoes"))[0])

    def test_csv_atomic(self):
        raw = (settings.BASE_DIR / "data" / "catalog.csv").read_bytes()
        self.assertEqual(load_catalog(raw), 47)
        bad = raw.replace(b",900,", b",912,", 1).replace(b",1200,", b",-100,", 1)
        with self.assertRaises(ValueError):
            load_catalog(bad)
        self.assertEqual(Product.objects.get(code="П1").price, 900)
        self.assertEqual(Product.objects.count(), 47)

    def test_rollback(self):
        with patch.object(Activity, "save", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                enroll(self.p, self.group.pk)
        self.assertFalse(Booking.objects.exists())
        self.group.refresh_from_db()
        self.assertEqual(self.group.free, 8)

    def test_stale_and_fallback(self):
        b = self.book()
        p = Product.objects.get(code="П2")
        p.seller.available = False
        p.seller.save()
        self.assertContains(
            self.client.get(f"/bookings/{b.pk}/"), "Цена могла устареть"
        )
        self.assertContains(self.client.get("/cart/"), "временно недоступен")
        group = Activity.objects.get(picture="book")
        book, _ = enroll(self.p, group.pk)
        self.client.post(f"/bookings/{book.pk}/", {"kind": "pad", "action": "add"})
        self.assertContains(self.client.get("/cart/"), "Карточка товара у продавца")

    def test_validation(self):
        for name, val in [("date", "2026-02-31"), ("capacity", 0), ("min_age", 110)]:
            obj = Activity.objects.get(pk=self.group.pk)
            setattr(obj, name, val)
            with self.assertRaises(ValidationError):
                obj.full_clean()
        self.p.size = 60
        with self.assertRaises(ValidationError):
            self.p.full_clean()

    def test_demo(self):
        self.client.logout()
        result = self.client.post("/demo/", follow=True)
        self.assertContains(result, "Подтвердить запись")
        self.client.post(self.url)
        self.assertContains(self.client.get("/cart/"), "3\u00a0600")

    def test_staff_import_and_multiple_sellers(self):
        self.p.user.is_staff = True
        self.p.user.is_superuser = True
        self.p.user.save()
        self.assertContains(self.client.get("/admin/"), "Импорт каталога CSV")
        with (settings.BASE_DIR / "data" / "catalog.csv").open("rb") as f:
            self.assertContains(
                self.client.post("/staff/import/", {"catalog": f}, follow=True),
                "Загружено товаров: 47",
            )
        self.book()
        self.assertEqual(
            len(self.client.get("/cart/").context["sections"][0]["orders"]), 2
        )

    def test_registration(self):
        self.client.logout()
        password = __import__("secrets").token_urlsafe(24)
        response = self.client.post(
            "/register/?next=" + self.url,
            dict(username="student", age=62, password1=password, password2=password),
        )
        self.assertRedirects(response, self.url)
        self.assertEqual(Profile.objects.get(user__username="student").age, 62)


class Concurrent(TransactionTestCase):
    def test_02_last_place(self):
        group = seed()
        group.capacity = 1
        group.save()
        users = [participant("a"), participant("b")]
        start = Barrier(2)

        def run(p):
            try:
                start.wait(timeout=10)
                return enroll(p, group.pk)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(run, users))
        self.assertEqual(sum(bool(b) for b, _ in result), 1)
        self.assertEqual(sum("Свободных мест больше нет" in m for b, m in result), 1)
        group.refresh_from_db()
        self.assertEqual(group.free, 0)
        b = Booking.objects.get()
        cancel(b.user, b.pk)
        group.refresh_from_db()
        self.assertEqual(group.free, 1)


@override_settings(SECURE_SSL_REDIRECT=False, SESSION_COOKIE_SECURE=False)
class Load(LiveServerTestCase):
    """Десять независимых HTTP-клиентов. Тестовая БД удаляется Django."""

    def test_08_load(self):
        group = seed()
        group.capacity = 12
        group.save()
        seller = Product.objects.get(code="П2").seller
        Product.objects.bulk_create(
            [
                Product(
                    code=f"X{i:05}",
                    title="Палки",
                    details="С амортизацией",
                    kind="poles",
                    price=5000 + i,
                    seller=seller,
                    shock=True,
                    low=150,
                    high=200,
                )
                for i in range(5000 - Product.objects.count())
            ]
        )
        self.assertEqual(Product.objects.count(), 5000)
        users = []
        for i in range(10):
            p = participant("load" + str(i))
            b, _ = enroll(p, group.pk)
            b.owned = ["gloves"]
            b.save()
            c = Client()
            c.force_login(p.user)
            users.append((b.pk, c.cookies["sessionid"].value))
        gate = Barrier(10)

        def session(pair):
            pk, cookie = pair
            opener = build_opener(ProxyHandler({}))
            out = []
            for _ in range(10):
                times = []
                for path in (
                    "/api/activities/?"
                    + urlencode({"q": "ходьба", "day": 2, "cost": "free"}),
                    f"/api/kit/{pk}/",
                ):
                    req = Request(
                        self.live_server_url + path,
                        headers={"Cookie": "sessionid=" + cookie},
                    )
                    gate.wait(timeout=20)
                    t = perf_counter()
                    with opener.open(req, timeout=10) as f:
                        response = json.load(f)
                    times.append(round(1000 * (perf_counter() - t), 2))
                    if "results" in response:
                        self.assertEqual(len(response["results"]), 1)
                    else:
                        self.assertEqual(response["total"], 3600)
                out.append(times)
            return out

        with ThreadPoolExecutor(max_workers=10) as pool:
            runs = list(pool.map(session, users))
        if os.getenv("RESULT_PATH"):
            Path(os.environ["RESULT_PATH"]).write_text(json.dumps(runs))
        for i in range(10):
            ms = [max(u[i][j] for u in runs) for j in (0, 1)]
            print(f"Повтор {i+1:2d} · поиск {ms[0]:.2f} мс · список {ms[1]:.2f} мс")
            self.assertLessEqual(ms[0], 2000)
            self.assertLessEqual(ms[1], 3000)
