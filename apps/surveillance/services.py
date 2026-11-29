from django.db.models import Avg, Count, Sum

from .models import DiseaseSignal


OBSERVED_SIGNAL_CLASSES = (
    DiseaseSignal.Classification.REPORTED,
    DiseaseSignal.Classification.VERIFIED,
    DiseaseSignal.Classification.UNDER_REVIEW,
)


def disease_trends(queryset):
    """Aggregate reported signals without converting missing case counts to zero."""
    rows = queryset.exclude(classification__in=(DiseaseSignal.Classification.REJECTED,
                                                DiseaseSignal.Classification.MODELLED_RISK))
    records = list(rows.values(
        "reporting_period_id", "reporting_period__label", "reporting_period__period_type",
        "reporting_period__start_date", "reporting_period__end_date",
    ).annotate(
        signal_count=Count("id"),
        cases_reported=Sum("cases_reported"),
        cases_confirmed=Sum("cases_confirmed"),
        hospitalisations=Sum("hospitalisations"),
        deaths=Sum("deaths"),
        mean_confidence=Avg("confidence"),
    ).order_by("reporting_period__start_date"))
    return [{
        "reportingPeriodId": str(row["reporting_period_id"]),
        "label": row["reporting_period__label"],
        "periodType": row["reporting_period__period_type"],
        "startDate": row["reporting_period__start_date"],
        "endDate": row["reporting_period__end_date"],
        "signalCount": row["signal_count"],
        "casesReported": row["cases_reported"],
        "casesConfirmed": row["cases_confirmed"],
        "hospitalisations": row["hospitalisations"],
        "deaths": row["deaths"],
        "meanConfidence": row["mean_confidence"],
    } for row in records]


def geographic_disease_summary(queryset):
    """Summarize observations by mapped area; national-level null areas remain distinct."""
    records = list(queryset.exclude(classification__in=(DiseaseSignal.Classification.REJECTED,
                                                     DiseaseSignal.Classification.MODELLED_RISK)).values(
        "country__code", "administrative_area_id", "administrative_area__name", "disease_id", "disease__code",
        "disease__name", "reporting_period_id", "reporting_period__start_date", "reporting_period__end_date",
    ).annotate(
        signal_count=Count("id"),
        cases_reported=Sum("cases_reported"),
        cases_confirmed=Sum("cases_confirmed"),
        hospitalisations=Sum("hospitalisations"),
        deaths=Sum("deaths"),
    ).order_by("country__code", "administrative_area__name", "disease__name"))
    return [{
        "countryCode": row["country__code"],
        "administrativeAreaId": str(row["administrative_area_id"]) if row["administrative_area_id"] else None,
        "administrativeAreaName": row["administrative_area__name"],
        "diseaseId": str(row["disease_id"]),
        "diseaseCode": row["disease__code"],
        "diseaseName": row["disease__name"],
        "reportingPeriodId": str(row["reporting_period_id"]),
        "periodStartDate": row["reporting_period__start_date"],
        "periodEndDate": row["reporting_period__end_date"],
        "signalCount": row["signal_count"],
        "casesReported": row["cases_reported"],
        "casesConfirmed": row["cases_confirmed"],
        "hospitalisations": row["hospitalisations"],
        "deaths": row["deaths"],
    } for row in records]


def reporting_coverage(queryset):
    """Count reporting areas against the mapped-area denominator at each level."""
    reports = queryset.exclude(classification__in=(DiseaseSignal.Classification.REJECTED,
                                                    DiseaseSignal.Classification.MODELLED_RISK))
    area_groups = reports.filter(administrative_area__isnull=False).values(
        "country__code", "reporting_period_id", "reporting_period__start_date",
        "administrative_area__level_code",
    ).annotate(reporting_areas=Count("administrative_area_id", distinct=True))
    from apps.geography.models import AdministrativeArea

    result = []
    for row in area_groups:
        denominator = AdministrativeArea.objects.filter(
            country__code=row["country__code"], level_code=row["administrative_area__level_code"]
        ).count()
        result.append({
            "countryCode": row["country__code"],
            "reportingPeriodId": str(row["reporting_period_id"]),
            "periodStartDate": row["reporting_period__start_date"],
            "levelCode": row["administrative_area__level_code"],
            "reportingAreas": row["reporting_areas"],
            "mappedAreas": denominator,
            "coveragePercent": (row["reporting_areas"] * 100 / denominator) if denominator else None,
        })
    return result


def verification_summary(queryset):
    records = list(queryset.values("country__code", "verification_status", "classification").annotate(
        signal_count=Count("id"),
    ).order_by("country__code", "verification_status", "classification"))
    return [{"countryCode": row["country__code"], "verificationStatus": row["verification_status"],
             "classification": row["classification"], "signalCount": row["signal_count"]} for row in records]
