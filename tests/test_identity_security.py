import uuid

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.facilities.models import Facility
from apps.identity.models import FacilityAssignment, Membership, Organization, RoleGrant
from apps.inventory.models import InventoryBatch
from apps.provenance.models import ProvenanceRecord
from tests.inventory_factories import grant_inventory_access, make_inventory

pytestmark = pytest.mark.django_db


def _user(role, country, *, area=None):
    user = get_user_model().objects.create_user(username=f"security-{uuid.uuid4().hex[:10]}", password="valid-password")
    grant_inventory_access(user, country, role=role, administrative_area=area)
    client = APIClient()
    client.force_authenticate(user)
    return user, client


def test_country_admin_cannot_escalate_grant_to_platform_admin():
    case = make_inventory(lot=f"SEC-{uuid.uuid4().hex[:6]}")
    _, client = _user(RoleGrant.Role.COUNTRY_ADMIN, case["country"])
    target = get_user_model().objects.create_user(username=f"target-{uuid.uuid4().hex[:8]}")
    org = Organization.objects.get(name="Synthetic test organization")

    response = client.post(reverse("v1:identity-role-grants"), {
        "userId": str(target.pk), "organizationId": str(org.pk), "role": RoleGrant.Role.PLATFORM_ADMIN,
        "reason": "Attempted escalation test",
    }, format="json")

    assert response.status_code == 403
    assert not RoleGrant.objects.filter(membership__user=target, role=RoleGrant.Role.PLATFORM_ADMIN).exists()


def test_country_scope_cannot_read_inventory_from_another_country():
    kenya = make_inventory(country_code="KE", lot=f"KE-{uuid.uuid4().hex[:6]}")
    nigeria = make_inventory(country_code="NG", lot=f"NG-{uuid.uuid4().hex[:6]}")
    _, client = _user(RoleGrant.Role.READ_ONLY_OBSERVER, kenya["country"])

    response = client.get(reverse("v1:inventory-batch-list"))

    assert response.status_code == 200
    returned = {str(item["id"]) for item in response.data["results"]}
    assert str(kenya["batch"].pk) in returned
    assert str(nigeria["batch"].pk) not in returned


def test_facility_manager_is_limited_to_explicitly_assigned_facility():
    case = make_inventory(lot=f"FM-{uuid.uuid4().hex[:6]}")
    other_facility = Facility.objects.create(country=case["country"], administrative_area=case["area"],
        name=f"Other facility {uuid.uuid4().hex[:8]}")
    other_batch = InventoryBatch.objects.create(facility=other_facility, commodity=case["commodity"],
        lot_number=f"OTHER-{uuid.uuid4().hex[:6]}", quantity_received=10, on_hand_quantity=10,
        reserved_quantity=0, unit=case["commodity"].unit_of_measure, provenance=case["provenance"],
        source=case["source"])
    user, client = _user(RoleGrant.Role.FACILITY_MANAGER, case["country"])
    membership = user.memberships.get()
    assignment = FacilityAssignment(membership=membership, facility=case["facility"],
                                    role=RoleGrant.Role.FACILITY_MANAGER)
    assignment.full_clean()
    assignment.save()

    response = client.get(reverse("v1:inventory-batch-list"))
    detail = client.get(reverse("v1:inventory-batch-detail", args=[other_batch.pk]))

    assert response.status_code == 200
    returned = {str(item["id"]) for item in response.data["results"]}
    assert str(case["batch"].pk) in returned
    assert str(other_batch.pk) not in returned
    assert detail.status_code == 404


def test_observer_cannot_approve_transfers():
    case = make_inventory(lot=f"APP-{uuid.uuid4().hex[:6]}")
    _, client = _user(RoleGrant.Role.READ_ONLY_OBSERVER, case["country"])

    response = client.post(reverse("v1:transfer-approve", args=[uuid.uuid4()]),
                           {"reason": "Not authorised"}, format="json")

    assert response.status_code == 403


def test_audit_records_cannot_be_changed_or_deleted():
    event = AuditLog.objects.create(action="TEST", entity_type="test.record", entity_id="1")

    with pytest.raises(TypeError):
        event.save()
    with pytest.raises(TypeError):
        event.delete()
    with pytest.raises(TypeError):
        AuditLog.objects.filter(pk=event.pk).update(reason="rewrite")

