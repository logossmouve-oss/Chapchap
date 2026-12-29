from django.core.management.base import BaseCommand
from django.utils import timezone

from events.models import Order
from events.services import expire_reservation


class Command(BaseCommand):
    help = "Libère les réservations de billets arrivées à expiration."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=500)

    def handle(self, *args, **options):
        limit = max(1, min(options["limit"], 5000))
        expired_ids = list(
            Order.objects.filter(
                status=Order.Status.PENDING,
                expires_at__lte=timezone.now(),
            ).order_by("expires_at").values_list("id", flat=True)[:limit]
        )
        count = 0
        for order_id in expired_ids:
            if expire_reservation(order_id=order_id):
                count += 1
        self.stdout.write(self.style.SUCCESS(f"{count} réservation(s) libérée(s)."))
