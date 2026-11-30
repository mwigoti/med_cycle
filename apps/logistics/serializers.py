import json

from django.contrib.gis.geos import GEOSGeometry
from django.contrib.gis.geos.error import GEOSException
from rest_framework import serializers
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field

from apps.geography.models import AdministrativeArea, Country
from apps.provenance.models import ProvenanceRecord

from .models import (ApprovalRecord, RoadDisruption, RouteAssessment, RouteSegment, TransferEvent,
                     TransferItem, TransferOrder, TransportRoute)


class RouteAssessmentCreateSerializer(serializers.Serializer):
    originFacilityId = serializers.UUIDField()
    destinationFacilityId = serializers.UUIDField()
    profile = serializers.RegexField(r"^[A-Za-z0-9_-]{1,40}$", required=False)
    alternatives = serializers.IntegerField(min_value=0, max_value=5, default=2)
    allowApproximation = serializers.BooleanField(default=False)


class RouteSegmentSerializer(serializers.ModelSerializer):
    geometry = serializers.SerializerMethodField()

    class Meta:
        model = RouteSegment
        fields = ("id", "sequence", "geometry", "distance_m", "duration_seconds", "road_class", "name", "metadata")

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_geometry(self, obj) -> dict:
        return json.loads(obj.geometry.geojson)


class TransportRouteSerializer(serializers.ModelSerializer):
    geometry = serializers.SerializerMethodField()
    isApproximate = serializers.BooleanField(source="is_approximate", read_only=True)
    travelTimeMethod = serializers.SerializerMethodField()
    provenanceId = serializers.UUIDField(source="provenance_id", allow_null=True, read_only=True)
    segments = RouteSegmentSerializer(many=True, read_only=True)

    class Meta:
        model = TransportRoute
        fields = ("id", "assessment_id", "rank", "profile", "transport_mode", "geometry", "distance_km",
                  "estimated_travel_time_minutes", "method", "isApproximate", "travelTimeMethod", "provenanceId",
                  "accessibility", "is_selected", "network_weight", "assessment_metadata", "assessed_at", "segments")

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_geometry(self, obj) -> dict | None:
        return json.loads(obj.geometry.geojson) if obj.geometry else None

    def get_travelTimeMethod(self, obj) -> str:
        return "OSRM_ROUTED" if obj.estimated_travel_time_minutes is not None else "UNAVAILABLE"


class RouteAssessmentSerializer(serializers.ModelSerializer):
    countryCode = serializers.CharField(source="country.code", read_only=True)
    originFacilityId = serializers.UUIDField(source="origin_id", read_only=True)
    destinationFacilityId = serializers.UUIDField(source="destination_id", read_only=True)
    selectedRoute = serializers.UUIDField(source="selected_route_id", allow_null=True, read_only=True)
    isolationRisk = serializers.CharField(source="isolation_risk", read_only=True)
    taskId = serializers.CharField(source="task_id", read_only=True)
    alternativeRoutes = serializers.SerializerMethodField()

    class Meta:
        model = RouteAssessment
        fields = ("id", "countryCode", "originFacilityId", "destinationFacilityId", "status", "method", "profile",
                  "alternative_count", "allow_straight_line_approximation", "selectedRoute", "isolationRisk", "taskId", "provider_version",
                  "warnings", "error_code", "error_message", "started_at", "completed_at", "alternativeRoutes",
                  "created_at")

    def get_alternativeRoutes(self, obj) -> list[dict]:
        return TransportRouteSerializer(obj.routes.prefetch_related("segments").order_by("rank"), many=True).data


class RoadDisruptionCreateSerializer(serializers.Serializer):
    countryCode = serializers.CharField(min_length=2, max_length=2)
    administrativeAreaId = serializers.UUIDField(required=False, allow_null=True)
    kind = serializers.ChoiceField(choices=RoadDisruption.Kind.choices)
    geometry = serializers.JSONField()
    title = serializers.CharField(max_length=180)
    description = serializers.CharField(required=False, allow_blank=True)
    startsAt = serializers.DateTimeField()
    endsAt = serializers.DateTimeField(required=False, allow_null=True)
    sourceReference = serializers.CharField(required=False, allow_blank=True, max_length=180)
    provenanceId = serializers.UUIDField()

    def validate(self, attrs):
        country = Country.objects.filter(code=attrs["countryCode"].upper(), is_active=True).first()
        if country is None:
            raise serializers.ValidationError({"countryCode": "Unknown active country."})
        attrs["country"] = country
        area_id = attrs.pop("administrativeAreaId", None)
        if area_id:
            area = AdministrativeArea.objects.filter(pk=area_id, country=country).first()
            if not area:
                raise serializers.ValidationError({"administrativeAreaId": "Area must belong to the country."})
        else:
            area = None
        attrs["administrative_area"] = area
        if attrs.get("endsAt") and attrs["endsAt"] < attrs["startsAt"]:
            raise serializers.ValidationError({"endsAt": "Disruption end must not precede its start."})
        try:
            geometry = GEOSGeometry(json.dumps(attrs["geometry"]), srid=4326)
            if geometry.empty or not geometry.valid:
                raise ValueError("Geometry must be non-empty and valid.")
            if geometry.geom_type not in {"Point", "LineString", "Polygon", "MultiPoint", "MultiLineString",
                                          "MultiPolygon", "GeometryCollection"}:
                raise ValueError("Unsupported geometry type.")
        except (ValueError, TypeError, json.JSONDecodeError, GEOSException) as exc:
            raise serializers.ValidationError({"geometry": str(exc)}) from exc
        attrs["geometry"] = geometry
        provenance = ProvenanceRecord.objects.filter(pk=attrs["provenanceId"]).first()
        if provenance is None:
            raise serializers.ValidationError({"provenanceId": "Unknown provenance record."})
        attrs["provenance"] = provenance
        attrs.pop("provenanceId", None)
        return attrs


class RoadDisruptionSerializer(serializers.ModelSerializer):
    countryCode = serializers.CharField(source="country.code", read_only=True)
    administrativeAreaId = serializers.UUIDField(source="administrative_area_id", allow_null=True, read_only=True)
    geometry = serializers.SerializerMethodField()
    isHazardExposure = serializers.BooleanField(source="is_hazard_exposure", read_only=True)
    isConfirmedDisruption = serializers.BooleanField(source="is_confirmed_disruption", read_only=True)
    provenanceId = serializers.UUIDField(source="provenance_id", read_only=True)

    class Meta:
        model = RoadDisruption
        fields = ("id", "countryCode", "administrativeAreaId", "kind", "verification", "geometry", "title",
                  "description", "starts_at", "ends_at", "reported_at", "source_reference", "provenanceId",
                  "is_active", "isHazardExposure", "isConfirmedDisruption")

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_geometry(self, obj) -> dict:
        return json.loads(obj.geometry.geojson)


class TransferCreateSerializer(serializers.Serializer):
    recommendationId = serializers.UUIDField()
    idempotencyKey = serializers.UUIDField()
    routeId = serializers.UUIDField()


class ReviewSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=1200, allow_blank=False)


class DisruptionReviewSerializer(serializers.Serializer):
    verification = serializers.ChoiceField(choices=(RoadDisruption.Verification.CONFIRMED,
                                                     RoadDisruption.Verification.REJECTED))
    reason = serializers.CharField(max_length=1200, allow_blank=False)


class ReceiptSerializer(serializers.Serializer):
    receivedQuantity = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0)
    reason = serializers.CharField(max_length=1200, required=False, allow_blank=True)


class TransferItemSerializer(serializers.ModelSerializer):
    commodityCode = serializers.CharField(source="commodity.code", read_only=True)
    batchNumber = serializers.CharField(source="batch.lot_number", read_only=True)

    class Meta:
        model = TransferItem
        fields = ("id", "recommendation_id", "batch_id", "batchNumber", "commodity_id", "commodityCode",
                  "requested_quantity", "approved_quantity", "dispatched_quantity", "received_quantity",
                  "discrepancy_quantity", "unit")


class TransferOrderSerializer(serializers.ModelSerializer):
    countryCode = serializers.CharField(source="country.code", read_only=True)
    originFacilityId = serializers.UUIDField(source="origin_id", read_only=True)
    originFacilityName = serializers.CharField(source="origin.name", read_only=True)
    destinationFacilityId = serializers.UUIDField(source="destination_id", read_only=True)
    destinationFacilityName = serializers.CharField(source="destination.name", read_only=True)
    recommendationId = serializers.UUIDField(source="recommendation_id", read_only=True)
    routeId = serializers.UUIDField(source="route_id", allow_null=True, read_only=True)
    createdById = serializers.UUIDField(source="created_by_id", read_only=True)
    items = TransferItemSerializer(many=True, read_only=True)

    class Meta:
        model = TransferOrder
        fields = ("id", "countryCode", "recommendationId", "routeId", "originFacilityId", "originFacilityName",
                  "destinationFacilityId", "destinationFacilityName", "createdById", "status", "items",
                  "assumptions_snapshot", "approved_at", "dispatched_at", "received_at", "cancelled_at",
                  "created_at", "updated_at")


class ApprovalRecordSerializer(serializers.ModelSerializer):
    actorId = serializers.UUIDField(source="actor_id", read_only=True)

    class Meta:
        model = ApprovalRecord
        fields = ("id", "decision", "actorId", "reason", "reviewed_assumptions", "created_at")


class TransferEventSerializer(serializers.ModelSerializer):
    actorId = serializers.UUIDField(source="actor_id", allow_null=True, read_only=True)

    class Meta:
        model = TransferEvent
        fields = ("id", "actorId", "event_type", "from_status", "to_status", "reason", "metadata", "request_id",
                  "created_at")


class TransferTimelineSerializer(serializers.Serializer):
    transferId = serializers.UUIDField()
    events = TransferEventSerializer(many=True)
    approvals = ApprovalRecordSerializer(many=True)
