import csv, io
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from .models import Product, Seller

COLUMNS = "code,kind,title,details,seller,sbp,price,discount,confirmed,terms,stock,low,high,shock,size,grip,insole,url,updated".split(
    ","
)


def flag(value):
    if value not in ("0", "1"):
        raise ValueError("Ожидается 0 или 1.")
    return value == "1"


@transaction.atomic
def load_catalog(raw):
    stream = io.StringIO(raw.decode("utf-8-sig"), newline="")
    reader = csv.DictReader(stream, strict=True)
    if reader.fieldnames != COLUMNS:
        raise ValueError("Проверьте заголовок и запятые в файле CSV.")
    batch = []
    seen = set()
    sellers = {}
    now = timezone.now()
    for row in reader:
        try:
            if None in row or None in row.values():
                raise ValueError("Неверное число полей.")
            fields = {k: v.strip() for k, v in row.items()}
            name = fields.pop("seller")
            if not name or len(name) > 90:
                raise ValueError("Проверьте название продавца.")
            sbp = flag(fields.pop("sbp"))
            if name not in sellers:
                sellers[name] = Seller.objects.update_or_create(
                    name=name, defaults={"sbp": sbp}
                )[0]
            if sellers[name].sbp != sbp:
                raise ValueError("Разные условия СБП для одного продавца.")
            if fields["code"] in seen:
                raise ValueError("Код повторяется в файле.")
            seen.add(fields["code"])
            for k in ("price", "discount", "low", "high", "size"):
                fields[k] = int(fields[k]) if fields[k] else None
            for k in ("stock", "confirmed", "grip", "shock"):
                fields[k] = (
                    None if k == "shock" and fields[k] == "" else flag(fields[k])
                )
            stamp = fields["updated"]
            fields["updated"] = parse_datetime(stamp) if stamp else now
            if fields["updated"] is None or timezone.is_naive(fields["updated"]):
                raise ValueError("Нужны дата, время и часовой пояс.")
            product = Product(seller=sellers[name], **fields)
            product.full_clean(
                exclude=["seller"], validate_unique=False, validate_constraints=False
            )
            batch.append(product)
        except (ValueError, TypeError, ValidationError) as e:
            raise ValueError(f"Строка {reader.line_num}. {e}") from e
    if not batch:
        raise ValueError("Файл не содержит предложений.")
    Product.objects.bulk_create(
        batch,
        update_conflicts=True,
        unique_fields=["code"],
        update_fields=[
            f.name for f in Product._meta.fields if f.name not in ("id", "code")
        ],
        batch_size=400,
    )
    return len(batch)
