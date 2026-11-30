from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db.models import F, Sum
from django.utils import timezone

from apps.identity.scopes import scope_sensitive_queryset
from apps.inventory.models import InventoryBatch
from apps.logistics.models import TransferItem, TransferOrder
from common.permissions import OPTIMISATION_READ_ROLES
from engines.sustainability import MODEL_VERSION, VEHICLE_EMISSIONS_KG_CO2E_PER_KM

from .models import VerifiedWastePrevention


def _scope_facilities(user, country=None, area=None):
    from apps.facilities.models import Facility
    queryset = Facility.objects.filter(is_active=True)
    if country:
        queryset = queryset.filter(country=country)
    if area:
        descendant_ids, frontier = {area.pk}, [area.pk]
        while frontier:
            children = list(area.__class__.objects.filter(parent_id__in=frontier).values_list("id", flat=True))
            descendant_ids.update(children)
            frontier = children
        queryset = queryset.filter(administrative_area_id__in=descendant_ids)
    return scope_sensitive_queryset(user, queryset, country_field="country_id", area_field="administrative_area_id",
                                   allowed_roles=OPTIMISATION_READ_ROLES)


def calculate_sustainability(user, country=None, area=None):
    facility_ids = list(_scope_facilities(user, country, area).values_list("id", flat=True))
    today = timezone.localdate()
    at_risk = InventoryBatch.objects.filter(facility_id__in=facility_ids, on_hand_quantity__gt=0,
        expiry_date__gte=today, expiry_date__lte=today + timedelta(days=90))
    opportunities = at_risk.aggregate(quantity=Sum(F("on_hand_quantity") - F("reserved_quantity")))["quantity"] or Decimal("0")
    opportunity_count = at_risk.values("facility_id", "commodity_id").distinct().count()
    opportunity_by_unit = {
        row["commodity__unit_of_measure"]: float(row["quantity"] or 0)
        for row in at_risk.values("commodity__unit_of_measure").annotate(
            quantity=Sum(F("on_hand_quantity") - F("reserved_quantity")))
    }

    items = TransferItem.objects.filter(order__destination_id__in=facility_ids).select_related(
        "order", "order__route", "commodity")
    approved_items = items.filter(order__status__in=(TransferOrder.Status.APPROVED, TransferOrder.Status.PREPARING,
        TransferOrder.Status.IN_TRANSIT, TransferOrder.Status.RECEIVED))
    completed_items = items.filter(order__status=TransferOrder.Status.RECEIVED)
    approved_quantity = approved_items.aggregate(total=Sum("approved_quantity"))["total"] or Decimal("0")
    received_quantity = completed_items.aggregate(total=Sum("received_quantity"))["total"] or Decimal("0")
    approved_by_unit = {row["unit"]: float(row["total"] or 0) for row in
        approved_items.values("unit").annotate(total=Sum("approved_quantity"))}
    received_by_unit = {row["unit"]: float(row["total"] or 0) for row in
        completed_items.values("unit").annotate(total=Sum("received_quantity"))}
    # Waste prevention belongs to the scoped donor facility; recovery belongs to the receiving facility.
    donor_items = TransferItem.objects.filter(order__origin_id__in=facility_ids,
        order__status=TransferOrder.Status.RECEIVED)
    verified = VerifiedWastePrevention.objects.filter(transfer_item__in=donor_items).select_related(
        "transfer_item__commodity", "transfer_item__order")
    verified_quantity = verified.aggregate(total=Sum("quantity"))["total"] or Decimal("0")
    verified_by_unit = {row["transfer_item__commodity__unit_of_measure"]: float(row["total"] or 0)
        for row in verified.values("transfer_item__commodity__unit_of_measure").annotate(total=Sum("quantity"))}

    planned_km = Decimal("0")
    observed_km = Decimal("0")
    for item in approved_items.exclude(order__status=TransferOrder.Status.RECEIVED):
        route = item.order.route
        if route and route.distance_km is not None:
            planned_km += route.distance_km
    for item in completed_items:
        route = item.order.route
        if route and route.distance_km is not None:
            observed_km += route.distance_km
    emissions = observed_km * Decimal(str(VEHICLE_EMISSIONS_KG_CO2E_PER_KM))
    # Procurement avoided is only valued against explicitly verified prevented waste, using the latest verified price.
    avoided_by_currency = defaultdict(Decimal)
    for item in verified.select_related("transfer_item__commodity"):
        price = item.transfer_item.commodity.commodity_price_observations.filter(
            verification_status="VERIFIED", country=item.transfer_item.order.country,
        ).order_by("-valid_from").first()
        if price and price.unit == item.transfer_item.commodity.unit_of_measure:
            avoided_by_currency[price.currency_code] += item.quantity * price.unit_price
    avoided = sum(avoided_by_currency.values(), Decimal("0")) if country else None

    return {
        "model_version": MODEL_VERSION, "illustrative_estimates": True,
        "methodology": {
            "potential_waste_prevented": "Only explicit evidence-backed VerifiedWastePrevention records; expiry-risk inventory is reported as an opportunity and is not counted as prevented waste.",
            "resource_recovered": "Received transfer quantities; approved and in-transit transfers are excluded from completed recovery.",
            "procurement_avoided": "Verified waste-prevention quantity multiplied by the latest verified commodity price; absent prices are omitted.",
            "transportation": "Route distance per eligible transfer item is a vehicle-kilometre proxy; item lines may overstate trips when a shipment has multiple commodities.",
            "emissions": f"Illustrative {VEHICLE_EMISSIONS_KG_CO2E_PER_KM} kg CO2e per vehicle-km applied to received transfer routes. Net climate benefit is not asserted because item mass, vehicle load, and counterfactual procurement transport are unavailable.",
            "deduplication": "One verification per transfer item; received quantities come from the unique transfer item record and are grouped by receipt month.",
        },
        "metrics": {
            "quantity_unit_basis": "Mixed units may be present in totals; use the by_unit fields for comparable quantities.",
            "identified_opportunity_quantity": float(opportunities),
            "identified_opportunity_quantity_by_unit": opportunity_by_unit,
            "identified_opportunity_facility_commodity_pairs": opportunity_count,
            "modelled_estimate_quantity": float(opportunities * Decimal("0.5")),
            "modelled_estimate_quantity_by_unit": {unit: value * 0.5 for unit, value in opportunity_by_unit.items()},
            "modelled_estimate_assumption": "Illustrative 50% of identified expiry-risk quantity is assumed recoverable through timely action; this is not verified prevention.",
            "approved_transfer_quantity": float(approved_quantity),
            "approved_transfer_quantity_by_unit": approved_by_unit,
            "completed_transfer_quantity": float(received_quantity), "completed_transfer_quantity_by_unit": received_by_unit,
            "verified_waste_prevented_quantity": float(verified_quantity),
            "verified_waste_prevented_quantity_by_unit": verified_by_unit,
            "estimated_procurement_potentially_avoided": float(avoided) if avoided is not None else None,
            "estimated_procurement_potentially_avoided_by_currency": {
                key: float(value) for key, value in avoided_by_currency.items()},
            "currency": country.currency_code if country else None,
            "planned_transport_burden_vehicle_km": float(planned_km), "completed_transport_burden_vehicle_km": float(observed_km),
            "estimated_transport_emissions_kg_co2e": float(emissions),
        },
    }


def sustainability_trends(user, country=None, area=None):
    facility_ids = list(_scope_facilities(user, country, area).values_list("id", flat=True))
    queryset = TransferItem.objects.filter(order__status=TransferOrder.Status.RECEIVED,
        order__destination_id__in=facility_ids).select_related("order")
    donor_items = TransferItem.objects.filter(order__status=TransferOrder.Status.RECEIVED,
        order__origin_id__in=facility_ids)
    recovered = defaultdict(Decimal)
    prevented = defaultdict(Decimal)
    for item in queryset:
        if item.order.received_at:
            month = item.order.received_at.strftime("%Y-%m")
            recovered[month] += item.received_quantity or Decimal("0")
    for verification in VerifiedWastePrevention.objects.filter(transfer_item__in=donor_items):
        prevented[verification.verified_at.strftime("%Y-%m")] += verification.quantity
    return [{"period": month, "completed_recovery_quantity": float(recovered[month]),
             "verified_waste_prevented_quantity": float(prevented[month])}
            for month in sorted(set(recovered) | set(prevented))]
