from dataclasses import asdict, dataclass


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


ADAPTERS = {"kenya": KenyaAdapter, "nigeria": NigeriaAdapter}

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


def get_adapter(country_code):
    key = country_code.lower()
    if key not in ADAPTERS:
        raise AdapterError(f"No country adapter is configured for {country_code}.")
    return ADAPTERS[key]()


def source_catalog(country_code=None):
    items = SOURCE_CATALOG
    if country_code:
        items = tuple(spec for spec in items if spec.country_code == country_code.upper())
    return [asdict(item) for item in items]
