from datetime import date, time
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from center.models import Activity, Rule, Kind, Product
from center.importer import load_catalog


class Command(BaseCommand):
    help = "Заполнить пустой стенд учебными данными."

    @transaction.atomic
    def handle(self, **kwargs):
        if Activity.objects.exists():
            return
        if not Product.objects.exists():
            load_catalog((settings.BASE_DIR / "data" / "catalog.csv").read_bytes())
        groups = [
            (
                "Скандинавская ходьба",
                "walk",
                "Сокольники",
                "Парк «Сокольники», главный вход",
                15,
                "10:00",
                60,
                True,
                55,
                90,
                0,
                8,
                "Бесплатно для всей группы",
                "Встречаемся у главного входа. Инструктор покажет, как держать палки. Затем пройдём два километра по дорожкам парка в спокойном темпе.",
            ),
            (
                "Аквааэробика",
                "water",
                "Хамовники",
                "Бассейн «Волна», ул. Усачёва, 12",
                16,
                "11:30",
                45,
                False,
                60,
                85,
                300,
                5,
                "Для пенсионеров скидка 50% уже учтена",
                "Занятие в мелкой части бассейна. Начнём с разминки у бортика, затем выполним упражнения под музыку. Плавательный инвентарь выдаёт тренер.",
            ),
            (
                "Рисование акварелью",
                "art",
                "Арбат",
                "Студия «Палитра», ул. Арбат, 20",
                17,
                "14:00",
                90,
                False,
                55,
                100,
                0,
                12,
                "Материалы можно взять в студии",
                "Попробуем смешивать цвета и нарисуем зимний пейзаж. Преподаватель поможет с первым эскизом. Опыт не требуется.",
            ),
            (
                "Книжный клуб",
                "book",
                "Арбат",
                "Читальный зал, ул. Арбат, 10",
                18,
                "16:00",
                60,
                False,
                55,
                100,
                0,
                1,
                "Бесплатно для всей группы",
                "Читаем короткие рассказы Чехова и обсуждаем героев. Книги есть в зале. При желании можно просто послушать.",
            ),
            (
                "Бальные танцы",
                "dance",
                "Хамовники",
                "ДК «Ритм», ул. Плющиха, 14",
                19,
                "12:00",
                60,
                False,
                55,
                85,
                200,
                6,
                "Льготная цена по пенсионному удостоверению",
                "Разучим основные шаги медленного вальса, соединим их в короткую связку и станцуем под музыку. Можно прийти без пары.",
            ),
            (
                "Прогулка по Москве",
                "tour",
                "Тверской",
                "Манежная площадь, у фонтана",
                22,
                "13:00",
                80,
                True,
                55,
                95,
                0,
                10,
                "Экскурсия по городской программе",
                "Гид покажет старые здания в центре Москвы и расскажет, как менялась площадь. По пути сделаем две остановки для отдыха.",
            ),
        ]
        for (
            title,
            picture,
            district,
            address,
            day,
            start,
            minutes,
            outside,
            minimum,
            maximum,
            cost,
            places,
            benefit,
            description,
        ) in groups:
            Activity.objects.create(
                title=title,
                picture=picture,
                district=district,
                address=address,
                date=date(2026, 12, day),
                time=time.fromisoformat(start),
                minutes=minutes,
                outdoors=outside,
                min_age=minimum,
                max_age=maximum,
                cost=cost,
                capacity=places,
                benefit=benefit,
                description=description,
            )

        def add(group, kind, reason, required=True, insole=""):
            Rule.objects.create(
                activity=Activity.objects.get(picture=group),
                kind=kind,
                reason=reason,
                required=required,
                insole=insole,
            )

        add("walk", Kind.POLES, "Длину подбираем по таблице роста производителя.")
        add(
            "walk",
            Kind.SHOES,
            "Для дорожек парка нужна нескользящая подошва и съёмная стелька.",
            True,
            "съёмная",
        )
        add("walk", Kind.FLASK, "Тёплый напиток пригодится на остановке.", False)
        add("water", Kind.CAP, "Шапочку требует администрация бассейна.")
        add("water", Kind.TOWEL, "После занятия можно принять душ.")
        add("water", Kind.SUIT, "Для занятия в воде. Можно взять свой.")
        add("water", Kind.SLIPPERS, "В раздевалке нужен рельефный протектор.")
        add("art", Kind.ALBUM, "Плотная бумага подходит для работы с водой.", False)
        add("art", Kind.BRUSH, "В студии есть общий набор кистей.", False)
        add("art", Kind.PAINT, "Можно принести любимые краски.", False)
        add("book", Kind.PAD, "Чтобы записать названия книг.", False)
        add(
            "dance",
            Kind.DANCE,
            "Сменная пара с мягкой стелькой для паркета.",
            True,
            "мягкая",
        )
        add("dance", Kind.WATER, "В зале есть кулер.", False)
        add(
            "tour",
            Kind.SHOES,
            "Для прогулки по брусчатке нужна устойчивая подошва.",
            True,
            "съёмная",
        )
        add("tour", Kind.FLASK, "Для перерыва на чай.", False)
        Rule.objects.create(
            when="winter",
            kind=Kind.GLOVES,
            reason="Зимой на улице руки быстро мёрзнут.",
        )
        self.stdout.write("Создано шесть учебных групп.")
