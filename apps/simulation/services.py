from datetime import timedelta

from django.db import transaction
from django.db.models import F, Q, Sum
from django.utils import timezone

from apps.facilities.models import Facility
from apps.identity.scopes import scope_sensitive_queryset
from apps.inventory.models import InventoryBatch, StockMovement
from apps.optimisation.models import InventoryCommitment, RouteEstimate
from apps.logistics.models import TransportRoute
from engines.simulation.engine import MODEL_VERSION, run_simulation

from .models import SimulationRun


def descendant_area_ids(area):
    ids, frontier = {area.pk}, [area.pk]
    while frontier:
        children = list(area.__class__.objects.filter(parent_id__in=frontier).values_list("id", flat=True))
        ids.update(children)
        frontier = children
    return ids


def build_snapshot(run, permitted_facility_ids=None):
    facilities = Facility.objects.filter(country=run.country, is_active=True).select_related("administrative_area")
    if run.administrative_area_scope_id:
        facilities = facilities.filter(administrative_area_id__in=descendant_area_ids(run.administrative_area_scope))
    if permitted_facility_ids is not None:
        facilities = facilities.filter(pk__in=permitted_facility_ids)
    days = max(1, (run.baseline_end - run.baseline_start).days + 1)
    snapshot_date = timezone.localdate()
    horizon_end = snapshot_date + timedelta(days=days)
    rows = []
    for facility in facilities.order_by("id"):
        stocks = InventoryBatch.objects.filter(facility=facility).values("commodity_id", "commodity__name",
            "commodity__unit_of_measure", "commodity__cold_chain_required").annotate(
                available=Sum("on_hand_quantity") - Sum("reserved_quantity"))
        for stock in stocks:
            movements = StockMovement.objects.filter(batch__facility=facility, batch__commodity_id=stock["commodity_id"],
                movement_type=StockMovement.MovementType.ISSUE,
                occurred_at__date__gte=run.baseline_start, occurred_at__date__lte=run.baseline_end
            ).aggregate(total=Sum("on_hand_delta"))["total"] or 0
            inbound = InventoryCommitment.objects.filter(facility=facility, commodity_id=stock["commodity_id"],
                direction=InventoryCommitment.Direction.INBOUND, status=InventoryCommitment.Status.ACTIVE
            ).filter(Q(due_date__isnull=True) | Q(due_date__range=(snapshot_date, horizon_end))).aggregate(
                total=Sum("quantity"))["total"] or 0
            route = TransportRoute.objects.filter(destination=facility, country=run.country).order_by("-assessed_at").first()
            route_cost = RouteEstimate.objects.filter(destination=facility, commodity_id=stock["commodity_id"],
                is_active=True, valid_from__lte=snapshot_date).filter(
                    models_q_valid(snapshot_date)).order_by("-valid_from", "-created_at").first()
            risk_stock = InventoryBatch.objects.filter(facility=facility, commodity_id=stock["commodity_id"],
                expiry_date__gte=snapshot_date, expiry_date__lte=snapshot_date + timedelta(days=90)
            ).aggregate(total=Sum(F("on_hand_quantity") - F("reserved_quantity")))["total"] or 0
            rows.append({
                "facility_id": str(facility.pk), "facility_name": facility.name,
                "administrative_area_id": str(facility.administrative_area_id) if facility.administrative_area_id else None,
                "commodity_id": str(stock["commodity_id"]), "commodity_name": stock["commodity__name"],
                "unit": stock["commodity__unit_of_measure"], "cold_chain_required": stock["commodity__cold_chain_required"],
                "available_stock": float(stock["available"] or 0), "daily_demand": abs(float(movements)) / days,
                "expected_inbound": float(inbound), "expiry_risk_quantity": float(risk_stock),
                "route_accessible": route is None or route.accessibility != TransportRoute.Accessibility.BLOCKED,
                "route_accessibility": ("ASSUMED_ACCESSIBLE" if route is None else route.accessibility),
                "transport_cost_per_unit": float(route_cost.transport_cost_per_unit or 0) if route_cost else 0,
            })
    return {"captured_at": timezone.now().isoformat(), "baseline_start": run.baseline_start.isoformat(),
            "baseline_end": run.baseline_end.isoformat(), "horizon_days": days, "facility_commodities": rows,
            "snapshot_note": "Current inventory and commitments are frozen at request time; baseline demand uses recorded issues over the selected period."}


def models_q_valid(as_of):
    from django.db.models import Q
    return Q(valid_to__isnull=True) | Q(valid_to__gte=as_of)


@transaction.atomic
def execute_simulation(run_id):
    run = SimulationRun.objects.select_for_update().get(pk=run_id)
    if run.status == SimulationRun.Status.COMPLETED:
        return run
    run.status = SimulationRun.Status.RUNNING
    run.started_at = timezone.now()
    permitted_ids = run.input_snapshot.get("permitted_facility_ids")
    if permitted_ids is not None:
        run.input_snapshot = build_snapshot(run, permitted_ids)
    run.save(update_fields=("status", "started_at", "input_snapshot", "updated_at"))
    run.results = run_simulation(run.input_snapshot, run.scenario_type, run.scenario_parameters)
    run.status = SimulationRun.Status.COMPLETED
    run.completed_at = timezone.now()
    run.model_version = MODEL_VERSION
    run.save(update_fields=("results", "status", "completed_at", "model_version", "updated_at"))
    return run


def fail_simulation(run_id, message="Simulation execution failed"):
    SimulationRun.objects.filter(pk=run_id).exclude(status=SimulationRun.Status.COMPLETED).update(
        status=SimulationRun.Status.FAILED, error_message=message[:500], completed_at=timezone.now())
