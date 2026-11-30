from django.core.exceptions import ValidationError
from django.db import models

from common.models import UUIDTimestampedModel


class VerifiedWastePrevention(UUIDTimestampedModel):
    """Evidence-backed amount confirmed as saved from disposal after a received transfer."""
    transfer_item = models.OneToOneField("logistics.TransferItem", on_delete=models.PROTECT,
                                         related_name="waste_prevention_verification")
    quantity = models.DecimalField(max_digits=18, decimal_places=3)
    verified_at = models.DateTimeField()
    verification_method = models.CharField(max_length=120)
    evidence_reference = models.CharField(max_length=240)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ("verified_at",)

    def clean(self):
        if self.quantity <= 0:
            raise ValidationError({"quantity": "Verified quantity must be positive."})
        if self.transfer_item_id:
            item = self.transfer_item
            if item.order.status != "RECEIVED" or item.received_quantity is None:
                raise ValidationError({"transfer_item": "Waste prevention can be verified only for a received transfer."})
            if self.quantity > item.received_quantity:
                raise ValidationError({"quantity": "Verified quantity cannot exceed received quantity."})
        if not self.evidence_reference.strip():
            raise ValidationError({"evidence_reference": "A verification evidence reference is required."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)
