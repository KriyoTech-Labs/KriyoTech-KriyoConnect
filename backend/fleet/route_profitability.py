from decimal import Decimal
from hashlib import sha256

from django.db.models import Case, F, When
from django.db.models.functions import Abs


SIGNED_TRIP_COST = Case(When(is_refund=True, then=-Abs("amount")), default=F("amount"))
APPROVED_ACTUAL_LINE = {"status": "APPROVED", "is_estimated": False}

MASS_IN_TONNES = {
    "kg": Decimal("0.001"),
    "kgs": Decimal("0.001"),
    "kilogram": Decimal("0.001"),
    "kilograms": Decimal("0.001"),
    "t": Decimal("1"),
    "tonne": Decimal("1"),
    "tonnes": Decimal("1"),
    "metric ton": Decimal("1"),
    "metric tons": Decimal("1"),
    "mt": Decimal("1"),
}


def route_endpoints(trip):
    order = trip.transport_order
    origin = " ".join(trip.origin.split()) or (" ".join(order.origin.split()) if order else "")
    destination = " ".join(trip.destination.split()) or (" ".join(order.destination.split()) if order else "")
    return origin, destination


def route_key(origin, destination):
    if not origin or not destination:
        return ""
    # Escape the separator so locations containing a pipe cannot collide.
    key = "|".join(value.casefold().replace("%", "%25").replace("|", "%7C") for value in (origin, destination))
    if len(key) > 360:
        return f"route:{sha256(key.encode()).hexdigest()}"
    return key


def load_unit_key(unit):
    unit = " ".join(unit.lower().split())
    return {
        "pieces": "piece", "pcs": "piece", "pallets": "pallet", "boxes": "box",
        "m³": "cbm", "m3": "cbm", "cubic meters": "cbm", "cubic metres": "cbm",
    }.get(unit, unit)


def convert_load(quantity, source_unit, target_unit):
    source, target = load_unit_key(source_unit), load_unit_key(target_unit)
    if source and source == target:
        return quantity
    if source in MASS_IN_TONNES and target in MASS_IN_TONNES:
        return quantity * MASS_IN_TONNES[source] / MASS_IN_TONNES[target]
    return None
