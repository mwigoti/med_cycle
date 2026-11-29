def facility_readiness(capacities, storage_by_facility=None, services_by_facility=None):
    """Produce readiness metadata while preserving unknown/null source values."""
    storage_by_facility = storage_by_facility or {}
    services_by_facility = services_by_facility or {}
    result = []
    for capacity in capacities:
        if capacity.bed_capacity is None or capacity.available_beds is None:
            status = "UNKNOWN"
            utilization = None
        else:
            status = "REPORTED"
            utilization = (capacity.occupied_beds / capacity.bed_capacity * 100
                           if capacity.occupied_beds is not None and capacity.bed_capacity else None)
        result.append({
            "facilityId": str(capacity.facility_id),
            "facilityName": capacity.facility.name,
            "countryCode": capacity.facility.country.code,
            "administrativeAreaId": str(capacity.facility.administrative_area_id)
            if capacity.facility.administrative_area_id else None,
            "reportingPeriodId": str(capacity.reporting_period_id),
            "readinessStatus": status,
            "bedCapacity": capacity.bed_capacity,
            "occupiedBeds": capacity.occupied_beds,
            "availableBeds": capacity.available_beds,
            "bedUtilizationPercent": utilization,
            "staffAvailableCount": capacity.staff_available_count,
            "criticalCareCapable": capacity.critical_care_capable,
            "laboratoryCapable": capacity.laboratory_capable,
            "coldChainCapacity": capacity.cold_chain_capacity,
            "coldChainUnit": capacity.cold_chain_unit,
            "storage": storage_by_facility.get((capacity.facility_id, capacity.reporting_period_id), []),
            "services": services_by_facility.get((capacity.facility_id, capacity.reporting_period_id), []),
            "lastUpdatedAt": capacity.last_updated_at,
        })
    return result
