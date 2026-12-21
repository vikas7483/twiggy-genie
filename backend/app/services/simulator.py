import asyncio
from sqlmodel import Session, select
from app.database import engine
from app.models import Order, utcnow

ORDER_FLOW = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
NEXT_STATUS = {ORDER_FLOW[i]: ORDER_FLOW[i + 1] for i in range(len(ORDER_FLOW) - 1)}


def advance_orders_once() -> int:
    """Advance all active (non-final) orders by one stage."""
    updated = 0
    with Session(engine) as session:
        active_orders = session.exec(
            select(Order).where(Order.status.in_(list(NEXT_STATUS.keys())))
        ).all()
        for order in active_orders:
            next_state = NEXT_STATUS.get(order.status)
            if next_state:
                order.status = next_state
                order.updated_at = utcnow()
                session.add(order)
                updated += 1
        if updated:
            session.commit()
    return updated


async def run_order_simulator(interval_seconds: int = 15) -> None:
    while True:
        await asyncio.sleep(interval_seconds)
        try:
            advance_orders_once()
        except Exception as exc:
            print(f"[simulator] error: {exc}")