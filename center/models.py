import uuid
from datetime import timedelta
from django.db import models
from django.db.models import Q, F
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator as Min, MaxValueValidator as Max
from django.utils import timezone


class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    age = models.PositiveSmallIntegerField(
        "Возраст, лет", validators=[Min(1), Max(120)]
    )
    height = models.PositiveSmallIntegerField(
        "Рост, см", blank=True, null=True, validators=[Min(1), Max(260)]
    )
    size = models.PositiveSmallIntegerField(
        "Размер обуви", blank=True, null=True, validators=[Min(16), Max(55)]
    )
    budget = models.PositiveIntegerField(
        "Бюджет, ₽", blank=True, null=True, validators=[Max(10000000)]
    )
    shock = models.BooleanField("Только палки с амортизацией", default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(age__range=(1, 120)), name="profile_age"
            ),
            models.CheckConstraint(
                condition=Q(height__range=(1, 260)), name="profile_height"
            ),
            models.CheckConstraint(
                condition=Q(size__range=(16, 55)), name="profile_size"
            ),
        ]


class Activity(models.Model):
    PICTURES = [
        ("walk", "Ходьба"),
        ("water", "Бассейн"),
        ("art", "Живопись"),
        ("book", "Книги"),
        ("dance", "Танцы"),
        ("tour", "Экскурсия"),
    ]
    title = models.CharField("Название", max_length=100)
    picture = models.CharField("Иллюстрация", choices=PICTURES, max_length=10)
    district = models.CharField("Район", max_length=80)
    address = models.CharField("Адрес и место встречи", max_length=180)
    date = models.DateField("Дата")
    time = models.TimeField("Начало")
    minutes = models.PositiveSmallIntegerField(
        "Длительность, мин", default=60, validators=[Min(1)]
    )
    outdoors = models.BooleanField("На улице", default=False)
    min_age = models.PositiveSmallIntegerField(
        "Возраст от", default=55, validators=[Min(1), Max(120)]
    )
    max_age = models.PositiveSmallIntegerField(
        "Возраст до", default=100, validators=[Min(1), Max(120)]
    )
    benefit = models.CharField("Льготы", max_length=180)
    cost = models.PositiveIntegerField("Стоимость, ₽", default=0)
    capacity = models.PositiveSmallIntegerField("Всего мест", validators=[Min(1)])
    booked = models.PositiveSmallIntegerField("Занято", default=0, editable=False)
    description = models.TextField("Описание")

    def __str__(self):
        return f"{self.title} · {self.date:%d.%m.%Y}"

    @property
    def free(self):
        return self.capacity - self.booked

    def clean(self):
        if self.min_age and self.max_age and self.min_age > self.max_age:
            raise ValidationError("Проверьте границы возраста.")
        if self.capacity is not None and self.capacity < self.booked:
            raise ValidationError("Мест меньше, чем действующих записей.")

    class Meta:
        verbose_name = "занятие"
        verbose_name_plural = "Занятия"
        ordering = ["date", "time", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(capacity__gte=1, booked__lte=F("capacity")),
                name="valid_seats",
            ),
            models.CheckConstraint(
                condition=Q(min_age__lte=F("max_age")), name="age_bounds"
            ),
        ]


class Booking(models.Model):
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    activity = models.ForeignKey(Activity, on_delete=models.PROTECT)
    created = models.DateTimeField(auto_now_add=True)
    owned = models.JSONField(default=list, blank=True)
    extras = models.JSONField(default=list, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "activity"], name="one_place")
        ]


class Kind(models.TextChoices):
    POLES = "poles", "Палки для ходьбы"
    SHOES = "shoes", "Обувь для ходьбы"
    GLOVES = "gloves", "Перчатки"
    FLASK = "flask", "Лёгкий термос с кнопкой"
    CAP = "cap", "Шапочка для плавания"
    TOWEL = "towel", "Полотенце"
    SUIT = "suit", "Купальный костюм"
    SLIPPERS = "slippers", "Сменная обувь"
    BRUSH = "brush", "Кисти"
    ALBUM = "album", "Альбом для акварели"
    PAINT = "paint", "Акварельные краски"
    PAD = "pad", "Блокнот"
    WATER = "water", "Бутылка для воды"
    DANCE = "dance", "Танцевальная обувь"


class Rule(models.Model):
    activity = models.ForeignKey(
        Activity,
        on_delete=models.CASCADE,
        related_name="rules",
        verbose_name="Занятие",
        blank=True,
        null=True,
        help_text="Пусто — для всех занятий.",
    )
    when = models.CharField(
        "Условие",
        max_length=12,
        choices=[
            ("always", "Всегда"),
            ("winter", "Зимой на улице"),
            ("outside", "На улице"),
            ("inside", "В помещении"),
        ],
        default="always",
    )
    kind = models.CharField("Добавить вещь", max_length=16, choices=Kind.choices)
    required = models.BooleanField("Обязательно", default=True)
    insole = models.CharField("Стелька для обуви", max_length=60, blank=True)
    reason = models.CharField("Пояснение", max_length=220)

    def __str__(self):
        return self.get_kind_display()

    class Meta:
        verbose_name = "правило"
        verbose_name_plural = "Правила подбора"


class Seller(models.Model):
    name = models.CharField("Продавец", max_length=90, unique=True)
    sbp = models.BooleanField("Тестовая страница СБП", default=True)
    available = models.BooleanField("Доступен", default=True)

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = "продавец"
        verbose_name_plural = "Продавцы"


class Product(models.Model):
    code = models.CharField("Код", max_length=32, unique=True)
    kind = models.CharField(
        "Категория", max_length=16, choices=Kind.choices, db_index=True
    )
    title = models.CharField("Название", max_length=140)
    details = models.CharField("Характеристики", max_length=250)
    seller = models.ForeignKey(
        Seller, on_delete=models.PROTECT, verbose_name="Продавец"
    )
    price = models.PositiveIntegerField("Цена, ₽", validators=[Min(1), Max(10000000)])
    discount = models.PositiveIntegerField("Скидка, ₽", default=0)
    confirmed = models.BooleanField("Скидка подтверждена", default=False)
    terms = models.CharField("Условия скидки", blank=True, max_length=200)
    stock = models.BooleanField("В наличии", default=True)
    updated = models.DateTimeField("Обновлено", default=timezone.now)
    low = models.PositiveSmallIntegerField(
        "Рост от", null=True, blank=True, validators=[Min(1), Max(260)]
    )
    high = models.PositiveSmallIntegerField(
        "Рост до", null=True, blank=True, validators=[Min(1), Max(260)]
    )
    shock = models.BooleanField("Амортизация", null=True, blank=True)
    size = models.PositiveSmallIntegerField(
        "Размер", null=True, blank=True, validators=[Min(16), Max(55)]
    )
    grip = models.BooleanField("Нескользящая подошва", default=False)
    insole = models.CharField("Стелька", blank=True, max_length=60)
    url = models.URLField("Карточка у продавца (HTTPS)", blank=True)

    @property
    def actual(self):
        return self.price - (self.discount if self.confirmed else 0)

    @property
    def stale(self):
        return not self.seller.available or self.updated < timezone.now() - timedelta(
            days=1
        )

    def clean(self):
        if self.discount and (
            not self.terms or self.price is None or self.discount >= self.price
        ):
            raise ValidationError(
                "Укажите условия скидки. Скидка должна быть меньше цены."
            )
        if self.url and not self.url.startswith("https://"):
            raise ValidationError("Допустима только ссылка HTTPS.")
        if self.kind == Kind.POLES and (
            not self.low or not self.high or self.low > self.high
        ):
            raise ValidationError("Укажите корректный диапазон роста для палок.")

    def __str__(self):
        return self.code + " · " + self.title

    class Meta:
        verbose_name = "товар"
        verbose_name_plural = "Товары"
        constraints = [
            models.CheckConstraint(
                condition=Q(price__gt=F("discount")), name="positive_cost"
            )
        ]


class Share(models.Model):
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="links")
    items = models.JSONField()
    expires = models.DateTimeField()
    revoked = models.BooleanField(default=False)
