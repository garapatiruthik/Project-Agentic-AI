from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from typing_extensions import TypedDict

AccommodationTier = Literal["budget", "mid-range", "comfort", "luxury"]
TransportMode = Literal["flight", "train", "bus"]
AdvisoryKind = Literal["culture", "weather", "tickets", "local_norms", "safety"]


class UserPreferences(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    origin: str | None = None
    destination: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    budget: float | None = Field(default=None, gt=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    travelers: int = Field(default=1, ge=1, le=20)
    interests: list[str] = Field(default_factory=list)
    accommodation_tier: AccommodationTier = "budget"
    vibe: str = "relaxed"
    work_hours_per_day: float = Field(default=0, ge=0, le=12)
    transport_preferences: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_dates(self) -> "UserPreferences":
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("The return date must be on or after the departure date.")
        return self

    @property
    def trip_days(self) -> int:
        if not self.start_date or not self.end_date:
            return 1
        return max(1, (self.end_date - self.start_date).days + 1)

    @property
    def nights(self) -> int:
        if not self.start_date or not self.end_date:
            return 0
        return max(0, (self.end_date - self.start_date).days)


class TransportOption(BaseModel):
    name: str
    mode: TransportMode
    price: float = Field(ge=0, description="Total estimated price for all travelers")
    currency: str = "USD"
    duration: str = "Not provided"
    provider: str = "Planning estimate"
    live: bool = False
    availability: str = "unverified"
    url: str | None = None
    notes: list[str] = Field(default_factory=list)


class StayOption(BaseModel):
    name: str
    nightly_price: float = Field(ge=0)
    total_price: float = Field(ge=0)
    currency: str = "USD"
    rating: float | None = Field(default=None, ge=0, le=5)
    area: str = "Central area"
    provider: str = "Planning estimate"
    live: bool = False
    availability: str = "unverified"
    review_summary: str = "No verified reviews available."
    url: str | None = None


class Activity(BaseModel):
    title: str
    category: str
    start_time: str
    duration_hours: float = Field(gt=0, le=24)
    description: str
    cost_per_person: float = Field(default=0, ge=0)
    place: str | None = None
    is_open: bool | None = None
    ticket_status: str = "not checked"
    source: str = "planning suggestion"
    source_url: str | None = None


class DayPlan(BaseModel):
    date: date
    theme: str
    activities: list[Activity] = Field(default_factory=list)
    work_block_hours: float = Field(default=0, ge=0)
    buffer_hours: float = Field(default=0, ge=0)
    open_day_compliant: bool = True


class Itinerary(BaseModel):
    destination: str
    days: list[DayPlan] = Field(default_factory=list)
    planning_note: str = ""
    buffer_ratio: float = Field(default=0.25, ge=0, le=1)
    data_sources: list[str] = Field(default_factory=list)


class Advisory(BaseModel):
    kind: AdvisoryKind
    title: str
    detail: str
    severity: Literal["info", "warning", "critical"] = "info"
    verified: bool = False
    source: str = "general guidance"
    sources: list[str] = Field(default_factory=list)


class Conflict(BaseModel):
    kind: Literal["availability", "budget", "preference", "data_quality"]
    message: str
    severity: Literal["warning", "blocking"] = "warning"
    resolution_required: bool = False


class BudgetReport(BaseModel):
    currency: str
    transport: float = Field(ge=0)
    accommodation: float = Field(ge=0)
    daily_allowance: float = Field(ge=0)
    activities: float = Field(ge=0)
    contingency: float = Field(ge=0)
    total: float = Field(ge=0)
    budget: float
    remaining: float
    over_budget: bool


class TravelState(TypedDict, total=False):
    preferences: UserPreferences
    intake_question: dict
    destination_suggestions: list[str]
    transport_options: list[TransportOption]
    stay_options: list[StayOption]
    selected_transport: TransportOption
    selected_stay: StayOption
    itinerary: Itinerary
    advisories: list[Advisory]
    conflicts: list[Conflict]
    budget_report: BudgetReport
    budget_approved: bool
    human_resolution: dict
    retry_count: int
    error: str
