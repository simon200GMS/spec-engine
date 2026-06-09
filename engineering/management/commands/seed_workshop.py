"""Seed the engineering workspace: component catalog, suppliers, demo team.

Idempotent — safe to run repeatedly. Use --demo to also create demo users and
assign them to existing projects that have a specification.
"""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from accounts.models import Profile
from engineering.models import (
    Component,
    ComponentCategory,
    ProjectAssignment,
    Supplier,
)
from specs.models import Product

User = get_user_model()

SUPPLIERS = [
    ("Mouser", "https://mouser.com", "USA"),
    ("Digi-Key", "https://digikey.com", "USA"),
    ("LCSC", "https://lcsc.com", "China"),
    ("Arrow", "https://arrow.com", "USA"),
]

# (category, name, manufacturer, cost, power_ma, capacity_mah, voltage, attrs)
COMPONENTS = [
    (ComponentCategory.MCU, "STM32G071CB", "STMicro", "1.80", "15", None, "3.3V", {"core": "Cortex-M0+", "flash": "128KB"}),
    (ComponentCategory.MCU, "STM32G491", "STMicro", "3.10", "30", None, "3.3V", {"core": "Cortex-M4", "flash": "512KB"}),
    (ComponentCategory.MCU, "ESP32-S3", "Espressif", "2.40", "45", None, "3.3V", {"wireless": "Wi-Fi+BLE", "ram": "512KB"}),
    (ComponentCategory.MCU, "nRF52840", "Nordic", "3.50", "6", None, "3.3V", {"wireless": "BLE 5", "core": "Cortex-M4"}),
    (ComponentCategory.MCU, "RP2040", "Raspberry Pi", "0.90", "25", None, "3.3V", {"core": "Dual M0+"}),

    (ComponentCategory.DISPLAY, "1.3\" Mono OLED", "Generic", "2.10", "20", None, "3.3V", {"resolution": "128x64"}),
    (ComponentCategory.DISPLAY, "2.4\" IPS LCD", "Tianma", "3.50", "120", None, "3.3V", {"resolution": "320x240"}),
    (ComponentCategory.DISPLAY, "2.8\" IPS LCD", "BOE", "4.80", "150", None, "3.3V", {"resolution": "320x240"}),

    (ComponentCategory.BATTERY, "Li-Po 1000mAh", "Generic", "1.80", None, 1000, "3.7V", {"chemistry": "LiPo"}),
    (ComponentCategory.BATTERY, "Li-Po 1500mAh", "Generic", "2.20", None, 1500, "3.7V", {"chemistry": "LiPo"}),
    (ComponentCategory.BATTERY, "Li-Po 2000mAh", "Generic", "2.80", None, 2000, "3.7V", {"chemistry": "LiPo"}),

    (ComponentCategory.SPEAKER, "8Ω 1W Speaker + Class-D", "Generic", "0.70", "40", None, "3.7V", {}),
    (ComponentCategory.SENSOR, "LIS3DH Accelerometer", "STMicro", "0.85", "0.5", None, "3.3V", {"axes": 3}),
    (ComponentCategory.LED, "WS2812B RGB (x4)", "Worldsemi", "0.40", "60", None, "5V", {}),
    (ComponentCategory.CHARGING, "TP4056 USB-C Charger", "Injoinic", "0.45", None, None, "5V", {"current": "1A"}),
    (ComponentCategory.WIRELESS, "Nordic BLE Module (pre-cert)", "Nordic", "1.90", "8", None, "3.3V", {"type": "BLE 5"}),
    (ComponentCategory.MEMORY, "W25Q128 Flash 16MB", "Winbond", "0.60", "4", None, "3.3V", {"size": "16MB"}),
    (ComponentCategory.INPUT, "Silicone Keypad + Domes", "Custom", "0.55", None, None, "-", {}),
    (ComponentCategory.ENCLOSURE, "ABS/PC Enclosure Set", "Molder", "1.40", None, None, "-", {}),
]


class Command(BaseCommand):
    help = "Seed component catalog, suppliers, and (optionally) a demo team."

    def add_arguments(self, parser):
        parser.add_argument("--demo", action="store_true", help="Create demo users + assignments.")

    def handle(self, *args, **opts):
        suppliers = {}
        for name, web, country in SUPPLIERS:
            s, _ = Supplier.objects.get_or_create(name=name, defaults={"website": web, "country": country})
            suppliers[name] = s

        default_supplier = suppliers["LCSC"]
        created = 0
        for cat, name, mfr, cost, power, cap, volt, attrs in COMPONENTS:
            obj, was_created = Component.objects.get_or_create(
                category=cat, name=name,
                defaults={
                    "manufacturer": mfr,
                    "unit_cost": Decimal(cost),
                    "power_draw_ma": Decimal(power) if power else None,
                    "capacity_mah": cap,
                    "voltage": volt,
                    "attributes": attrs,
                    "default_supplier": default_supplier,
                },
            )
            created += was_created
        self.stdout.write(self.style.SUCCESS(
            f"Catalog: {Component.objects.count()} components ({created} new), "
            f"{Supplier.objects.count()} suppliers."
        ))

        if opts["demo"]:
            self._demo()

    def _demo(self):
        demo_users = [
            ("manager", "Engineering Manager", Profile.Role.MANAGER),
            ("erica", "Erica (Engineer)", Profile.Role.ENGINEER),
            ("raj", "Raj (Engineer)", Profile.Role.ENGINEER),
            ("owner", "Product Owner", Profile.Role.OWNER),
            ("factory", "Factory (Manufacturer)", Profile.Role.MANUFACTURER),
            ("supplier", "Supplier Rep", Profile.Role.SUPPLIER),
        ]
        users = {}
        for username, full, role in demo_users:
            u, created = User.objects.get_or_create(
                username=username, defaults={"first_name": full.split()[0]}
            )
            if created:
                u.set_password("workshop123")
                u.save()
            Profile.objects.update_or_create(user=u, defaults={"role": role})
            users[username] = u

        # Attach the vendor demo users to vendor orgs (created by bootstrap_pipeline).
        from accounts.models import Organization, OrganizationMembership
        mfg = Organization.objects.filter(kind=Organization.Kind.MANUFACTURER).first()
        sup = Organization.objects.filter(kind=Organization.Kind.SUPPLIER).first()
        if mfg:
            OrganizationMembership.objects.get_or_create(
                organization=mfg, user=users["factory"],
                defaults={"org_role": OrganizationMembership.OrgRole.ORG_ADMIN, "is_default": True},
            )
        if sup:
            OrganizationMembership.objects.get_or_create(
                organization=sup, user=users["supplier"],
                defaults={"org_role": OrganizationMembership.OrgRole.ORG_ADMIN, "is_default": True},
            )

        engineers = [users["erica"], users["raj"]]
        assigned = 0
        for project in Product.objects.filter(specification__isnull=False):
            for i, eng in enumerate(engineers):
                _, c = ProjectAssignment.objects.get_or_create(
                    project=project, engineer=eng,
                    defaults={
                        "role": ProjectAssignment.Role.LEAD if i == 0 else ProjectAssignment.Role.CONTRIBUTOR,
                        "assigned_by": users["manager"],
                    },
                )
                assigned += c
        self.stdout.write(self.style.SUCCESS(
            f"Demo: {len(users)} users (password 'workshop123'), {assigned} new assignments."
        ))
