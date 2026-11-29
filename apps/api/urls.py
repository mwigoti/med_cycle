from django.urls import path
from rest_framework_simplejwt.views import TokenBlacklistView, TokenObtainPairView, TokenRefreshView

from apps.inventory.api import (
    BatchDetailView,
    BatchListView,
    CommodityListView,
    ExpiryRiskView,
    FefoIssueView,
    FacilityBatchDetailView,
    FacilityInventoryView,
    InventoryByCommodityAreaView,
    InventoryMovementsView,
    InventorySummaryView,
    StockMovementCreateView,
    StockStatusView,
)
from apps.surveillance.api import (
    DiseaseListView,
    DiseaseSignalListView,
    DiseaseTrendView,
    GeographicDiseaseSummaryView,
    ReportingCoverageView,
    VerificationStatusView,
)
from apps.capacity.api import (
    FacilityCapacityListView,
    FacilityCapacitySummaryView,
    FacilityReadinessView,
    FacilityServiceCapabilityListView,
    StorageCapacityListView,
)
from apps.forecasting.api import ForecastRunCreateView, ForecastRunDetailView, DemandForecastListView
from apps.prioritisation.api import (PriorityMapView, PriorityRankingsView, PriorityRunCreateView,
                                     PriorityRunDetailView, PriorityScoresView)
from apps.optimisation.api import (OptimisationRunCreateView, OptimisationRunDetailView,
                                   RecommendationCompareView, RecommendationDetailView,
                                   RecommendationListView)
from .views import api_root, current_user

app_name = "api"

urlpatterns = [
    path("", api_root, name="api-root"),
    path("auth/me/", current_user, name="current-user"),
    path("auth/token/", TokenObtainPairView.as_view(), name="token-obtain-pair"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("auth/token/blacklist/", TokenBlacklistView.as_view(), name="token-blacklist"),
    path("commodities/", CommodityListView.as_view(), name="commodity-list"),
    path("facilities/<uuid:facility_id>/inventory/", FacilityInventoryView.as_view(), name="facility-inventory"),
    path("facilities/<uuid:facility_id>/inventory/<uuid:pk>/", FacilityBatchDetailView.as_view(),
         name="facility-inventory-detail"),
    path("inventory/batches/", BatchListView.as_view(), name="inventory-batch-list"),
    path("inventory/batches/<uuid:pk>/", BatchDetailView.as_view(), name="inventory-batch-detail"),
    path("inventory/summary/", InventorySummaryView.as_view(), name="inventory-summary"),
    path("inventory/movements/", InventoryMovementsView.as_view(), name="inventory-movement-list"),
    path("inventory/movements/record/", StockMovementCreateView.as_view(), name="inventory-movement-create"),
    path("inventory/fefo-issues/", FefoIssueView.as_view(), name="inventory-fefo-issue"),
    path("inventory/expiry-risk/", ExpiryRiskView.as_view(), name="inventory-expiry-risk"),
    path("inventory/stock-status/", StockStatusView.as_view(), name="inventory-stock-status"),
    path("inventory/by-commodity-area/", InventoryByCommodityAreaView.as_view(),
         name="inventory-by-commodity-area"),
    path("surveillance/diseases/", DiseaseListView.as_view(), name="surveillance-disease-list"),
    path("surveillance/signals/", DiseaseSignalListView.as_view(), name="surveillance-signal-list"),
    path("surveillance/diseases/<uuid:disease_id>/trends/", DiseaseTrendView.as_view(),
         name="surveillance-disease-trends"),
    path("surveillance/geographic-summary/", GeographicDiseaseSummaryView.as_view(),
         name="surveillance-geographic-summary"),
    path("surveillance/reporting-coverage/", ReportingCoverageView.as_view(),
         name="surveillance-reporting-coverage"),
    path("surveillance/verification-status/", VerificationStatusView.as_view(),
         name="surveillance-verification-status"),
    path("facilities/capacity/summary/", FacilityCapacitySummaryView.as_view(), name="facility-capacity-summary"),
    path("facilities/capacity/", FacilityCapacityListView.as_view(), name="facility-capacity-list"),
    path("facilities/readiness/", FacilityReadinessView.as_view(), name="facility-readiness"),
    path("facilities/storage-capacity/", StorageCapacityListView.as_view(), name="facility-storage-capacity"),
    path("facilities/service-capabilities/", FacilityServiceCapabilityListView.as_view(),
         name="facility-service-capabilities"),
    path("forecasting/runs/", ForecastRunCreateView.as_view(), name="forecast-run-create"),
    path("forecasting/runs/<uuid:pk>/", ForecastRunDetailView.as_view(), name="forecast-run-detail"),
    path("forecasting/demand/", DemandForecastListView.as_view(), name="forecast-demand-list"),
    path("prioritisation/runs/", PriorityRunCreateView.as_view(), name="priority-run-create"),
    path("prioritisation/runs/<uuid:pk>/", PriorityRunDetailView.as_view(), name="priority-run-detail"),
    path("prioritisation/scores/", PriorityScoresView.as_view(), name="priority-scores"),
    path("prioritisation/rankings/", PriorityRankingsView.as_view(), name="priority-rankings"),
    path("prioritisation/map/", PriorityMapView.as_view(), name="priority-map"),
    path("optimisation/runs/", OptimisationRunCreateView.as_view(), name="optimisation-run-create"),
    path("optimisation/runs/<uuid:pk>/", OptimisationRunDetailView.as_view(), name="optimisation-run-detail"),
    path("optimisation/recommendations/", RecommendationListView.as_view(), name="recommendation-list"),
    path("optimisation/recommendations/<uuid:pk>/", RecommendationDetailView.as_view(), name="recommendation-detail"),
    path("optimisation/recommendations/<uuid:pk>/compare/", RecommendationCompareView.as_view(),
         name="recommendation-compare"),
]
