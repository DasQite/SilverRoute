from django import template

register = template.Library()


@register.filter
def rub(value):
    return f"{value:,}".replace(",", "\u00a0") + "\u00a0₽"


@register.filter
def places(n):
    form = (
        "мест"
        if 11 <= n % 100 <= 14
        else {1: "место", 2: "места", 3: "места", 4: "места"}.get(n % 10, "мест")
    )
    return f"{n} {form}"
