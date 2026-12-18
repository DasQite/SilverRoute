import csv, uuid, re
from datetime import timedelta
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied
from django.core import signing
from django.db import transaction
from django.db.models import Func, F, Value
from django.http import Http404, JsonResponse, HttpResponseBadRequest
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from .models import Activity, Profile, Booking, Product, Seller, Share
from .forms import Registration, ProfileForm
from .services import enroll, cancel, plan, rules_for, within
from .importer import load_catalog

DAYS = [
    "Понедельник",
    "Вторник",
    "Среда",
    "Четверг",
    "Пятница",
    "Суббота",
    "Воскресенье",
]


def search(params):
    groups = Activity.objects.all()
    term = params.get("q", "").strip()[:100]
    if term:
        # В локальной БД с локалью C регистр русских букв преобразуем явно.
        upper = "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯABCDEFGHIJKLMNOPQRSTUVWXYZ"
        normalized = Func(
            F("title"), Value(upper), Value(upper.lower()), function="TRANSLATE"
        )
        groups = groups.annotate(normalized=normalized).filter(
            normalized__contains=term.lower()
        )
    if params.get("district"):
        groups = groups.filter(district=params["district"])
    if params.get("day") in list("1234567"):
        groups = groups.filter(date__iso_week_day=int(params["day"]))
    if params.get("cost") == "free":
        groups = groups.filter(cost=0)
    if params.get("cost") == "paid":
        groups = groups.filter(cost__gt=0)
    return groups


def home(request):
    groups = list(search(request.GET))
    bookings = {}
    if request.user.is_authenticated:
        bookings = dict(
            Booking.objects.filter(user=request.user).values_list("activity_id", "pk")
        )
    for g in groups:
        g.current = bookings.get(g.pk)
    return render(
        request,
        "home.html",
        dict(
            groups=groups,
            days=DAYS,
            filters=request.GET,
            districts=Activity.objects.order_by("district")
            .values_list("district", flat=True)
            .distinct(),
            tab="home",
        ),
    )


def api_search(request):
    return JsonResponse(
        {
            "results": [
                dict(
                    id=g.pk,
                    title=g.title,
                    day=g.date,
                    time=g.time,
                    district=g.district,
                    address=g.address,
                    cost=g.cost,
                    free=g.free,
                    min_age=g.min_age,
                    max_age=g.max_age,
                    benefit=g.benefit,
                )
                for g in search(request.GET)
            ]
        }
    )


@transaction.atomic
def register(request):
    if request.user.is_authenticated:
        return redirect("home")
    form = Registration(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        Profile.objects.create(user=user, age=form.cleaned_data["age"])
        login(request, user)
        dest = request.GET.get("next", "")
        match = re.fullmatch(r"/activities/([0-9]{1,15})/", dest)
        if match:
            return redirect("detail", int(match[1]))
        return redirect("profile")
    return render(
        request,
        "form.html",
        dict(form=form, heading="Регистрация", action="Создать профиль", signup=True),
    )


@require_POST
@transaction.atomic
def demo(request):
    if request.user.is_authenticated:
        return redirect("home")
    user = User.objects.create_user(username="demo-" + uuid.uuid4().hex)
    Profile.objects.create(
        user=user, age=68, height=170, size=41, budget=4000, shock=True
    )
    login(request, user)
    messages.success(
        request,
        "Демопрофиль создан. Перчатки уже есть. Подтвердите запись, чтобы увидеть расчёт.",
    )
    group = Activity.objects.filter(picture="walk").first()
    return redirect("detail", group.pk) if group else redirect("home")


@login_required
def profile(request):
    current = Profile.objects.filter(user=request.user).first()
    form = ProfileForm(
        request.POST if request.method == "POST" else None, instance=current
    )
    back = request.GET.get("booking", "")
    target = (
        Booking.objects.filter(user=request.user, pk=int(back)).first()
        if back.isdecimal() and len(back) < 16
        else None
    )
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.user = request.user
        obj.save()
        messages.success(request, "Профиль сохранён. Списки вещей пересчитаны.")
        return redirect("kit", target.pk) if target else redirect("records")
    return render(
        request,
        "form.html",
        dict(
            form=form,
            heading="Мой профиль",
            action="Сохранить и пересчитать",
            tab="profile",
            personal=True,
        ),
    )


def detail(request, pk):
    group = get_object_or_404(Activity, pk=pk)
    p = booking = None
    if request.user.is_authenticated:
        p = Profile.objects.filter(user=request.user).first()
        booking = Booking.objects.filter(activity=group, user=request.user).first()
    if request.method == "POST":
        if not request.user.is_authenticated:
            return redirect("login")
        if not p:
            return redirect("profile")
        booking, msg = enroll(p, pk)
        if booking:
            messages.success(request, msg)
            return redirect("kit", booking.pk)
        messages.error(request, msg)
        return redirect("detail", pk)
    return render(
        request,
        "detail.html",
        dict(
            g=group,
            booking=booking,
            tab="home",
            p=p,
            invalid_age=p and not within(p, group),
            rules=rules_for(group),
        ),
    )


@login_required
def records(request):
    bookings = (
        Booking.objects.filter(user=request.user)
        .select_related("activity")
        .order_by("activity__date", "activity__time")
    )
    return render(request, "records.html", dict(bookings=bookings, tab="records"))


def own(request, pk, lock=False):
    qs = Booking.objects.select_related("activity", "user__profile")
    if lock:
        qs = Booking.objects.select_for_update(of=("self",)).select_related("activity")
    return get_object_or_404(qs, user=request.user, pk=pk)


@login_required
def remove(request, pk):
    if request.method == "POST":
        cancel(request.user, pk)
        messages.success(
            request, "Запись отменена. Место снова доступно, ссылки закрыты."
        )
        return redirect("records")
    return render(
        request, "remove.html", {"booking": own(request, pk), "tab": "records"}
    )


@login_required
@transaction.atomic
def kit(request, pk):
    booking = own(request, pk, request.method == "POST")
    if request.method == "POST":
        kind = request.POST.get("kind")
        rule = next((x for x in rules_for(booking.activity) if x.kind == kind), None)
        action = request.POST.get("action")
        if not rule or action not in ("own", "need", "add", "drop"):
            return HttpResponseBadRequest()
        owned, extras = set(booking.owned), set(booking.extras)
        if action == "own":
            owned.add(kind)
            extras.discard(kind)
        elif action == "need":
            owned.discard(kind)
        elif action == "add" and not rule.required and kind not in owned:
            extras.add(kind)
        elif action == "drop":
            extras.discard(kind)
        booking.owned, booking.extras = sorted(owned), sorted(extras)
        booking.save(update_fields=["owned", "extras"])
        return redirect(reverse("kit", args=[pk]) + "#item-" + kind)
    p = booking.user.profile
    result = plan(booking, p)
    return render(
        request, "kit.html", dict(booking=booking, p=p, tab="records", **result)
    )


@login_required
def api_plan(request, pk):
    b = own(request, pk)
    result = plan(b, b.user.profile)
    rows = [
        dict(
            category=r["rule"].kind,
            required=r["rule"].required,
            owned=r["owned"],
            title=r["rule"].get_kind_display(),
            reason=r["reason"] or r["rule"].reason,
            selected=r["selected"],
            code=r["product"].code if r["product"] else None,
        )
        for r in result.pop("rows")
    ]
    return JsonResponse(dict(rows=rows, **result))


def orders(items):
    result = {}
    sellers = Seller.objects.in_bulk({item["seller_id"] for item in items})
    products = Product.objects.select_related("seller").in_bulk(
        {item["product_id"] for item in items}
    )
    for item in items:
        seller = sellers.get(item["seller_id"])
        product = products.get(item["product_id"])
        entry = result.setdefault(
            item["seller_id"],
            dict(seller=seller, name=item["seller"], lines=[], total=0, changed=False),
        )
        if (
            not product
            or not product.stock
            or product.actual != item["price"]
            or product.seller_id != item["seller_id"]
            or product.code != item["code"]
        ):
            entry["changed"] = True
        entry["lines"].append(dict(item=item, product=product))
        entry["total"] += item["price"]
    return list(result.values())


def active_links(b):
    return b.links.filter(revoked=False, expires__gt=timezone.now()).order_by("-pk")


@login_required
def carts(request):
    bookings = (
        Booking.objects.filter(user=request.user)
        .select_related("activity", "user__profile")
        .order_by("-created")
    )
    sections = []
    for b in bookings:
        result = plan(b, b.user.profile)
        links = [
            (link, request.build_absolute_uri(reverse("shared", args=[link.token])))
            for link in active_links(b)
        ]
        sections.append(
            dict(booking=b, orders=orders(result["items"]), links=links, **result)
        )
    return render(request, "carts.html", dict(sections=sections, tab="carts"))


@login_required
@require_POST
@transaction.atomic
def share(request, pk):
    booking = own(request, pk, True)
    items = plan(booking, request.user.profile)["items"]
    if items:
        Share.objects.create(
            booking=booking, items=items, expires=timezone.now() + timedelta(hours=24)
        )
        messages.success(
            request,
            "Ссылка действует 24 часа. Скопируйте её и отправьте близкому человеку.",
        )
    else:
        messages.error(request, "Сначала добавьте товары в корзину.")
    return redirect("carts")


@login_required
@require_POST
def revoke(request, token):
    link = get_object_or_404(Share, token=token, booking__user=request.user)
    link.revoked = True
    link.save(update_fields=["revoked"])
    messages.success(request, "Ссылка отозвана.")
    return redirect("carts")


def public_link(token):
    return Share.objects.filter(
        token=token, revoked=False, expires__gt=timezone.now()
    ).first()


def expired(request):
    return render(request, "gone.html", {"public": True}, status=410)


@never_cache
def shared(request, token):
    link = public_link(token)
    if not link:
        return expired(request)
    return render(
        request,
        "shared.html",
        dict(
            public=True,
            link=link,
            orders=orders(link.items),
            total=sum(i["price"] for i in link.items),
        ),
    )


@never_cache
def checkout(request, seller, pk=None, token=None):
    if token:
        link = public_link(token)
        if not link:
            return expired(request)
        items = link.items
        back = reverse("shared", args=[token])
    else:
        if not request.user.is_authenticated:
            raise PermissionDenied
        b = own(request, pk)
        items = plan(b, b.user.profile)["items"]
        back = reverse("carts")
    order = next(
        (
            group
            for group in orders(items)
            if group["seller"] and group["seller"].pk == seller
        ),
        None,
    )
    if not order or not order["seller"].sbp:
        raise Http404
    lines = [x["item"] for x in order["lines"]]
    stamp = signing.dumps(lines, salt="checkout")
    if request.method == "POST":
        if request.POST.get("action") == "confirm":
            try:
                shown = signing.loads(
                    request.POST.get("stamp", ""), salt="checkout", max_age=1800
                )
            except signing.BadSignature:
                shown = None
            if shown != lines or not order["seller"].available or order["changed"]:
                messages.error(
                    request,
                    "Состав заказа изменился или время истекло. Проверьте корзину ещё раз.",
                )
            else:
                messages.success(
                    request, "Учебный заказ подтверждён. Деньги не списывались."
                )
        else:
            messages.info(request, "Оплата отменена. Запись на занятие сохранена.")
        return redirect(back)
    return render(
        request, "checkout.html", dict(public=True, order=order, back=back, stamp=stamp)
    )


def product(request, pk):
    obj = get_object_or_404(Product.objects.select_related("seller"), pk=pk)
    return render(request, "product.html", dict(product=obj, public=True))


@staff_member_required
def upload(request):
    if not request.user.has_perms(
        [
            "center.add_product",
            "center.change_product",
            "center.add_seller",
            "center.change_seller",
        ]
    ):
        raise PermissionDenied
    if request.method == "POST":
        file = request.FILES.get("catalog")
        if not file or file.size > 10 * 1024 * 1024:
            messages.error(request, "Выберите CSV до 10 МБ.")
        else:
            try:
                count = load_catalog(file.read())
            except (ValueError, csv.Error) as e:
                messages.error(request, f"Файл не загружен. {e}")
            else:
                messages.success(request, f"Загружено товаров: {count}.")
                return redirect("upload")
    return render(request, "upload.html")
