import json
from pathlib import Path
from sqlmodel import Session, select
from app.database import engine, init_db
from app.models import Restaurant, Dish

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def seed_database() -> None:
    init_db()
    with Session(engine) as session:
        existing = session.exec(select(Restaurant)).first()
        if existing:
            print("Database already seeded.")
            return

        restaurants_data = json.loads((DATA_DIR / "restaurants.json").read_text(encoding="utf-8"))
        for r in restaurants_data:
            session.add(Restaurant(**r))

        dishes_data = json.loads((DATA_DIR / "dishes.json").read_text(encoding="utf-8"))
        for d in dishes_data:
            session.add(
                Dish(
                    id=d["id"],
                    restaurant_id=d["restaurant_id"],
                    name=d["name"],
                    veg_type=d["veg_type"],
                    jain_friendly=bool(d.get("jain_friendly", False)),
                    spice_level=int(d.get("spice_level", 2)),
                    allergens_json=json.dumps(d.get("allergens", [])),
                    price=int(d["price"]),
                    prep_minutes=int(d.get("prep_minutes", 15)),
                    rating=float(d.get("rating", 4.0)),
                )
            )

        session.commit()
        print(f"Seeded {len(restaurants_data)} restaurants and {len(dishes_data)} dishes.")


if __name__ == "__main__":
    seed_database()