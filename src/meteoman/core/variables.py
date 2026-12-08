"""Canonical column names (PLAN §1, D4). Units match EPW so writers do no conversion."""

DRY_BULB = "dry_bulb_c"  # °C, instantaneous at interval end
DEW_POINT = "dew_point_c"  # °C
REL_HUMIDITY = "rel_humidity_pct"  # %
PRESSURE = "station_pressure_pa"  # Pa, station level
WIND_SPEED = "wind_speed_ms"  # m/s
WIND_DIR = "wind_dir_deg"  # degrees from north, 0..360; calm = speed 0, dir 0
TOTAL_SKY = "total_sky_cover_tenths"  # 0..10
OPAQUE_SKY = "opaque_sky_cover_tenths"  # 0..10
PRECIP = "precip_mm"  # mm in the interval
GHI = "ghi_wh_m2"  # Wh/m² over the interval (= mean W/m²)
DNI = "dni_wh_m2"
DHI = "dhi_wh_m2"
HORIZ_IR = "horiz_ir_wh_m2"
ETR_HORIZ = "etr_horiz_wh_m2"
ETR_DNI = "etr_dni_wh_m2"
GH_ILLUM = "gh_illum_lux"
DN_ILLUM = "dn_illum_lux"
DH_ILLUM = "dh_illum_lux"
ZEN_LUM = "zenith_lum_cd_m2"
VISIBILITY = "visibility_km"
CEILING = "ceiling_height_m"
SNOW_DEPTH = "snow_depth_cm"
# derived
WET_BULB = "wet_bulb_c"
HUMIDITY_RATIO = "humidity_ratio"
ENTHALPY = "enthalpy_j_kg"

#: Every canonical column, in a stable order.
ALL_VARIABLES: tuple[str, ...] = (
    DRY_BULB,
    DEW_POINT,
    REL_HUMIDITY,
    PRESSURE,
    WIND_SPEED,
    WIND_DIR,
    TOTAL_SKY,
    OPAQUE_SKY,
    PRECIP,
    GHI,
    DNI,
    DHI,
    HORIZ_IR,
    ETR_HORIZ,
    ETR_DNI,
    GH_ILLUM,
    DN_ILLUM,
    DH_ILLUM,
    ZEN_LUM,
    VISIBILITY,
    CEILING,
    SNOW_DEPTH,
    WET_BULB,
    HUMIDITY_RATIO,
    ENTHALPY,
)

#: Columns computed from others (P6) rather than read from a source.
DERIVED_VARIABLES: frozenset[str] = frozenset({WET_BULB, HUMIDITY_RATIO, ENTHALPY})
