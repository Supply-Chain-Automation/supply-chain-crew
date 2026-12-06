"""Shared data shapes. Everything the pipeline passes between stages is one of these."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

CATEGORIES = ("new-option", "new-api", "validation-rule", "output-format", "error-handling", "composition", "configuration", "behaviour-change")


class FeatureSpec(BaseModel):
    """One candidate feature. Pure description: nothing here is code."""
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{2,48}$")
    title: str = Field(min_length=8, max_length=120)
    category: str
    summary: str = Field(min_length=40)
    behaviours: list[str] = Field(min_length=3)            # observable rules the hidden tests will check
    interface: list[str] = Field(min_length=1)             # exact names/signatures the instruction must state
    new_symbols: list[str] = Field(min_length=1)           # identifiers that must NOT exist in the repository yet
    areas: list[str] = Field(min_length=1)                 # source areas touched, used for diversity
    difficulty: Literal["easy", "medium", "hard"] = "medium"

    @field_validator("category")
    @classmethod
    def _cat(cls, v: str) -> str:
        if v not in CATEGORIES:
            raise ValueError(f"category must be one of {CATEGORIES}")
        return v


class FileEdit(BaseModel):
    """Either a full new file (content) or an exact search/replace edit of an existing one."""
    path: str
    content: str | None = None
    search: str | None = None
    replace: str | None = None


class Implementation(BaseModel):
    solution_edits: list[FileEdit] = Field(min_length=1)
    test_edits: list[FileEdit] = Field(min_length=1)
    notes: str = ""


class TestRun(BaseModel):
    __test__ = False
    """Outcome of running a suite: test id -> passed. `crashed` means the run produced no parseable results."""
    results: dict[str, bool] = Field(default_factory=dict)
    crashed: bool = False
    log_tail: str = ""


class MutationReport(BaseModel):
    total: int = 0
    killed: int = 0
    survived: list[str] = Field(default_factory=list)
    errored: int = 0

    @property
    def score(self) -> float | None:
        return round(self.killed / self.total, 3) if self.total else None


class ValidationReport(BaseModel):
    slug: str
    repo: str
    base_commit: str
    base_green: bool = False
    fail_to_pass: list[str] = Field(default_factory=list)
    pass_to_pass_count: int = 0
    nop_reward: float | None = None
    oracle_reward: float | None = None
    stable: bool = False
    mutation: MutationReport = Field(default_factory=MutationReport)
    attempts: int = 1
    manual_fixes: list[str] = Field(default_factory=list)
    problems: list[str] = Field(default_factory=list)

    @property
    def ok(self) -> bool:
        return (self.base_green and bool(self.fail_to_pass) and self.nop_reward == 0.0 and self.oracle_reward == 1.0
                and self.stable and not self.problems)
