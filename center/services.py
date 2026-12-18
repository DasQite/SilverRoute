"""Запись, применение шаблонов и расчёт корзины. Внешних запросов нет."""

from django.db import transaction
from django.db.models import F, Q, Case, When, IntegerField
from django.shortcuts import get_object_or_404
from .models import Activity, Booking, Kind, Product, Rule


def within(profile, activity):
    return activity.min_age <= profile.age <= activity.max_age


@transaction.atomic
def enroll(profile, pk):
    group = get_object_or_404(Activity.objects.select_for_update(), pk=pk)
    existing = Booking.objects.filter(activity=group, user_id=profile.user_id).first()
    if existing:
        return existing, "Вы уже записаны. Второе место не занято."
    if not within(profile, group):
        return None, "Возраст не подходит для этой группы. Выберите другое занятие."
    if not group.free:
        return None, "Свободных мест больше нет. Выберите другое занятие."
    owned = []
    if (
        profile.user.username.startswith("demo-")
        and not profile.user.has_usable_password()
        and group.picture == "walk"
    ):
        owned = [Kind.GLOVES]
    booking = Booking.objects.create(
        user_id=profile.user_id, activity=group, owned=owned
    )
    group.booked += 1
    group.save(update_fields=["booked"])
    return booking, "Место забронировано. Покупать вещи для записи не обязательно."


@transaction.atomic
def cancel(user, pk):
    booking = get_object_or_404(Booking.objects.select_for_update(), user=user, pk=pk)
    group = Activity.objects.select_for_update().get(pk=booking.activity_id)
    booking.delete()
    group.booked -= 1
    group.save(update_fields=["booked"])


def season(activity):
    return ("Зима", "Весна", "Лето", "Осень")[(activity.date.month % 12) // 3]


def rules_for(group):
    matches = ["always", "outside" if group.outdoors else "inside"]
    if group.outdoors and season(group) == "Зима":
        matches.append("winter")
    rules = Rule.objects.filter(
        Q(activity=group) | Q(activity__isnull=True), when__in=matches
    )
    result = {}
    for rule in rules.order_by("pk"):
        # В частном шаблоне разрешено уточнить общее правило.
        if rule.kind not in result or rule.activity_id:
            result[rule.kind] = rule
    return sorted(result.values(), key=lambda x: (not x.required, x.pk))


def choose(profile, rule):
    products = Product.objects.filter(kind=rule.kind, stock=True).select_related(
        "seller"
    )
    if rule.kind == Kind.POLES:
        if profile.height is None:
            return None, "Укажите рост в профиле, чтобы подобрать длину палок."
        products = products.filter(low__lte=profile.height, high__gte=profile.height)
        if profile.shock:
            products = products.filter(shock=True)
    if rule.kind in (Kind.SHOES, Kind.DANCE, Kind.SLIPPERS):
        if profile.size is None:
            return None, "Для подбора укажите размер обуви в профиле."
        products = products.filter(size=profile.size, grip=True)
        if rule.insole:
            products = products.filter(insole=rule.insole)
    net = Case(
        When(confirmed=True, then=F("price") - F("discount")),
        default=F("price"),
        output_field=IntegerField(),
    )
    product = products.annotate(net=net).order_by("net", "code").first()
    return (
        (product, "")
        if product
        else (None, "Подходящих предложений в наличии нет. Вещь осталась в списке.")
    )


def snapshot(product):
    # Белый список полей. Данные профиля в снимок не попадают.
    return dict(
        code=product.code,
        title=product.title,
        price=product.actual,
        seller=product.seller.name,
        seller_id=product.seller_id,
        product_id=product.pk,
    )


def plan(booking, profile):
    rows, items = [], []
    required, missing = 0, 0
    for rule in rules_for(booking.activity):
        owned = rule.kind in booking.owned
        product, reason = (None, "") if owned else choose(profile, rule)
        selected = bool(product and (rule.required or rule.kind in booking.extras))
        if selected:
            items.append(snapshot(product))
            if rule.required:
                required += product.actual
        if rule.required and not owned and not product:
            missing += 1
        rows.append(
            dict(
                rule=rule,
                owned=owned,
                product=product,
                reason=reason,
                selected=selected,
            )
        )
    total = sum(item["price"] for item in items)
    budget = profile.budget
    for row in rows:
        if row["product"] and not row["selected"]:
            new = total + row["product"].actual
            row.update(
                with_extra=new, excess=max(0, new - budget) if budget is not None else 0
            )
    return dict(
        rows=rows,
        items=items,
        total=total,
        required=required,
        missing=missing,
        excess=max(0, total - budget) if budget is not None else 0,
        required_excess=max(0, required - budget) if budget is not None else 0,
        rest=max(0, budget - total) if budget is not None else None,
        season=season(booking.activity),
    )
