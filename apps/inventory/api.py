from datetime import date, timedelta
import uuid

from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.facilities.models import Facility
from apps.geography.models import AdministrativeArea
from common.exceptions import StockInputError

from apps.provenance.models import ProvenanceRecord
from apps.identity.scopes import scope_inventory_queryset
from apps.api.pagination import ApiPagination
from apps.forecasting.expiry_services import expiry_risk_assessments
from apps.forecasting.serializers import ExpiryRiskSerializer, PaginatedExpiryRiskSerializer
from common.permissions import InventoryScopePermission
from common.throttles import SensitiveRateThrottle

from .models import Commodity, InventoryBatch, StockMovement
from .serializers import (
    CommoditySerializer,
    FefoIssueCreateSerializer,
    InventoryAreaSummaryResponseSerializer,
    InventoryBatchSerializer,
    InventorySummaryResponseSerializer,
    StockMovementCreateSerializer,
    StockMovementSerializer,
)
from .services import (
    inventory_summary,
    issue_fefo_stock,
    record_stock_movement,
    resolve_expiry_window,
    stock_status_by_batch,
)


def filtered_batches(params, *, user=None):
    """Apply supported query filters before any summary or status calculation."""
    queryset = InventoryBatch.objects.select_related(
        "facility", "facility__country", "facility__administrative_area", "commodity", "commodity__category",
        "provenance", "source",
    ).all()
    if user is not None:
        queryset = scope_inventory_queryset(user, queryset)
    country_code = params.get("countryCode")
    facility_id = _validated_uuid(params.get("facilityId"), "facilityId")
    commodity_id = _validated_uuid(params.get("commodityId"), "commodityId")
    area_id = _validated_uuid(params.get("adminAreaId"), "adminAreaId")
    inventory_condition = params.get("inventoryCondition")
    expiry_from = _validated_date(params.get("expiryFrom"), "expiryFrom")
    expiry_to = _validated_date(params.get("expiryTo"), "expiryTo")
    expiry_period = params.get("expiryPeriodDays")

    if country_code:
        queryset = queryset.filter(facility__country__code=country_code.upper())
    if facility_id:
        queryset = queryset.filter(facility_id=facility_id)
    if commodity_id:
        queryset = queryset.filter(commodity_id=commodity_id)
    if area_id:
        try:
            area = AdministrativeArea.objects.only("id", "country_id").get(pk=area_id)
        except (AdministrativeArea.DoesNotExist, ValueError) as exc:
            raise StockInputError("adminAreaId must identify an existing administrative area.") from exc
        descendant_ids = [area.pk]
        frontier = [area.pk]
        while frontier:
            children = list(AdministrativeArea.objects.filter(parent_id__in=frontier).values_list("id", flat=True))
            descendant_ids.extend(children)
            frontier = children
        queryset = queryset.filter(facility__administrative_area_id__in=descendant_ids)
    if inventory_condition:
        if inventory_condition.upper() not in set(InventoryBatch.StorageCondition.values):
            raise StockInputError("inventoryCondition is not a supported inventory condition.")
        queryset = queryset.filter(storage_condition=inventory_condition.upper())
    if expiry_from:
        queryset = queryset.filter(expiry_date__gte=expiry_from)
    if expiry_to:
        queryset = queryset.filter(expiry_date__lte=expiry_to)
    if expiry_period not in (None, ""):
        window = resolve_expiry_window(expiry_period)
        queryset = queryset.filter(expiry_date__lte=timezone.localdate() + timedelta(days=window))
    batch_status = params.get("batchStatus", "").upper()
    allowed_statuses = {"EXPIRED", "COMPROMISED", "OUT_OF_STOCK", "EXPIRING", "UNKNOWN", "CRITICAL", "WATCH", "HEALTHY"}
    if batch_status and batch_status not in allowed_statuses:
        raise StockInputError("batchStatus is not a supported stock status.")
    return queryset.order_by("expiry_date", "created_at"), batch_status


def _validated_uuid(value, field_name):
    if not value:
        return None
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError) as exc:
        raise StockInputError(f"{field_name} must be a UUID.") from exc


def _validated_date(value, field_name):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise StockInputError(f"{field_name} must use YYYY-MM-DD format.") from exc


INVENTORY_FILTER_PARAMETERS = [
    OpenApiParameter("countryCode", str, description="Narrow to an authorized country code."),
    OpenApiParameter("facilityId", str, description="Facility UUID."),
    OpenApiParameter("commodityId", str, description="Commodity UUID."),
    OpenApiParameter("adminAreaId", str, description="Administrative area UUID; includes descendants."),
    OpenApiParameter("expiryFrom", str, description="Inclusive YYYY-MM-DD lower bound."),
    OpenApiParameter("expiryTo", str, description="Inclusive YYYY-MM-DD upper bound."),
    OpenApiParameter("expiryPeriodDays", int, description="Expiry window in days from 0 through 3650."),
    OpenApiParameter("batchStatus", str, enum=("EXPIRED", "COMPROMISED", "OUT_OF_STOCK", "EXPIRING", "UNKNOWN",
                                                 "CRITICAL", "WATCH", "HEALTHY")),
    OpenApiParameter("inventoryCondition", str, enum=InventoryBatch.StorageCondition.values),
]


class CommodityListView(generics.ListAPIView):
    serializer_class = CommoditySerializer
    permission_classes = (InventoryScopePermission,)
    queryset = Commodity.objects.filter(is_active=True).select_related("category").order_by("name")
    search_fields = ("name", "code", "sku", "category__name")
    ordering_fields = ("name", "code", "created_at")


@extend_schema(parameters=INVENTORY_FILTER_PARAMETERS)
class BatchListView(generics.ListAPIView):
    serializer_class = InventoryBatchSerializer
    permission_classes = (InventoryScopePermission,)
    search_fields = ("lot_number", "facility__name", "commodity__name", "commodity__code")
    ordering_fields = ("expiry_date", "created_at", "last_verified_at")

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return InventoryBatch.objects.none()
        queryset, _ = filtered_batches(self.request.query_params, user=self.request.user)
        return queryset

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        requested_status = self.request.query_params.get("batchStatus", "").upper()
        if requested_status:
            statuses = stock_status_by_batch(
                queryset, expiry_window_days=resolve_expiry_window(self.request.query_params.get("expiryPeriodDays"))
            )
            ids = [pk for pk, data in statuses.items() if data["status"] == requested_status]
            queryset = queryset.filter(pk__in=ids)
        return queryset

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if not hasattr(self, "_stock_status_cache"):
            query = self.filter_queryset(self.get_queryset())
            self._stock_status_cache = stock_status_by_batch(
                query, expiry_window_days=resolve_expiry_window(self.request.query_params.get("expiryPeriodDays"))
            )
        context["stock_status"] = self._stock_status_cache
        return context


class BatchDetailView(generics.RetrieveAPIView):
    serializer_class = InventoryBatchSerializer
    permission_classes = (InventoryScopePermission,)
    queryset = InventoryBatch.objects.select_related(
        "facility", "facility__country", "facility__administrative_area", "commodity", "commodity__category",
        "provenance", "source",
    )

    def get_serializer_context(self):
        context = super().get_serializer_context()
        batch = getattr(self, "_object", None)
        if batch is None:
            batch = self.get_object()
            self._object = batch
        context["stock_status"] = stock_status_by_batch(
            [batch], expiry_window_days=resolve_expiry_window(self.request.query_params.get("expiryPeriodDays"))
        )
        return context

    def get_object(self):
        obj = super().get_object()
        self._object = obj
        return obj


@extend_schema(parameters=[
    *INVENTORY_FILTER_PARAMETERS,
    OpenApiParameter("groupBy", str, enum=("commodity", "facility", "adminArea")),
])
class InventorySummaryView(APIView):
    permission_classes = (InventoryScopePermission,)

    @extend_schema(responses=InventorySummaryResponseSerializer)
    def get(self, request):
        queryset, _ = filtered_batches(request.query_params, user=request.user)
        group_by = request.query_params.get("groupBy", "commodity")
        results = inventory_summary(queryset=queryset, group_by=group_by)
        paginator = ApiPagination()
        page = paginator.paginate_queryset(results, request, view=self)
        payload = paginator.get_paginated_response(page).data
        payload.update({"groupBy": group_by, "asOf": timezone.now()})
        return Response(payload)


@extend_schema(parameters=INVENTORY_FILTER_PARAMETERS, responses=InventoryAreaSummaryResponseSerializer)
class InventoryByCommodityAreaView(APIView):
    permission_classes = (InventoryScopePermission,)

    def get(self, request):
        queryset, _ = filtered_batches(request.query_params, user=request.user)
        summary = inventory_summary(queryset=queryset, group_by="adminArea")
        results = [{key: row[key] for key in (
            "administrativeAreaId", "name", "countryCode", "commodityId", "commodityCode", "commodityName",
            "batchCount", "quantityOnHand", "quantityReserved", "quantityAvailable", "unit", "lastVerifiedAt",
        )} for row in summary]
        paginator = ApiPagination()
        page = paginator.paginate_queryset(results, request, view=self)
        payload = paginator.get_paginated_response(page).data
        payload["asOf"] = timezone.now()
        return Response(payload)


@extend_schema(parameters=INVENTORY_FILTER_PARAMETERS)
class FacilityInventoryView(generics.ListAPIView):
    serializer_class = InventoryBatchSerializer
    permission_classes = (InventoryScopePermission,)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return InventoryBatch.objects.none()
        facility = get_object_or_404(Facility, pk=self.kwargs["facility_id"])
        queryset, _ = filtered_batches(self.request.query_params, user=self.request.user)
        return queryset.filter(facility=facility)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if not hasattr(self, "_stock_status_cache"):
            batches = list(self.filter_queryset(self.get_queryset()))
            self._stock_status_cache = stock_status_by_batch(
                batches, expiry_window_days=resolve_expiry_window(self.request.query_params.get("expiryPeriodDays"))
            )
        context["stock_status"] = self._stock_status_cache
        return context


@extend_schema(parameters=[
    *INVENTORY_FILTER_PARAMETERS,
    OpenApiParameter("batchId", str),
    OpenApiParameter("movementType", str, enum=StockMovement.MovementType.values),
])
class InventoryMovementsView(generics.ListAPIView):
    serializer_class = StockMovementSerializer
    permission_classes = (InventoryScopePermission,)
    search_fields = ("batch__lot_number", "reason", "reference_type")
    ordering_fields = ("occurred_at", "recorded_at")

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return StockMovement.objects.none()
        queryset = StockMovement.objects.select_related("batch", "batch__facility", "batch__facility__country",
                                                        "batch__commodity", "provenance", "source", "actor")
        scoped_batches, requested_status = filtered_batches(self.request.query_params, user=self.request.user)
        queryset = queryset.filter(batch__in=scoped_batches)
        batch_id = _validated_uuid(self.request.query_params.get("batchId"), "batchId")
        movement_type = self.request.query_params.get("movementType")
        if movement_type and movement_type.upper() not in set(StockMovement.MovementType.values):
            raise StockInputError("movementType is not a supported movement type.")
        if batch_id:
            queryset = queryset.filter(batch_id=batch_id)
        if movement_type:
            queryset = queryset.filter(movement_type=movement_type.upper())
        if requested_status:
            statuses = stock_status_by_batch(
                scoped_batches,
                expiry_window_days=resolve_expiry_window(self.request.query_params.get("expiryPeriodDays")),
            )
            queryset = queryset.filter(batch_id__in=[pk for pk, value in statuses.items()
                                                      if value["status"] == requested_status])
        return queryset.order_by("-occurred_at", "-created_at")


@extend_schema(request=StockMovementCreateSerializer, responses={201: StockMovementSerializer})
class StockMovementCreateView(APIView):
    permission_classes = (InventoryScopePermission,)
    throttle_classes = (SensitiveRateThrottle,)
    inventory_write = True

    def post(self, request):
        serializer = StockMovementCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        allowed_batch = scope_inventory_queryset(
            request.user, InventoryBatch.objects.all()
        ).filter(pk=data["batchId"])
        batch = get_object_or_404(allowed_batch)
        provenance = get_object_or_404(ProvenanceRecord, pk=data["provenanceId"])
        source = None
        if data.get("sourceId"):
            from apps.provenance.models import DataSource

            source = get_object_or_404(DataSource, pk=data["sourceId"])
        movement, created = record_stock_movement(
            batch_id=batch.pk, movement_type=data["movementType"], quantity=data["quantity"],
            provenance=provenance, actor=request.user, source=source, occurred_at=data.get("occurredAt"),
            reason=data.get("reason", ""), reference_type=data.get("referenceType", ""),
            reference_id=data.get("referenceId"), idempotency_key=data.get("idempotencyKey"),
            adjustment_direction=data.get("direction"), request_id=getattr(request, "request_id", ""),
        )
        output = StockMovementSerializer(movement, context={"request": request})
        return Response(output.data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


@extend_schema(request=FefoIssueCreateSerializer, responses={201: StockMovementSerializer(many=True)})
class FefoIssueView(APIView):
    """Atomically issue across eligible lots in FEFO order."""

    permission_classes = (InventoryScopePermission,)
    throttle_classes = (SensitiveRateThrottle,)
    inventory_write = True

    def post(self, request):
        serializer = FefoIssueCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        facility_id = data["facilityId"]
        commodity_id = data["commodityId"]
        scoped_batch = scope_inventory_queryset(request.user, InventoryBatch.objects.all()).filter(
            facility_id=facility_id, commodity_id=commodity_id,
        ).first()
        if scoped_batch is None:
            raise StockInputError("No authorized inventory exists for this facility and commodity.")
        provenance = get_object_or_404(ProvenanceRecord, pk=data["provenanceId"])
        source = None
        if data.get("sourceId"):
            from apps.provenance.models import DataSource

            source = get_object_or_404(DataSource, pk=data["sourceId"])
        movements, created = issue_fefo_stock(
            facility_id=facility_id, commodity_id=commodity_id, quantity=data["quantity"],
            provenance=provenance, actor=request.user, source=source, occurred_at=data.get("occurredAt"),
            reason=data.get("reason", ""), idempotency_key=data.get("idempotencyKey"),
        )
        output = StockMovementSerializer(movements, many=True, context={"request": request})
        return Response(output.data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class ExpiryRiskView(APIView):
    permission_classes = (InventoryScopePermission,)

    @extend_schema(parameters=INVENTORY_FILTER_PARAMETERS, responses=PaginatedExpiryRiskSerializer)
    def get(self, request):
        queryset, _ = filtered_batches(request.query_params, user=request.user)
        results = expiry_risk_assessments(
            queryset, expiry_window_days=request.query_params.get("expiryPeriodDays"),
        )
        paginator = ApiPagination()
        page = paginator.paginate_queryset(results, request, view=self)
        payload = paginator.get_paginated_response(page).data
        payload["asOf"] = timezone.now()
        return Response(payload)


class StockStatusView(BatchListView):
    """Current derived status for batches in the requested scope."""


class FacilityBatchDetailView(BatchDetailView):
    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return InventoryBatch.objects.none()
        queryset, _ = filtered_batches(self.request.query_params, user=self.request.user)
        return queryset.filter(facility_id=self.kwargs["facility_id"])
