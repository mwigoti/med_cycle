from dataclasses import asdict, dataclass
import os


class AdapterError(ValueError):
    pass


@dataclass(frozen=True)
class SourceSpec:
    code: str
    name: str
    country_code: str
    dataset: str
    formats: tuple[str, ...]
    access: str
    credential_env: tuple[str, ...] = ()
    notes: str = ""


class BaseCountryAdapter:
    country_code = ""
    provider_aliases = {}

    def normalize_record(self, record):
        """Map source aliases into a common envelope without discarding original values."""
        normalized = dict(record)
        for canonical, aliases in self.provider_aliases.items():
            if canonical not in normalized:
                for alias in aliases:
                    if alias in record:
                        normalized[canonical] = record[alias]
                        break
        normalized["country_code"] = normalized.get("country_code") or self.country_code
        return normalized


class KenyaAdapter(BaseCountryAdapter):
    country_code = "KE"
    provider_aliases = {
        "external_id": ("facility_code", "mfl_code", "code"),
        "name": ("facility_name", "facility", "name_of_facility"),
        "administrative_area": ("county", "county_name", "admin_area"),
        "latitude": ("lat", "y"), "longitude": ("lon", "lng", "x"),
        "facility_type": ("type", "facility_level"),
    }


class NigeriaAdapter(BaseCountryAdapter):
    country_code = "NG"
    provider_aliases = {
        "external_id": ("facility_code", "nhfr_id", "code"),
        "name": ("facility_name", "facility", "name_of_facility"),
        "administrative_area": ("state", "state_name", "lga", "admin_area"),
        "latitude": ("lat", "y"), "longitude": ("lon", "lng", "x"),
        "facility_type": ("facility_level", "type"),
    }


class KenyaMFLAdapter(KenyaAdapter):
    """Normalizes authorised Master Health Facility Registry exports."""


class KenyaKHISAdapter(KenyaAdapter):
    """Normalizes authorised KHIS reporting exports; it never logs in or scrapes KHIS."""
    provider_aliases = {
        "country_code": ("countryCode",), "country": ("countryName",),
        "administrative_area": ("county", "countyName", "orgUnitName", "organisationUnit"),
        "reporting_period_start": ("periodStartDate", "startDate"),
        "reporting_period_end": ("periodEndDate", "endDate"),
    }


class KenyaBoundariesAdapter(KenyaAdapter):
    """Validates the CRS and geometry in supplied licensed boundary files."""


class KenyaWorldPopAdapter(KenyaAdapter):
    provider_aliases = {"population": ("population_count", "pop", "value"),
                        "administrative_area": ("county", "county_name", "area_name")}


class KenyaOSMAdapter(KenyaAdapter):
    provider_aliases = {"external_id": ("osm_id", "@id"), "name": ("name:en", "name"),
                        "latitude": ("lat",), "longitude": ("lon", "lng")}


class NigeriaNHFRAdapter(NigeriaAdapter):
    """Normalizes authorised Nigeria Health Facility Registry exports."""


class NigeriaNHMISAdapter(NigeriaAdapter):
    """Normalizes authorised NHMIS/DHIS2 exports only."""
    provider_aliases = {
        "country_code": ("countryCode",), "country": ("countryName",),
        "administrative_area": ("state", "stateName", "orgUnitName", "organisationUnit"),
        "reporting_period_start": ("periodStartDate", "startDate"),
        "reporting_period_end": ("periodEndDate", "endDate"),
    }


class NCDCSurveillanceAdapter(NigeriaAdapter):
    """Accepts only surveillance files supplied under an authorised release."""
    provider_aliases = {"reporting_period_start": ("start_date", "period_start"),
                        "reporting_period_end": ("end_date", "period_end")}


class NigeriaBoundariesAdapter(NigeriaAdapter):
    """Validates the CRS and geometry in supplied licensed boundary files."""


class NigeriaWorldPopAdapter(NigeriaAdapter):
    provider_aliases = {"population": ("population_count", "pop", "value"),
                        "administrative_area": ("state", "state_name", "area_name")}


class NigeriaOSMAdapter(NigeriaAdapter):
    provider_aliases = {"external_id": ("osm_id", "@id"), "name": ("name:en", "name"),
                        "latitude": ("lat",), "longitude": ("lon", "lng")}


ADAPTERS = {"kenya": KenyaAdapter, "nigeria": NigeriaAdapter, "ke": KenyaAdapter, "ng": NigeriaAdapter}

SOURCE_CATALOG = (
    SourceSpec("kenya_mfl", "Kenya Master Health Facility Registry", "KE", "facilities",
               ("CSV", "JSON", "GEOJSON", "GEOPACKAGE"), "authorised_export",
               ("KENYA_MFL_API_TOKEN",), "Use an authorised registry export or configured API access."),
    SourceSpec("kenya_khis", "KHIS health reporting export", "KE", "health_reporting",
               ("CSV", "JSON"), "authorised_export", ("KENYA_KHIS_USERNAME", "KENYA_KHIS_PASSWORD"),
               "No public API access is assumed; import exports obtained through an authorised account."),
    SourceSpec("kenya_boundaries", "Kenya public geographic boundaries", "KE", "administrative_boundaries",
               ("GEOJSON", "GEOPACKAGE"), "public_or_licensed", notes="Check the dataset licence and attribution."),
    SourceSpec("worldpop_ke", "WorldPop Kenya population data", "KE", "population", ("CSV", "GEOJSON", "GEOPACKAGE"),
               "public_or_licensed", notes="Use published downloads and preserve source version and licence."),
    SourceSpec("osm_ke", "OpenStreetMap Kenya extract", "KE", "roads_and_places", ("GEOJSON", "GEOPACKAGE"),
               "public_or_licensed", notes="Observe ODbL attribution and the provider's usage policy."),
    SourceSpec("nigeria_nhfr", "Nigeria Health Facility Registry", "NG", "facilities",
               ("CSV", "JSON", "GEOJSON", "GEOPACKAGE"), "authorised_export", ("NIGERIA_NHFR_API_TOKEN",),
               "Use an authorised registry export or configured API access."),
    SourceSpec("nigeria_nhmis", "NHMIS/DHIS2 reporting export", "NG", "health_reporting",
               ("CSV", "JSON"), "authorised_export", ("NIGERIA_DHIS2_BASE_URL", "NIGERIA_DHIS2_TOKEN"),
               "Requires authorised NHMIS/DHIS2 access; no public API access is assumed."),
    SourceSpec("ncdc_surveillance", "NCDC surveillance dataset", "NG", "surveillance",
               ("CSV", "JSON"), "access_to_be_confirmed", ("NCDC_DATA_TOKEN",),
               "Import only datasets explicitly authorised for this use."),
    SourceSpec("nigeria_boundaries", "Nigeria public geographic boundaries", "NG", "administrative_boundaries",
               ("GEOJSON", "GEOPACKAGE"), "public_or_licensed", notes="Check the dataset licence and attribution."),
    SourceSpec("worldpop_ng", "WorldPop Nigeria population data", "NG", "population", ("CSV", "GEOJSON", "GEOPACKAGE"),
               "public_or_licensed", notes="Use published downloads and preserve source version and licence."),
    SourceSpec("osm_ng", "OpenStreetMap Nigeria extract", "NG", "roads_and_places", ("GEOJSON", "GEOPACKAGE"),
               "public_or_licensed", notes="Observe ODbL attribution and the provider's usage policy."),
)
SOURCE_ADAPTERS = {
    "kenya_mfl": KenyaMFLAdapter, "kenya_khis": KenyaKHISAdapter,
    "kenya_boundaries": KenyaBoundariesAdapter, "worldpop_ke": KenyaWorldPopAdapter, "osm_ke": KenyaOSMAdapter,
    "nigeria_nhfr": NigeriaNHFRAdapter, "nigeria_nhmis": NigeriaNHMISAdapter,
    "ncdc_surveillance": NCDCSurveillanceAdapter, "nigeria_boundaries": NigeriaBoundariesAdapter,
    "worldpop_ng": NigeriaWorldPopAdapter, "osm_ng": NigeriaOSMAdapter,
}
ADAPTERS.update(SOURCE_ADAPTERS)


def get_adapter(country_code):
    key = country_code.lower()
    adapter_class = ADAPTERS.get(key)
    if not adapter_class:
        raise AdapterError(f"No country adapter is configured for {country_code}.")
    return adapter_class()


def register_adapter(code, adapter_class):
    """Register an optional provider adapter without changing domain apps."""
    if not isinstance(adapter_class, type) or not issubclass(adapter_class, BaseCountryAdapter):
        raise AdapterError("Adapter classes must derive from BaseCountryAdapter.")
    if not code or not str(code).strip():
        raise AdapterError("Adapter code must be non-empty.")
    ADAPTERS[str(code).lower()] = adapter_class


def source_catalog(country_code=None):
    items = SOURCE_CATALOG
    if country_code:
        items = tuple(spec for spec in items if spec.country_code == country_code.upper())
    return [asdict(item) for item in items]


def resolve_connection_config(config):
    """Resolve configured env var references at connector-use time; never store values in the database."""
    resolved = {}
    for key, value in config.items():
        if key.endswith(("_env", "_env_var")):
            env_name = str(value)
            resolved[key.rsplit("_env", 1)[0].rstrip("_")] = os.environ.get(env_name)
        elif isinstance(value, dict):
            resolved[key] = resolve_connection_config(value)
        else:
            resolved[key] = value
    return resolved
