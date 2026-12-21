from contextvars import ContextVar
from typing import Optional
from mcp.server.fastmcp import FastMCP
from sqlmodel import Session

from app.auth import get_user_from_token
from app.database import engine
from app.services import commerce as svc

# Holds the Bearer token for the current MCP HTTP request
current_mcp_token: ContextVar[str] = ContextVar("current_mcp_token", default="")

mcp = FastMCP("Twiggy Genie MCP", stateless_http=True, streamable_http_path="/")


def _get_authed_user(session: Session):
    token = current_mcp_token.get()
    if not token:
        raise ValueError("Unauthorized: missing Bearer token on /mcp request.")
    return get_user_from_token(token, session)


@mcp.tool()
def search_restaurants(
    query: Optional[str] = None,
    cuisine: Optional[str] = None,
    city: Optional[str] = None,
    max_price: Optional[int] = None,
    min_rating: Optional[float] = None,
    veg_only: bool = False,
    spice_min: Optional[int] = None,
    max_eta_min: Optional[int] = None,
    only_open: bool = False,
    limit: int = 10,
) -> list[dict]:
    """Search Twiggy restaurants and dishes matching filters, automatically respecting user diet and allergens."""
    with Session(engine) as session:
        user = _get_authed_user(session)
        return svc.search_restaurants(
            session=session,
            user=user,
            query=query,
            cuisine=cuisine,
            city=city,
            max_price=max_price,
            min_rating=min_rating,
            veg_only=veg_only,
            spice_min=spice_min,
            max_eta_min=max_eta_min,
            only_open=only_open,
            limit=limit,
        )


@mcp.tool()
def get_menu(
    restaurant_id: str,
    veg_only: bool = False,
    max_price: Optional[int] = None,
    spice_min: Optional[int] = None,
) -> dict:
    """Get a restaurant's menu filtered for the authenticated user's diet and allergens."""
    with Session(engine) as session:
        user = _get_authed_user(session)
        return svc.get_menu(session, user, restaurant_id, veg_only, max_price, spice_min, include_unsafe=False)


@mcp.tool()
def add_to_cart(dish_id: str, quantity: int = 1) -> dict:
    """Add a dish to the user's cart. Guardrails block allergens, diet violations, and closed restaurants."""
    with Session(engine) as session:
        user = _get_authed_user(session)
        return svc.add_to_cart(session, user, dish_id, quantity)


@mcp.tool()
def view_cart() -> dict:
    """View the authenticated user's current cart, subtotal, and estimated delivery ETA."""
    with Session(engine) as session:
        user = _get_authed_user(session)
        return svc.view_cart(session, user)


@mcp.tool()
def preview_order() -> dict:
    """Create a preview of the current cart and return a one-time confirmation_id required for place_order."""
    with Session(engine) as session:
        user = _get_authed_user(session)
        return svc.preview_order(session, user)


@mcp.tool()
def place_order(confirmation_id: str, high_value_confirmed: bool = False) -> dict:
    """Place an order using a valid, unexpired confirmation_id returned by preview_order."""
    with Session(engine) as session:
        user = _get_authed_user(session)
        return svc.place_order(session, user, confirmation_id, high_value_confirmed)


@mcp.tool()
def track_order(order_id: str) -> dict:
    """Track the live status of an order belonging to the authenticated user."""
    with Session(engine) as session:
        user = _get_authed_user(session)
        return svc.track_order(session, user, order_id)


@mcp.tool()
def cancel_order(order_id: str) -> dict:
    """Cancel an order before it is out for delivery."""
    with Session(engine) as session:
        user = _get_authed_user(session)
        return svc.cancel_order(session, user, order_id)