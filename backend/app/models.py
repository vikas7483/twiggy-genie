from datetime import datetime, timezone
from typing import Optional
import json
from sqlmodel import SQLModel, Field


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


CITY_COORDS = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}


class User(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    email: str = Field(index=True, unique=True)
    password_hash: str
    full_name: str = "Twiggy User"
    address: str = "MG Road, Bengaluru"
    city: str = Field(default="Bengaluru", index=True)
    lat: float = 12.9716
    lng: float = 77.5946
    diet: str = Field(default="veg")  # veg | jain | eggetarian | nonveg
    allergens_json: str = Field(default="[]")
    default_budget: int = 500
    created_at: datetime = Field(default_factory=utcnow)

    @property
    def allergens(self) -> list[str]:
        return [a.lower().strip() for a in json.loads(self.allergens_json or "[]")]


class Restaurant(SQLModel, table=True):
    id: str = Field(primary_key=True)  # R001..R120
    name: str = Field(index=True)
    city: str = Field(index=True)
    cuisine: str = Field(index=True)
    description: str = ""
    lat: float = 12.9716
    lng: float = 77.5946
    rating: float = 4.0
    open_hours: str = "10:00-23:00"
    is_open: bool = True
    price_band: int = 2


class Dish(SQLModel, table=True):
    id: str = Field(primary_key=True)  # D0001..D3000
    restaurant_id: str = Field(index=True, foreign_key="restaurant.id")
    name: str = Field(index=True)
    veg_type: str = Field(index=True)  # veg | egg | nonveg
    jain_friendly: bool = False
    spice_level: int = 2  # 1 to 5
    allergens_json: str = Field(default="[]")
    price: int  # INR
    prep_minutes: int = 15
    rating: float = 4.0

    @property
    def allergens(self) -> list[str]:
        return [a.lower().strip() for a in json.loads(self.allergens_json or "[]")]


class CartItem(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(index=True, foreign_key="user.id")
    restaurant_id: str = Field(foreign_key="restaurant.id")
    dish_id: str = Field(foreign_key="dish.id")
    quantity: int = Field(default=1, ge=1)
    updated_at: datetime = Field(default_factory=utcnow)


class ConfirmationToken(SQLModel, table=True):
    id: str = Field(primary_key=True)  # UUID
    user_id: int = Field(index=True, foreign_key="user.id")
    cart_hash: str
    total_amount: int
    requires_high_value_confirm: bool = False
    used: bool = False
    expires_at: datetime
    created_at: datetime = Field(default_factory=utcnow)


class Order(SQLModel, table=True):
    id: str = Field(primary_key=True)
    user_id: int = Field(index=True, foreign_key="user.id")
    restaurant_id: str = Field(foreign_key="restaurant.id")
    restaurant_name: str
    items_json: str
    total_amount: int
    delivery_eta_min: int
    delivery_address: str
    status: str = Field(default="PLACED")  # PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED | CANCELLED
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    