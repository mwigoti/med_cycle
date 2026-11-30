from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from common.throttles import SensitiveRateThrottle
from .models import FacilityAssignment, Membership, Organization, RoleGrant
from apps.audit.services import record_audit


class UserSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = get_user_model()
        fields = ("id", "username", "is_active", "date_joined")


def _active_grants(user):
    now = timezone.now()
    return RoleGrant.objects.filter(membership__user=user, membership__is_active=True,
        membership__organization__is_active=True, membership__starts_at__lte=now,
        starts_at__lte=now).filter(Q(membership__ends_at__isnull=True) | Q(membership__ends_at__gte=now),
                                   Q(ends_at__isnull=True) | Q(ends_at__gte=now))


def _manager_scope(actor):
    grants = list(_active_grants(actor).select_related("country", "administrative_area"))
    if actor.is_superuser or any(row.role == RoleGrant.Role.PLATFORM_ADMIN for row in grants):
        return "platform", grants
    national = [row for row in grants if row.role in (RoleGrant.Role.NATIONAL_HEALTH_ADMIN,
                                                       RoleGrant.Role.COUNTRY_ADMIN)]
    if national:
        return "national", national
    county = [row for row in grants if row.role == RoleGrant.Role.COUNTY_STATE_HEALTH_OFFICER]
    if county:
        return "county", county
    raise PermissionDenied("User management requires an administrator role.")


class UserListView(APIView):
    permission_classes = (IsAuthenticated,)
    throttle_classes = (SensitiveRateThrottle,)

    @extend_schema(responses={200: UserSummarySerializer(many=True)})
    def get(self, request):
        kind, grants = _manager_scope(request.user)
        users = get_user_model().objects.filter(memberships__is_active=True).distinct()
        if kind != "platform":
            country_ids = [grant.country_id for grant in grants]
            users = users.filter(memberships__role_grants__country_id__in=country_ids)
            if kind == "county":
                users = users.filter(memberships__role_grants__administrative_area_id__in=
                                     [grant.administrative_area_id for grant in grants])
        return Response(UserSummarySerializer(users.order_by("username"), many=True).data)


class RoleGrantCreateSerializer(serializers.Serializer):
    userId = serializers.UUIDField()
    organizationId = serializers.UUIDField()
    role = serializers.ChoiceField(choices=RoleGrant.Role.choices)
    countryCode = serializers.CharField(max_length=2, required=False, allow_blank=True)
    administrativeAreaId = serializers.UUIDField(required=False, allow_null=True)
    reason = serializers.CharField(max_length=500)


class FacilityAssignmentCreateSerializer(serializers.Serializer):
    membershipId = serializers.UUIDField()
    facilityId = serializers.UUIDField()
    role = serializers.ChoiceField(choices=(RoleGrant.Role.FACILITY_MANAGER,
                                            RoleGrant.Role.SUPPLY_CHAIN_OFFICER))
    startsAt = serializers.DateTimeField(required=False)
    endsAt = serializers.DateTimeField(required=False, allow_null=True)
    reason = serializers.CharField(max_length=500)


class RoleGrantListCreateView(APIView):
    permission_classes = (IsAuthenticated,)
    throttle_classes = (SensitiveRateThrottle,)

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        kind, grants = _manager_scope(request.user)
        qs = RoleGrant.objects.select_related("membership__user", "country", "administrative_area")
        if kind != "platform":
            qs = qs.filter(country_id__in=[g.country_id for g in grants])
        if kind == "county":
            qs = qs.filter(administrative_area_id__in=[g.administrative_area_id for g in grants])
        rows = [{"id": str(g.pk), "userId": str(g.membership.user_id), "username": g.membership.user.username,
                 "role": g.role, "countryCode": g.country.code if g.country_id else None,
                 "administrativeAreaId": str(g.administrative_area_id) if g.administrative_area_id else None,
                 "startsAt": g.starts_at, "endsAt": g.ends_at} for g in qs.order_by("membership__user__username")]
        return Response(rows)

    @extend_schema(request=RoleGrantCreateSerializer, responses={201: OpenApiTypes.OBJECT})
    @transaction.atomic
    def post(self, request):
        kind, grants = _manager_scope(request.user)
        serializer = RoleGrantCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        role = data["role"]
        if kind == "county" and role not in {RoleGrant.Role.FACILITY_MANAGER, RoleGrant.Role.SUPPLY_CHAIN_OFFICER,
                                             RoleGrant.Role.READ_ONLY_OBSERVER, RoleGrant.Role.VIEWER}:
            raise PermissionDenied("County/state administrators cannot grant this role.")
        if kind == "national" and role in {RoleGrant.Role.PLATFORM_ADMIN, RoleGrant.Role.NATIONAL_HEALTH_ADMIN,
                                             RoleGrant.Role.COUNTRY_ADMIN}:
            raise PermissionDenied("National administrators cannot grant platform or national administrator roles.")
        country = None
        if role != RoleGrant.Role.PLATFORM_ADMIN:
            from apps.geography.models import Country, AdministrativeArea
            try:
                country = Country.objects.get(code=data.get("countryCode", "").upper(), is_active=True)
            except Country.DoesNotExist:
                raise serializers.ValidationError({"countryCode": "A valid active country is required."})
            if kind != "platform" and country.pk not in {g.country_id for g in grants}:
                raise PermissionDenied("Country is outside your administrative scope.")
        area = None
        if data.get("administrativeAreaId"):
            from apps.geography.models import AdministrativeArea
            area = AdministrativeArea.objects.filter(pk=data["administrativeAreaId"], country=country).first()
            if area is None:
                raise serializers.ValidationError({"administrativeAreaId": "Area must belong to the selected country."})
            if kind == "county" and area.pk not in {g.administrative_area_id for g in grants}:
                raise PermissionDenied("Area is outside your administrative scope.")
        user = get_user_model().objects.filter(pk=data["userId"]).first()
        organization = Organization.objects.filter(pk=data["organizationId"], is_active=True).first()
        if not user or not organization:
            raise serializers.ValidationError("User and active organization must exist.")
        membership, _ = Membership.objects.get_or_create(user=user, organization=organization)
        grant = RoleGrant(membership=membership, role=role, country=country, administrative_area=area)
        try:
            grant.full_clean()
            grant.save()
        except ValidationError as exc:
            raise serializers.ValidationError(exc.message_dict if hasattr(exc, "message_dict") else exc.messages)
        record_audit(action="ROLE_GRANT_CREATED", entity=grant, actor=request.user,
                     request_id=getattr(request, "request_id", ""),
                     reason=data["reason"],
                     after={"role": grant.role, "country": country.code if country else None,
                            "administrativeAreaId": str(area.pk) if area else None})
        return Response({"id": str(grant.pk), "role": grant.role, "countryCode": country.code if country else None,
                         "administrativeAreaId": str(area.pk) if area else None}, status=status.HTTP_201_CREATED)



class RoleGrantRevokeView(APIView):
    permission_classes = (IsAuthenticated,)
    throttle_classes = (SensitiveRateThrottle,)

    @extend_schema(request=OpenApiTypes.OBJECT, responses={204: None})
    def delete(self, request, pk):
        kind, grants = _manager_scope(request.user)
        reason = serializers.CharField(max_length=500).run_validation(request.data.get("reason"))
        qs = RoleGrant.objects.select_related("country", "administrative_area", "membership__user")
        if kind != "platform":
            qs = qs.filter(country_id__in=[grant.country_id for grant in grants])
        if kind == "county":
            qs = qs.filter(administrative_area_id__in=[grant.administrative_area_id for grant in grants],
                           role__in=(RoleGrant.Role.FACILITY_MANAGER, RoleGrant.Role.SUPPLY_CHAIN_OFFICER,
                                     RoleGrant.Role.READ_ONLY_OBSERVER, RoleGrant.Role.VIEWER))
        grant = qs.filter(pk=pk).first()
        if grant is None or (kind == "national" and grant.role in {
            RoleGrant.Role.PLATFORM_ADMIN, RoleGrant.Role.NATIONAL_HEALTH_ADMIN, RoleGrant.Role.COUNTRY_ADMIN
        }):
            raise PermissionDenied("Role grant is outside your authority.")
        before = {"userId": str(grant.membership.user_id), "role": grant.role,
                  "countryId": str(grant.country_id) if grant.country_id else None,
                  "administrativeAreaId": str(grant.administrative_area_id)
                  if grant.administrative_area_id else None}
        record_audit(action="ROLE_GRANT_REVOKED", entity=grant, actor=request.user,
                     request_id=getattr(request, "request_id", ""), before=before, reason=reason)
        grant.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class FacilityAssignmentCreateView(APIView):
    permission_classes = (IsAuthenticated,)
    throttle_classes = (SensitiveRateThrottle,)

    @extend_schema(request=FacilityAssignmentCreateSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request):
        kind, grants = _manager_scope(request.user)
        data_serializer = FacilityAssignmentCreateSerializer(data=request.data)
        data_serializer.is_valid(raise_exception=True)
        data = data_serializer.validated_data
        if kind == "county" and data["role"] not in (RoleGrant.Role.FACILITY_MANAGER,
                                                        RoleGrant.Role.SUPPLY_CHAIN_OFFICER):
            raise PermissionDenied("County/state administrators may only assign facility operational roles.")
        from apps.facilities.models import Facility
        try:
            membership = Membership.objects.get(pk=data["membershipId"], is_active=True)
            facility = Facility.objects.get(pk=data["facilityId"])
            assignment = FacilityAssignment(membership=membership, facility=facility,
                role=data["role"], starts_at=data.get("startsAt") or timezone.now(), ends_at=data.get("endsAt"))
            if kind != "platform" and facility.country_id not in {g.country_id for g in grants}:
                raise PermissionDenied("Facility is outside your administrative scope.")
            if kind == "county" and facility.administrative_area_id not in {g.administrative_area_id for g in grants}:
                raise PermissionDenied("Facility is outside your administrative area.")
            assignment.full_clean()
            assignment.save()
        except (Membership.DoesNotExist, Facility.DoesNotExist):
            raise serializers.ValidationError("Membership and facility must exist.")
        except ValidationError as exc:
            raise serializers.ValidationError(exc.message_dict if hasattr(exc, "message_dict") else exc.messages)
        record_audit(action="FACILITY_ASSIGNMENT_CREATED", entity=assignment, actor=request.user,
                     request_id=getattr(request, "request_id", ""),
                     reason=data["reason"],
                     after={"facilityId": str(facility.pk), "role": assignment.role})
        return Response({"id": str(assignment.pk), "facilityId": str(facility.pk), "role": assignment.role},
                        status=status.HTTP_201_CREATED)


class FacilityAssignmentRevokeView(APIView):
    permission_classes = (IsAuthenticated,)
    throttle_classes = (SensitiveRateThrottle,)

    @extend_schema(request=OpenApiTypes.OBJECT, responses={204: None})
    def delete(self, request, pk):
        kind, grants = _manager_scope(request.user)
        reason = serializers.CharField(max_length=500).run_validation(request.data.get("reason"))
        qs = FacilityAssignment.objects.select_related("facility", "membership")
        if kind != "platform":
            qs = qs.filter(facility__country_id__in=[g.country_id for g in grants])
        if kind == "county":
            qs = qs.filter(facility__administrative_area_id__in=[g.administrative_area_id for g in grants])
        assignment = qs.filter(pk=pk).first()
        if assignment is None:
            raise PermissionDenied("Facility assignment is outside your authority.")
        record_audit(action="FACILITY_ASSIGNMENT_REVOKED", entity=assignment, actor=request.user,
                     request_id=getattr(request, "request_id", ""),
                     before={"facilityId": str(assignment.facility_id), "role": assignment.role}, reason=reason)
        assignment.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
