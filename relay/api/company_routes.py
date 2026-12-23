"""About the company: one read-only place to see the demo organization (issue #19).

Open without signing in, because it is fictional and holds no contact details, pay or identifiers.
It exists only in demo mode. No workflow reads it, and it writes nothing.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from relay.api.deps import Db, Services
from relay.company.book import Company, Policy, Profile, build

router = APIRouter(prefix="/api/v1/company", tags=["about the company"])


def _company(session: Db, services: Services) -> Company:
    if not services.config.app.demo_mode:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    return build(services.policy.policies(session))


Demo = Annotated[Company, Depends(_company)]


@router.get("")
def get_company(company: Demo) -> Company:
    """Everything: profile, people, roles, org chart, policies, sample data and systems."""
    return company


@router.get("/profile")
def get_profile(company: Demo) -> Profile:
    """Who the company is."""
    return company.profile


@router.get("/policies")
def get_company_policies(company: Demo) -> list[Policy]:
    """The HR policies, with the numbers the workflows use today."""
    return company.policies


@router.get("/policies/{policy_id}")
def get_company_policy(policy_id: str, company: Demo) -> Policy:
    """One policy."""
    found = next((p for p in company.policies if p.id == policy_id), None)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This policy was not found.")
    return found
