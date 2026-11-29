from datetime import date, timedelta
from decimal import Decimal

from apps.capacity.models import StorageCapacity
from apps.facilities.models import Facility
from apps.geography.models import AdministrativeArea, Country
from apps.inventory.models import ConsumptionObservation
from apps.optimisation.models import (CountryTransferPolicy, InventoryCommitment, RouteEstimate)
from apps.surveillance.models import ReportingPeriod
from tests.inventory_factories import make_inventory


def make_optimisation_case(*, country_code="KE", expiry_days=120, route_capacity="35", receiving_capacity="100",
                           cold_chain=False, route_cold_chain=False, reserved="10", outbound_commitment="20"):
    source = make_inventory(country_code=country_code, lot=f"OPT-{country_code}", expiry_days=expiry_days,
                            on_hand="100", reserved=reserved)
    country, area, commodity = source["country"], source["area"], source["commodity"]
    commodity.cold_chain_required = cold_chain
    commodity.save(update_fields=("cold_chain_required", "updated_at"))
    destination = Facility.objects.create(country=country, administrative_area=area,
                                          name=f"Synthetic {country_code} Optimisation Destination")
    as_of = date.today()
    period = ReportingPeriod.objects.create(
        country=country, period_type=ReportingPeriod.PeriodType.MONTH,
        start_date=as_of - timedelta(days=29), end_date=as_of, label="Synthetic optimisation period",
    )
    CountryTransferPolicy.objects.create(
        country=country, commodity=commodity, allow_in_country_transfers=True,
        allow_cross_admin_area=False, source_safety_stock_days=30, destination_target_stock_days=30,
        minimum_remaining_shelf_life_days=30, expiry_risk_window_days=90,
    )
    storage_type = StorageCapacity.StorageType.COLD if cold_chain else StorageCapacity.StorageType.AMBIENT
    StorageCapacity.objects.create(
        facility=destination, reporting_period=period, storage_type=storage_type,
        capacity_quantity=Decimal(receiving_capacity), occupied_quantity=Decimal("0"),
        unit=commodity.unit_of_measure, temperature_min_c=Decimal("2") if cold_chain else None,
        temperature_max_c=Decimal("8") if cold_chain else None,
        provenance=source["provenance"], last_updated_at=source["provenance"].created_at,
    )
    RouteEstimate.objects.create(
        origin=source["facility"], destination=destination, commodity=commodity,
        distance_km=Decimal("12.500"), travel_time_minutes=75,
        transport_cost_per_unit=Decimal("0.5000"), currency_code=country.currency_code,
        transport_capacity=Decimal(route_capacity), capacity_unit=commodity.unit_of_measure,
        supports_cold_chain=route_cold_chain, valid_from=as_of - timedelta(days=5),
        method="SYNTHETIC_TEST_ROUTE", travel_time_method="SYNTHETIC_TEST_TRAFFIC",
        provenance=source["provenance"],
    )
    for facility, quantity in ((source["facility"], Decimal("1")), (destination, Decimal("2"))):
        for days_ago in range(1, 15):
            start = as_of - timedelta(days=days_ago)
            ConsumptionObservation.objects.create(
                facility=facility, commodity=commodity, interval_start=start,
                interval_end=start + timedelta(days=1), quantity_consumed=quantity,
                unit=commodity.unit_of_measure, provenance=source["provenance"],
            )
    commitment = None
    if Decimal(outbound_commitment) > 0:
        commitment = InventoryCommitment.objects.create(
            facility=source["facility"], commodity=commodity, batch=source["batch"], direction="OUTBOUND",
            quantity=Decimal(outbound_commitment), unit=commodity.unit_of_measure, due_date=as_of + timedelta(days=5),
            reference="synthetic existing commitment", provenance=source["provenance"],
        )
    return {**source, "destination": destination, "period": period, "asOf": as_of,
            "commitment": commitment}
