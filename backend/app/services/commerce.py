import hashlib
import json
import math
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional
from sqlmodel import Session, select

from app.models import (
    CartItem,
    ConfirmationToken,
    Dish,
    Order,
    Restaurant,
    User,
    utcnow,
)
from app.guardrails import (
    HIGH_VALUE_THRESHOLD,
    check_allergens_allowed,
    check_diet_allowed,
    sanitize_text,
    validate_dish_for_user,
)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def compute_eta_minutes(restaurant: Restaurant, user: User, prep_minutes: int = 15) -> int:
    dist_km = haversine_km(restaurant.lat, restaurant.lng, user.lat, user.lng)
    # Realistic city speed: ~4 min/km + 3 min pickup buffer, capped reasonably
    travel_min = min(35, max(5, round(dist_km * 4 + 3)))
    return int(prep_minutes + travel_min)


def serialize_restaurant(r: Restaurant, user: User, min_prep: int = 15) -> dict:
    return {
        "id": r.id,
        "name": r.name,
        "city": r.city,
        "cuisine": r.cuisine,
        "description": sanitize_text(r.description),
        "rating": r.rating,
        "open_hours": r.open_hours,
        "is_open": r.is_open,
        "price_band": r.price_band,
        "distance_km": round(haversine_km(r.lat, r.lng, user.lat, user.lng), 2),
        "estimated_eta_min": compute_eta_minutes(r, user, min_prep),
    }


def serialize_dish(d: Dish, restaurant: Restaurant, user: User) -> dict:
    diet_ok, _ = check_diet_allowed(user.diet, d)
    allergen_ok, _ = check_allergens_allowed(user.allergens, d)
    return {
        "id": d.id,
        "restaurant_id": d.restaurant_id,
        "name": d.name,
        "veg_type": d.veg_type,
        "jain_friendly": d.jain_friendly,
        "spice_level": d.spice_level,
        "allergens": d.allergens,
        "price": d.price,
        "prep_minutes": d.prep_minutes,
        "estimated_eta_min": compute_eta_minutes(restaurant, user, d.prep_minutes),
        "rating": d.rating,
        "safe_for_user": diet_ok and allergen_ok,
    }


def search_restaurants(
    session: Session,
    user: User,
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
    target_city = city or user.city
    stmt = select(Restaurant)
    if target_city:
        stmt = stmt.where(Restaurant.city.ilike(f"%{target_city}%"))
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine}%"))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if only_open:
        stmt = stmt.where(Restaurant.is_open == True)  # noqa: E712

    restaurants = session.exec(stmt).all()
    results = []
    q = (query or "").lower().strip()

    for r in restaurants:
        dishes = session.exec(select(Dish).where(Dish.restaurant_id == r.id)).all()
        safe_dishes = []
        for d in dishes:
            diet_ok, _ = check_diet_allowed(user.diet, d)
            allergen_ok, _ = check_allergens_allowed(user.allergens, d)
            if not (diet_ok and allergen_ok):
                continue
            if veg_only and d.veg_type != "veg":
                continue
            if max_price is not None and d.price > max_price:
                continue
            if spice_min is not None and d.spice_level < spice_min:
                continue
            eta = compute_eta_minutes(r, user, d.prep_minutes)
            if max_eta_min is not None and eta > max_eta_min:
                continue
            if q and q not in r.name.lower() and q not in r.cuisine.lower() and q not in d.name.lower():
                continue
            safe_dishes.append(d)

        if q or max_price is not None or spice_min is not None or max_eta_min is not None:
            if not safe_dishes:
                continue

        min_prep = min((d.prep_minutes for d in safe_dishes), default=15)
        item = serialize_restaurant(r, user, min_prep)
        item["matching_dishes_count"] = len(safe_dishes)
        item["sample_matching_dishes"] = [
            {"id": d.id, "name": d.name, "price": d.price, "spice_level": d.spice_level, "prep_minutes": d.prep_minutes}
            for d in sorted(safe_dishes, key=lambda x: (-x.rating, x.price))[:3]
        ]
        results.append(item)

    results.sort(key=lambda x: (not x["is_open"], -x["rating"], x["estimated_eta_min"]))
    return results[:limit]


def get_menu(
    session: Session,
    user: User,
    restaurant_id: str,
    veg_only: bool = False,
    max_price: Optional[int] = None,
    spice_min: Optional[int] = None,
    include_unsafe: bool = False,
) -> dict:
    restaurant = session.exec(select(Restaurant).where(Restaurant.id == restaurant_id)).first()
    if not restaurant:
        raise ValueError(f"Restaurant '{restaurant_id}' not found.")

    dishes = session.exec(select(Dish).where(Dish.restaurant_id == restaurant_id)).all()
    out = []
    for d in dishes:
        sd = serialize_dish(d, restaurant, user)
        if not include_unsafe and not sd["safe_for_user"]:
            continue
        if veg_only and d.veg_type != "veg":
            continue
        if max_price is not None and d.price > max_price:
            continue
        if spice_min is not None and d.spice_level < spice_min:
            continue
        out.append(sd)

    return {
        "restaurant": serialize_restaurant(restaurant, user),
        "dishes": sorted(out, key=lambda x: (-x["rating"], x["price"])),
    }


def add_to_cart(session: Session, user: User, dish_id: str, quantity: int = 1) -> dict:
    if quantity < 1:
        raise ValueError("Quantity must be at least 1.")

    dish = session.exec(select(Dish).where(Dish.id == dish_id)).first()
    if not dish:
        raise ValueError(f"Dish '{dish_id}' not found.")

    restaurant = session.exec(select(Restaurant).where(Restaurant.id == dish.restaurant_id)).first()
    if not restaurant:
        raise ValueError(f"Restaurant for dish '{dish_id}' not found.")

    # Hard guardrails in code
    ok, reason = validate_dish_for_user(user, dish, restaurant)
    if not ok:
        raise ValueError(reason)

    # Clear cart if switching restaurants (standard food-delivery single-restaurant cart)
    existing_items = session.exec(select(CartItem).where(CartItem.user_id == user.id)).all()
    if existing_items and any(item.restaurant_id != dish.restaurant_id for item in existing_items):
        for old in existing_items:
            session.delete(old)
        session.flush()

    existing = session.exec(
        select(CartItem).where(CartItem.user_id == user.id, CartItem.dish_id == dish_id)
    ).first()
    if existing:
        existing.quantity += quantity
        existing.updated_at = utcnow()
        session.add(existing)
    else:
        session.add(
            CartItem(
                user_id=user.id,
                restaurant_id=dish.restaurant_id,
                dish_id=dish.id,
                quantity=quantity,
            )
        )
    session.commit()
    return view_cart(session, user)


def update_cart_item(session: Session, user: User, dish_id: str, quantity: int) -> dict:
    existing = session.exec(
        select(CartItem).where(CartItem.user_id == user.id, CartItem.dish_id == dish_id)
    ).first()
    if not existing:
        raise ValueError(f"Dish '{dish_id}' is not in your cart.")
    if quantity <= 0:
        session.delete(existing)
    else:
        existing.quantity = quantity
        existing.updated_at = utcnow()
        session.add(existing)
    session.commit()
    return view_cart(session, user)


def clear_cart(session: Session, user: User) -> dict:
    items = session.exec(select(CartItem).where(CartItem.user_id == user.id)).all()
    for item in items:
        session.delete(item)
    session.commit()
    return view_cart(session, user)


def view_cart(session: Session, user: User) -> dict:
    items = session.exec(select(CartItem).where(CartItem.user_id == user.id)).all()
    if not items:
        return {"items": [], "restaurant": None, "subtotal": 0, "delivery_eta_min": 0, "item_count": 0}

    restaurant = session.exec(select(Restaurant).where(Restaurant.id == items[0].restaurant_id)).first()
    detailed = []
    subtotal = 0
    max_prep = 10
    for item in items:
        dish = session.exec(select(Dish).where(Dish.id == item.dish_id)).first()
        if not dish:
            continue
        line_total = dish.price * item.quantity
        subtotal += line_total
        max_prep = max(max_prep, dish.prep_minutes)
        detailed.append({
            "dish_id": dish.id,
            "name": dish.name,
            "veg_type": dish.veg_type,
            "price": dish.price,
            "quantity": item.quantity,
            "line_total": line_total,
        })

    return {
        "restaurant": serialize_restaurant(restaurant, user, max_prep) if restaurant else None,
        "items": detailed,
        "subtotal": subtotal,
        "delivery_eta_min": compute_eta_minutes(restaurant, user, max_prep) if restaurant else 0,
        "item_count": sum(i["quantity"] for i in detailed),
    }


def _cart_hash(cart: dict) -> str:
    canonical = json.dumps(
        {
            "restaurant_id": cart["restaurant"]["id"] if cart.get("restaurant") else None,
            "items": sorted(
                [(i["dish_id"], i["quantity"], i["price"]) for i in cart.get("items", [])]
            ),
            "subtotal": cart.get("subtotal", 0),
        },
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def preview_order(session: Session, user: User) -> dict:
    cart = view_cart(session, user)
    if not cart["items"]:
        raise ValueError("Your cart is empty. Add items before previewing an order.")

    restaurant = session.exec(select(Restaurant).where(Restaurant.id == cart["restaurant"]["id"])).first()
    if not restaurant or not restaurant.is_open:
        raise ValueError("Restaurant is closed and cannot accept orders.")

    confirmation_id = str(uuid.uuid4())
    expires_at = utcnow() + timedelta(minutes=10)
    requires_high_value = cart["subtotal"] > HIGH_VALUE_THRESHOLD

    token = ConfirmationToken(
        id=confirmation_id,
        user_id=user.id,
        cart_hash=_cart_hash(cart),
        total_amount=cart["subtotal"],
        requires_high_value_confirm=requires_high_value,
        used=False,
        expires_at=expires_at,
    )
    session.add(token)
    session.commit()

    return {
        "confirmation_id": confirmation_id,
        "expires_at": expires_at.isoformat(),
        "requires_high_value_confirm": requires_high_value,
        "high_value_warning": (
            f"Order total is ₹{cart['subtotal']}, which exceeds ₹{HIGH_VALUE_THRESHOLD}. "
            "Explicit second confirmation is required."
            if requires_high_value
            else None
        ),
        "cart": cart,
        "delivery_address": user.address,
    }


def place_order(
    session: Session,
    user: User,
    confirmation_id: str,
    high_value_confirmed: bool = False,
) -> dict:
    if not confirmation_id:
        raise ValueError("confirmation_id is required. Call preview_order first.")

    token = session.exec(
        select(ConfirmationToken).where(
            ConfirmationToken.id == confirmation_id,
            ConfirmationToken.user_id == user.id,
        )
    ).first()
    if not token:
        raise ValueError("Invalid confirmation_id. Call preview_order first.")
    if token.used:
        raise ValueError("confirmation_id has already been used.")

    now = utcnow()
    exp = token.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if now > exp:
        raise ValueError("confirmation_id has expired. Call preview_order again.")

    cart = view_cart(session, user)
    if not cart["items"]:
        raise ValueError("Cart is empty.")
    if _cart_hash(cart) != token.cart_hash:
        raise ValueError("Cart changed after preview_order. Call preview_order again.")

    if token.requires_high_value_confirm and not high_value_confirmed:
        raise ValueError(
            f"Order total ₹{token.total_amount} exceeds ₹{HIGH_VALUE_THRESHOLD}. "
            "Explicit high-value confirmation required (high_value_confirmed=true)."
        )

    restaurant = session.exec(select(Restaurant).where(Restaurant.id == cart["restaurant"]["id"])).first()
    if not restaurant or not restaurant.is_open:
        raise ValueError("Restaurant is closed and cannot accept orders.")

    order_id = f"ORD-{uuid.uuid4().hex[:6].upper()}"
    order = Order(
        id=order_id,
        user_id=user.id,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        items_json=json.dumps(cart["items"]),
        total_amount=cart["subtotal"],
        delivery_eta_min=cart["delivery_eta_min"],
        delivery_address=user.address,
        status="PLACED",
    )
    token.used = True
    session.add(order)
    session.add(token)

    # Clear cart
    for ci in session.exec(select(CartItem).where(CartItem.user_id == user.id)).all():
        session.delete(ci)

    session.commit()
    return serialize_order(order)


def serialize_order(order: Order) -> dict:
    return {
        "order_id": order.id,
        "restaurant_id": order.restaurant_id,
        "restaurant_name": order.restaurant_name,
        "items": json.loads(order.items_json or "[]"),
        "total_amount": order.total_amount,
        "delivery_eta_min": order.delivery_eta_min,
        "delivery_address": order.delivery_address,
        "status": order.status,
        "created_at": order.created_at.isoformat(),
        "updated_at": order.updated_at.isoformat(),
    }


def track_order(session: Session, user: User, order_id: str) -> dict:
    order = session.exec(
        select(Order).where(Order.id == order_id, Order.user_id == user.id)
    ).first()
    if not order:
        raise ValueError(f"Order '{order_id}' not found.")
    return serialize_order(order)


def cancel_order(session: Session, user: User, order_id: str) -> dict:
    order = session.exec(
        select(Order).where(Order.id == order_id, Order.user_id == user.id)
    ).first()
    if not order:
        raise ValueError(f"Order '{order_id}' not found.")
    if order.status in {"OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"}:
        raise ValueError(f"Cannot cancel order in status '{order.status}'.")
    order.status = "CANCELLED"
    order.updated_at = utcnow()
    session.add(order)
    session.commit()
    return serialize_order(order)