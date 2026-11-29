"""Demo roles, what each role can see, and what each role can approve (Section 6).

There is no real authentication: a sidebar role switcher picks one of these demo users.
"""

from __future__ import annotations

from dataclasses import dataclass

MODULES: dict[str, str] = {
    "M1": "Onboarding & KYC",
    "M2": "RMS & Margin",
    "M3": "MF & SIP Desk",
    "M4": "IPO & Bonds Desk",
    "M5": "Research Distribution",
    "M6": "Support Copilot",
    "M7": "Back Office",
    "M8": "Partner Desk",
    "M9": "Compliance Watch",
    "M10": "Renewals",
    "SYS": "System / framework",
}

# Non-module pages
PAGE_CLIENT_360 = "client360"
PAGE_AUDIT = "audit"
PAGE_RULES = "rules"
PAGE_APPROVALS = "approvals"


@dataclass(frozen=True)
class DemoUser:
    user_id: str
    name: str
    role: str
    role_label: str
    modules: tuple[str, ...]  # modules visible
    approves: tuple[str, ...]  # modules whose drafts this role may approve
    pages: tuple[str, ...]  # extra pages visible
    own_clients_only: bool = False
    can_change_settings: bool = False


ALL_MODULES = tuple(MODULES.keys())
ALL_PAGES = (PAGE_CLIENT_360, PAGE_AUDIT, PAGE_RULES, PAGE_APPROVALS)

DEMO_USERS: tuple[DemoUser, ...] = (
    DemoUser("U01", "Admin Demo", "admin", "Admin", ALL_MODULES, ALL_MODULES, ALL_PAGES,
             can_change_settings=True),
    DemoUser("U02", "RM Sharma", "rm", "Relationship manager", ("M3", "M10"), ("M3", "M10"),
             (PAGE_CLIENT_360, PAGE_APPROVALS), own_clients_only=True),
    DemoUser("U03", "MF Desk Iyer", "mf_desk", "MF desk", ("M3",), ("M3",),
             (PAGE_CLIENT_360, PAGE_APPROVALS)),
    DemoUser("U04", "IPO Desk Khan", "ipo_desk", "IPO desk", ("M4",), ("M4",),
             (PAGE_CLIENT_360, PAGE_APPROVALS)),
    DemoUser("U05", "RMS Gupta", "rms", "RMS dealer", ("M2",), ("M2",),
             (PAGE_CLIENT_360, PAGE_APPROVALS)),
    DemoUser("U06", "Analyst Rao", "research", "Research analyst", ("M5",), ("M5",),
             (PAGE_APPROVALS,)),
    DemoUser("U07", "Support Das", "support", "Customer care", ("M6",), ("M6",),
             (PAGE_CLIENT_360, PAGE_APPROVALS)),
    DemoUser("U08", "Ops Menon", "back_office", "Back office", ("M1", "M7"), ("M1", "M7"),
             (PAGE_APPROVALS,)),
    DemoUser("U09", "Partner Desk Joshi", "partner_desk", "Partner desk", ("M8",), ("M8",),
             (PAGE_APPROVALS,)),
    DemoUser("U10", "Compliance Bose", "compliance", "Compliance officer", ("M9",), ("M9",),
             (PAGE_AUDIT, PAGE_RULES, PAGE_APPROVALS)),
)

# The other RMs exist as users (clients are spread across 8 RMs) but are not demo logins.
OTHER_RM_NAMES = (
    "RM Kulkarni", "RM Banerjee", "RM Reddy", "RM Chatterjee", "RM Deshpande",
    "RM Fernandes", "RM Bhatt",
)

USERS_BY_ROLE = {u.role: u for u in DEMO_USERS}
USERS_BY_ID = {u.user_id: u for u in DEMO_USERS}

SYSTEM_USER = DemoUser("SYSTEM", "OpsPilot system", "system", "System", (), (), ())


def get_user(role: str) -> DemoUser:
    return USERS_BY_ROLE[role]


def can_view_module(user: DemoUser, module: str) -> bool:
    return module in user.modules


def can_view_page(user: DemoUser, page: str) -> bool:
    return page in user.pages


def can_approve(user: DemoUser, module: str, client_rm_id: str | None = None) -> bool:
    """Approval rule. RMs may approve only drafts for their own clients."""
    if module not in user.approves:
        return False
    if user.own_clients_only:
        return client_rm_id == user.user_id
    return True
