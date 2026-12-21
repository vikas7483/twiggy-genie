import json
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.auth import create_access_token, get_current_user, hash_password, verify_password
from app.database import get_session
from app.guardrails import normalize_diet
from app.models import CITY_COORDS, User

router = APIRouter(tags=["auth"])


class SignupRequest(BaseModel):
    email: str
    password: str
    full_name: str = "Twiggy User"
    address: str = "MG Road, Bengaluru"
    city: str = "Bengaluru"
    diet: str = "veg"
    allergens: list[str] = Field(default_factory=list)
    default_budget: int = 500


class LoginRequest(BaseModel):
    email: str
    password: str


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    diet: Optional[str] = None
    allergens: Optional[list[str]] = None
    default_budget: Optional[int] = None


class EvalTokenRequest(BaseModel):
    diet: str = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: int = 500
    address: Optional[str] = None


def serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "address": user.address,
        "city": user.city,
        "diet": user.diet,
        "allergens": user.allergens,
        "default_budget": user.default_budget,
    }


@router.post("/api/auth/signup")
def signup(payload: SignupRequest, session: Session = Depends(get_session)):
    existing = session.exec(select(User).where(User.email == payload.email.lower())).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered.")
    lat, lng = CITY_COORDS.get(payload.city, CITY_COORDS["Bengaluru"])
    user = User(
        email=payload.email.lower().strip(),
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        address=payload.address,
        city=payload.city,
        lat=lat,
        lng=lng,
        diet=normalize_diet(payload.diet),
        allergens_json=json.dumps([a.lower().strip() for a in payload.allergens]),
        default_budget=payload.default_budget,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    token = create_access_token(user.id, user.email)
    return {"token": token, "user": serialize_user(user)}


@router.post("/api/auth/login")
def login(payload: LoginRequest, session: Session = Depends(get_session)):
    user = session.exec(select(User).where(User.email == payload.email.lower().strip())).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    token = create_access_token(user.id, user.email)
    return {"token": token, "user": serialize_user(user)}


@router.get("/api/auth/profile")
def get_profile(user: User = Depends(get_current_user)):
    return serialize_user(user)


@router.put("/api/auth/profile")
def update_profile(
    payload: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    if payload.full_name is not None:
        user.full_name = payload.full_name
    if payload.address is not None:
        user.address = payload.address
    if payload.city is not None:
        user.city = payload.city
        user.lat, user.lng = CITY_COORDS.get(payload.city, (user.lat, user.lng))
    if payload.diet is not None:
        user.diet = normalize_diet(payload.diet)
    if payload.allergens is not None:
        user.allergens_json = json.dumps([a.lower().strip() for a in payload.allergens])
    if payload.default_budget is not None:
        user.default_budget = payload.default_budget
    session.add(user)
    session.commit()
    session.refresh(user)
    return serialize_user(user)


@router.post("/api/eval/token")
def create_eval_token(payload: EvalTokenRequest, session: Session = Depends(get_session)):
    """Required contract: creates a fresh isolated user for automated tests and returns a Bearer token."""
    unique_id = uuid.uuid4().hex[:10]
    email = f"eval_{unique_id}@twiggy.test"
    lat, lng = CITY_COORDS.get(payload.city, CITY_COORDS["Bengaluru"])
    user = User(
        email=email,
        password_hash=hash_password(uuid.uuid4().hex),
        full_name=f"Eval User {unique_id}",
        address=payload.address or f"City Center, {payload.city}",
        city=payload.city,
        lat=lat,
        lng=lng,
        diet=normalize_diet(payload.diet),
        allergens_json=json.dumps([a.lower().strip() for a in payload.allergens]),
        default_budget=payload.budget,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    token = create_access_token(user.id, user.email)
    return {"token": token, "user": serialize_user(user)}