from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

import pytest
from django.db import close_old_connections, connections
from django.test import TransactionTestCase

from apps.inventory.models import StockMovement
from apps.inventory.services import record_stock_movement
from common.exceptions import StockConflict
from tests.inventory_factories import make_inventory


class InventoryConcurrencyTests(TransactionTestCase):
    reset_sequences = False

    def test_concurrent_issues_cannot_oversell_available_stock(self):
        fixture = make_inventory(on_hand="10")
        barrier = Barrier(2)

        def issue_stock():
            close_old_connections()
            barrier.wait(timeout=5)
            try:
                record_stock_movement(
                    batch_id=fixture["batch"].pk,
                    movement_type="ISSUE",
                    quantity=Decimal("6"),
                    provenance=fixture["provenance"],
                    source=fixture["source"],
                )
                return "created"
            except StockConflict:
                return "conflict"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: issue_stock(), range(2)))

        fixture["batch"].refresh_from_db()
        self.assertCountEqual(results, ["created", "conflict"])
        self.assertEqual(fixture["batch"].on_hand_quantity, Decimal("4"))
        self.assertEqual(StockMovement.objects.filter(batch=fixture["batch"], movement_type="ISSUE").count(), 1)
