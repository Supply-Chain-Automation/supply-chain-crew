"""Action record sent to n8n. Field names are a contract with the n8n workflow (Person 1)."""
import re
from typing import Literal, Optional
from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, model_validator


class AffectedPart(BaseModel):
    part_id: str = Field(pattern=r"^P-\d{4}$")
    part_name: str = Field(min_length=3)
    days_of_cover: float = Field(ge=0)
    projected_delay_days: int = Field(ge=0, le=365)
    shortfall_units: int = Field(ge=0)


class RFQLine(BaseModel):
    supplier_id: str = Field(pattern=r"^S\d{3}$")
    supplier_name: str = Field(min_length=3)
    supplier_email: str = ""
    part_id: str = Field(pattern=r"^P-\d{4}$")
    quantity: int = Field(gt=0)
    unit_price_inr: float = Field(gt=0)
    est_value_inr: float = Field(ge=0)
    required_within_days: int = Field(gt=0, le=365)
    justification: str = Field(min_length=10)  # must cite a clause, e.g. "SOP-SC-014 3.2"

    @model_validator(mode="after")
    def value_matches_qty_x_price(self):
        # Catch LLM arithmetic slips: allow 1% rounding tolerance, else reject with a fixable message
        expected = self.quantity * self.unit_price_inr
        if expected and abs(self.est_value_inr - expected) / expected > 0.01:
            raise ValueError(f"est_value_inr {self.est_value_inr} != quantity x unit_price ({expected:.0f}). Recompute.")
        return self


class Citation(BaseModel):
    document: str = Field(pattern=r".*\.pdf$")
    page: int = Field(ge=1, le=10)
    clause: str = Field(min_length=1)  # e.g. "3.2", "5", "VC-4.1", "Schedule A"


class EventScope(BaseModel):
    """What the event touches (docs/API_CONTRACT.md). `kind` is the headline shown to the user, `label` its text."""
    model_config = ConfigDict(extra="forbid")

    kind: Literal["lane", "supplier", "category"]
    label: str = Field(min_length=1, max_length=120)
    supplier_ids: list[str] = []
    part_categories: list[str] = []
    lanes: list[str] = []

    @model_validator(mode="after")
    def ids_look_like_ids(self):
        for s in self.supplier_ids:
            if not re.fullmatch(r"S\d{3}", s):
                raise ValueError(f"scope.supplier_ids entry '{s}' must look like S101")
        return self


class NewsItem(BaseModel):
    """One scraped article behind an event (tools/news_fetch.py). Excerpt is the article's own text."""
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=3, max_length=300)
    url: AnyHttpUrl
    outlet: str = ""
    domain: str = ""
    date: Optional[str] = None
    age_days: Optional[float] = None
    excerpt: str = ""
    article_read: bool = False


class ActionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_type: Literal["RFQ", "CONTINGENCY_PLAN", "MONITOR_ONLY"]
    severity: Literal["L1", "L2", "L3"]
    disruption_summary: str = Field(min_length=10)
    disruption_location: str = Field(min_length=3)
    sources: list[AnyHttpUrl] = []
    affected_parts: list[AffectedPart]
    rfqs: list[RFQLine] = []
    contingency_actions: list[str] = []
    approval_authority: Literal["Operations Manager - Procurement",
                                "Head of Supply Chain Management",
                                "Chief Financial Officer"]
    policy_citations: list[Citation] = Field(min_length=1)
    # Optional event tags (absent on records created before the taxonomy existed)
    event_family: Optional[Literal["PORT_SHIPPING", "WEATHER_DISASTER", "TRADE_GEOPOLITICS", "LABOUR",
                                   "SUPPLIER_SPECIFIC", "MATERIALS_PRICE", "INFRASTRUCTURE", "HEALTH_SAFETY"]] = None
    impact_kind: Optional[Literal["DELAY", "SUPPLY_CUT", "BACKUP_WEAKENED", "COST", "QUALITY"]] = None
    scope: Optional[EventScope] = None
    # Optional display fields (Disruption Desk): a readable name, the scraped articles, and how they were gathered
    title: Optional[str] = Field(default=None, min_length=5, max_length=140)
    event_status: Optional[Literal["UNCONFIRMED", "ANALYST_REVIEW", "BACKUP_WEAKENED"]] = None
    news_items: list[NewsItem] = []
    news_meta: Optional[dict] = None          # {method, scraped_at, queries, outlets, confirmed}
    provenance: Optional[str] = None

    @model_validator(mode="after")
    def rfq_needs_lines(self):
        if self.action_type == "RFQ" and not self.rfqs:
            raise ValueError("action_type RFQ requires at least one entry in rfqs")
        if self.action_type == "MONITOR_ONLY" and self.rfqs:
            raise ValueError("MONITOR_ONLY must have empty rfqs")
        if self.action_type == "RFQ" and not self.sources:
            raise ValueError("RFQ requires at least one source URL from the Scout")
        if self.impact_kind in ("SUPPLY_CUT", "BACKUP_WEAKENED", "COST", "QUALITY") and (self.rfqs or self.action_type == "RFQ"):
            raise ValueError(f"impact_kind {self.impact_kind} never raises RFQs automatically: use MONITOR_ONLY or CONTINGENCY_PLAN "
                             "with empty rfqs (a human reviews it)")
        return self
