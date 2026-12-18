from datetime import timedelta
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from center.models import Booking, Share
from center.services import cancel


class Command(BaseCommand):
    help = "Освободить места демопрофилей старше суток, сохраняя действующие ссылки."

    @transaction.atomic
    def handle(self, **kwargs):
        now = timezone.now()
        profiles = User.objects.select_for_update().filter(
            username__startswith="demo-",
            date_joined__lt=now - timedelta(hours=24),
            is_staff=False,
        )
        for u in profiles:
            if (
                u.has_usable_password()
                or Share.objects.filter(
                    booking__user=u, revoked=False, expires__gt=now
                ).exists()
            ):
                continue
            for pk in list(Booking.objects.filter(user=u).values_list("pk", flat=True)):
                cancel(u, pk)
            u.delete()
