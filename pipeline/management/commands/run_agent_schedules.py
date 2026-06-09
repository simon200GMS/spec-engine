"""Run scheduled agent triggers. Wire to a Railway cron (e.g. every 6h):

    python manage.py run_agent_schedules --cron 6h
"""

from django.core.management.base import BaseCommand

from pipeline import dispatch


class Command(BaseCommand):
    help = "Execute schedule-kind agent triggers."

    def add_arguments(self, parser):
        parser.add_argument("--cron", default="*", help="Cron label to run (default: all).")

    def handle(self, *args, **opts):
        n = dispatch.run_scheduled(opts["cron"])
        self.stdout.write(self.style.SUCCESS(f"Ran {n} scheduled agent invocation(s)."))
