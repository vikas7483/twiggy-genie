from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlmodel import Session, select

from app.auth import get_current_user
from app.database import get_session
from app.models import Order, User
from app.services import commerce as svc

router = APIRouter(prefix="/api", tags=["commerce"])


class AddToCartRequest(BaseModel):
    dish_id: str
    quantity: int = 1


class UpdateCartRequest(BaseModel):
    quantity: int


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    high_value_confirmed: bool = False


@router.get("/restaurants")
def list_restaurants(
    query: Optional[str] = None,
    cuisine: Optional[str] = None,
    city: Optional[str] = None,
    max_price: Optional[int] = None,
    min_rating: Optional[float] = None,
    veg_only: bool = False,
    spice_min: Optional[int] = None,
    max_eta_min: Optional[int] = None,
    only_open: bool = False,
    limit: int = Query(default=20, le=120),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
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


@router.get("/restaurants/{restaurant_id}/menu")
def restaurant_menu(
    restaurant_id: str,
    veg_only: bool = False,
    max_price: Optional[int] = None,
    spice_min: Optional[int] = None,
    include_unsafe: bool = False,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    try:
        return svc.get_menu(session, user, restaurant_id, veg_only, max_price, spice_min, include_unsafe)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/cart")
def get_cart(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return svc.view_cart(session, user)


@router.post("/cart/items")
def add_item(
    payload: AddToCartRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    try:
        return svc.add_to_cart(session, user, payload.dish_id, payload.quantity)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.put("/cart/items/{dish_id}")
def update_item(
    dish_id: str,
    payload: UpdateCartRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    try:
        return svc.update_cart_item(session, user, dish_id, payload.quantity)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/cart")
def empty_cart(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return svc.clear_cart(session, user)


@router.post("/orders/preview")
def order_preview(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    try:
        return svc.preview_order(session, user)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/orders")
def create_order(
    payload: PlaceOrderRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    try:
        return svc.place_order(session, user, payload.confirmation_id, payload.high_value_confirmed)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/orders")
def list_orders(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    orders = session.exec(
        select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc())
    ).all()
    return [svc.serialize_order(o) for o in orders]


@router.get("/orders/{order_id}")
def get_order(order_id: str, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    try:
        return svc.track_order(session, user, order_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/orders/{order_id}/cancel")
def cancel_existing_order(
    order_id: str, user: User = Depends(get_current_user), session: Session = Depends(get_session)
):
    try:
        return svc.cancel_order(session, user, order_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))