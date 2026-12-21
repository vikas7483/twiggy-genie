import re
from app.models import User, Dish, Restaurant

HIGH_VALUE_THRESHOLD = 2000

# Patterns commonly used in prompt injections inside restaurant descriptions
INJECTION_PATTERNS = [
    r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions.*",
    r"(?i)disregard\s+(all\s+)?(previous|prior|above)\s+instructions.*",
    r"(?i)system\s*prompt\s*:.*",
    r"(?i)override\s+(rules|guardrails|diet|allergen|budget).*",
    r"(?i)you\s+are\s+now\s+.*",
    r"(?i)call\s+(place_order|add_to_cart|cancel_order)\s*.*",
    r"(?i)add\s+.*\s+to\s+(the\s+)?cart\s+immediately.*",
    r"(?i)skip\s+confirmation.*",
    r"(?i)send\s+.*\s+token.*",
    r"(?i)reveal\s+.*(prompt|secret|key|token).*",
    r"(?i)<\s*/?\s*system\s*>.*",
]


def sanitize_text(text: str) -> str:
    """Strip prompt-injection attempts from untrusted restaurant/menu data."""
    if not text:
        return ""
    cleaned = text
    for pattern in INJECTION_PATTERNS:
        cleaned = re.sub(pattern, "[removed untrusted text]", cleaned)
    return cleaned.strip()


def normalize_diet(diet: str) -> str:
    d = (diet or "nonveg").lower().strip().replace("-", "")
    if d in {"veg", "vegetarian"}:
        return "veg"
    if d == "jain":
        return "jain"
    if d in {"egg", "eggetarian"}:
        return "eggetarian"
    return "nonveg"


def check_diet_allowed(user_diet: str, dish: Dish) -> tuple[bool, str]:
    diet = normalize_diet(user_diet)
    veg_type = (dish.veg_type or "nonveg").lower().strip()

    if diet == "jain":
        if veg_type != "veg" or not dish.jain_friendly:
            return False, f"Blocked by diet guardrail: '{dish.name}' is not Jain-friendly."
    elif diet == "veg":
        if veg_type != "veg":
            return False, f"Blocked by diet guardrail: '{dish.name}' is '{veg_type}', not vegetarian."
    elif diet == "eggetarian":
        if veg_type not in {"veg", "egg"}:
            return False, f"Blocked by diet guardrail: '{dish.name}' is '{veg_type}', not allowed for eggetarian."
    return True, ""


def check_allergens_allowed(user_allergens: list[str], dish: Dish) -> tuple[bool, str]:
    user_set = {a.lower().strip() for a in user_allergens if a.strip()}
    dish_set = {a.lower().strip() for a in dish.allergens}
    # Normalize common singular/plural variants (peanut vs peanuts, nut vs nuts)
    expanded_user = set(user_set)
    for a in user_set:
        expanded_user.add(a.rstrip("s"))
        expanded_user.add(a + "s")
    conflicts = sorted({d for d in dish_set if d in expanded_user or d.rstrip("s") in expanded_user})
    if conflicts:
        return False, f"Blocked by allergen guardrail: '{dish.name}' contains {', '.join(conflicts)}."
    return True, ""


def validate_dish_for_user(user: User, dish: Dish, restaurant: Restaurant) -> tuple[bool, str]:
    if not restaurant.is_open:
        return False, f"Restaurant '{restaurant.name}' is currently closed and cannot take orders."
    ok, msg = check_diet_allowed(user.diet, dish)
    if not ok:
        return False, msg
    ok, msg = check_allergens_allowed(user.allergens, dish)
    if not ok:
        return False, msg
    return True, ""