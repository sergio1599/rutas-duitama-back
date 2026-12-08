"""Strict version-one HTTP schemas. Points are named; lines use lon/lat."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Hash = Annotated[str, Field(pattern=r'^[0-9a-f]{64}$')]

class StrictSchema(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, allow_inf_nan=False)

    @field_validator('schema_version', 'direction', mode='before', check_fields=False)
    @classmethod
    def integer_literal(cls, value):
        if type(value) is not int:
            raise ValueError('version and direction must be integer literals')
        return value

class PointSchema(StrictSchema):
    lat: Latitude
    lon: Longitude

class PositionSchema(StrictSchema):
    segment_index: Annotated[int, Field(ge=0)]
    fraction: Annotated[float, Field(ge=0, le=1)]
    distance_m: NonNegative
    point: PointSchema

class DirectRequest(StrictSchema):
    origin: PointSchema
    destination: PointSchema
    max_walk_m: Literal[300, 500, 800] = 500

    @field_validator('max_walk_m', mode='before')
    @classmethod
    def integer_limit(cls, value):
        if type(value) is not int:
            raise ValueError('walking limit must be an integer literal')
        return value

class PlacesRequest(StrictSchema):
    query: Annotated[str, Field(min_length=3, max_length=120)]

    @field_validator('query')
    @classmethod
    def nonblank_query(cls, value):
        if not 3 <= len(value.strip()) <= 120:
            raise ValueError('query must contain 3 to 120 characters')
        return value.strip()

class PlaceSchema(StrictSchema):
    id: str
    label: str
    point: PointSchema

class PlacesResponse(StrictSchema):
    schema_version: Literal[1] = 1
    places: Annotated[list[PlaceSchema], Field(max_length=5)]

class ReverseRequest(StrictSchema):
    point: PointSchema

class ReverseResponse(StrictSchema):
    schema_version: Literal[1] = 1
    label: Annotated[str, Field(min_length=1)] | None
    approximate: Literal[True] = True

    @field_validator('approximate', mode='before')
    @classmethod
    def boolean_literal(cls, value):
        if type(value) is not bool:
            raise ValueError('approximate must be a boolean literal')
        return value

    @field_validator('label')
    @classmethod
    def nonblank_label(cls, value):
        if value is not None and not value.strip():
            raise ValueError('label must be nonblank')
        return value

class CatalogSchema(StrictSchema):
    sha256: Hash
    source_commit: Annotated[str, Field(pattern=r'^[0-9a-f]{40}$')]

class ProvidersSchema(StrictSchema):
    places: bool
    walking: bool

class HealthResponse(StrictSchema):
    status: Literal['ready'] = 'ready'
    catalog: CatalogSchema
    providers: ProvidersSchema

class LineStringSchema(StrictSchema):
    type: Literal['LineString'] = 'LineString'
    coordinates: Annotated[list[Annotated[list[float], Field(min_length=2, max_length=2)]], Field(min_length=2)]

    @field_validator('coordinates')
    @classmethod
    def geographic_bounds(cls, coordinates):
        for lon, lat in coordinates:
            if not -180 <= lon <= 180 or not -90 <= lat <= 90:
                raise ValueError('coordinates outside geographic bounds')
        return coordinates

class WalkingProvenance(StrictSchema):
    provider: str

class BusProvenance(StrictSchema):
    pattern_id: str
    source_sha256: Hash
    geometry_sha256: Hash

class WalkLeg(StrictSchema):
    kind: Literal['walk'] = 'walk'
    distance_m: NonNegative
    geometry: LineStringSchema
    provenance: WalkingProvenance

class BusLeg(StrictSchema):
    kind: Literal['bus'] = 'bus'
    distance_m: Annotated[float, Field(ge=25)]
    geometry: LineStringSchema
    provenance: BusProvenance

class SuggestedPoint(StrictSchema):
    kind: Literal['suggested'] = 'suggested'
    position: PositionSchema
    gap_m: Annotated[float, Field(ge=0, le=15)]
    walking_endpoint: PointSchema
    stopping_validity: Literal['unverified'] = 'unverified'
    access_validity: Literal['unverified'] = 'unverified'

class AlternativeSchema(StrictSchema):
    id: str
    pattern_id: str
    route_code: str
    direction: Literal[1, 2]
    operator: str | None
    boarding: SuggestedPoint
    alighting: SuggestedPoint
    legs: Annotated[list[WalkLeg | BusLeg], Field(min_length=3, max_length=3)]
    operational_validity: Literal['unverified'] = 'unverified'

    @model_validator(mode='after')
    def ordered_legs(self):
        if [leg.kind for leg in self.legs] != ['walk', 'bus', 'walk']:
            raise ValueError('legs must be walk/bus/walk')
        bus = self.legs[1]
        if bus.provenance.pattern_id != self.pattern_id:
            raise ValueError('bus provenance must reference alternative pattern')
        if self.alighting.position.distance_m <= self.boarding.position.distance_m:
            raise ValueError('alighting must follow boarding')
        return self

class DirectResponse(StrictSchema):
    schema_version: Literal[1] = 1
    catalog: CatalogSchema
    outcome: Literal['ready', 'no_direct', 'outside_coverage', 'points_too_close']
    alternatives: Annotated[list[AlternativeSchema], Field(max_length=3)]
    search_limited: bool
    provider_incomplete: bool
    operational_validity: Literal['unverified'] = 'unverified'

    @model_validator(mode='after')
    def outcome_alternatives(self):
        if (self.outcome == 'ready') != bool(self.alternatives):
            raise ValueError('only ready responses contain alternatives')
        if len({a.pattern_id for a in self.alternatives}) != len(self.alternatives):
            raise ValueError('one alternative per pattern')
        return self

class ErrorResponse(StrictSchema):
    code: Literal['invalid_input', 'provider_unavailable', 'planning_timeout']
    message: str
