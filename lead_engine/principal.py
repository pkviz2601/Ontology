"""Who is acting, and what they are allowed to see.

The point of this module is that identity is established ONCE, at a trust boundary, and is then
carried as an object. It is never read back out of a tool argument, a prompt or a form field,
because a caller can choose those freely and an LLM can choose them just as easily.

Trust boundaries today:
- MCP tool server (stdio): the server process is launched on behalf of one person. Identity comes
  from the environment that launched it (`Principal.from_env`), not from the tool arguments.
- Streamlit dashboard: identity comes from `st.user` when the app runs behind Streamlit's own
  authentication, and otherwise falls back to a clearly-marked demo principal.

`authenticated` records whether the identity was actually proven. It is False for the demo
principal, and `Store` can be told to refuse writes from an unauthenticated principal
(`storage.require_authenticated: true`) so a real deployment cannot silently run in demo mode.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

ACCOUNT_MANAGER = "account manager"

# Roles the application understands. The account-manager role is the one BR03 turns on.
ROLES = ("Service Sales Lead", "Account Manager", "Service Manager", "Data Owner")


def normalise_role(role: str | None) -> str:
    """Case- and whitespace-insensitive role name, so 'Account Manager ' == 'account  manager'."""
    return " ".join(str(role or "").split()).lower()


@dataclass(frozen=True)
class Principal:
    """One acting identity. Immutable, so a downstream caller cannot quietly upgrade itself."""

    user_id: str
    role: str
    dealer_id: str | None = None   # None means every dealer (an admin / analyst view)
    authenticated: bool = False
    channel: str = "dashboard"

    @property
    def is_account_manager(self) -> bool:
        return normalise_role(self.role) == ACCOUNT_MANAGER

    def may_access_dealer(self, dealer_id: str | None) -> bool:
        """Dealer scoping. A principal with no dealer sees everything; otherwise only its own."""
        return self.dealer_id is None or dealer_id == self.dealer_id

    def describe(self) -> str:
        scope = self.dealer_id or "all dealers"
        return f"{self.user_id} ({self.role}, {scope})" + ("" if self.authenticated else " [UNAUTHENTICATED]")

    # ------------------------------------------------------------------ constructors
    @classmethod
    def from_env(cls, channel: str = "mcp") -> Principal:
        """Identity for a tool-server process, taken from the environment that launched it.

        Set LEAD_ENGINE_USER, LEAD_ENGINE_ROLE and LEAD_ENGINE_DEALER when launching the server for
        a real person. With none of them set, the server runs as an explicitly unauthenticated
        demo principal scoped to every dealer.
        """
        user = os.environ.get("LEAD_ENGINE_USER", "").strip()
        role = os.environ.get("LEAD_ENGINE_ROLE", "").strip()
        dealer = os.environ.get("LEAD_ENGINE_DEALER", "").strip()
        if not user:
            return cls("demo", role or "Service Sales Lead", dealer or None, False, channel)
        return cls(user, role or "Service Sales Lead", dealer or None, True, channel)

    @classmethod
    def demo(cls, user_id: str = "demo", role: str = "Service Sales Lead",
             dealer_id: str | None = None, channel: str = "dashboard") -> Principal:
        """An explicitly unauthenticated principal, for the dashboard demo and for tests."""
        return cls(user_id, role, dealer_id, False, channel)
