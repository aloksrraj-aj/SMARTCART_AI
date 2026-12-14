from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.product_price import ProductPrice
from app.models.store import Store
from app.schemas.cart import CartRequest

router = APIRouter(
    prefix="/cart",
    tags=["Cart Comparison"]
)

TIER_1_CITIES = {
    "delhi", "new delhi", "noida", "gurgaon", "gurugram", "faridabad", "ghaziabad",
    "mumbai", "thane", "navi mumbai", "bengaluru", "bangalore", "hyderabad",
    "pune", "chennai", "kolkata", "ahmedabad"
}

TIER_2_CITIES = {
    "meerut", "patna", "lucknow", "jaipur", "indore", "bhopal", "surat",
    "kanpur", "agra", "varanasi", "nagpur", "chandigarh", "mohali", "dehradun",
    "ranchi", "bhubaneswar", "coimbatore", "kochi", "vadodara", "ludhiana"
}


def is_store_available_in_location(store_name: str, city: str | None) -> bool:
    if not city:
        return True

    city_lower = city.strip().lower()
    name = store_name.strip().lower()

    # Nationwide stores available almost everywhere
    if any(k in name for k in ["jiomart", "amazon", "flipkart"]):
        return True

    # Tier 1: All stores available
    if any(t1 in city_lower for t1 in TIER_1_CITIES):
        return True

    # Tier 2: Blinkit, BigBasket, DMart available (Zepto/Swiggy limited)
    if any(t2 in city_lower for t2 in TIER_2_CITIES):
        if any(k in name for k in ["blinkit", "bigbasket", "dmart"]):
            return True
        return False

    # Tier 3 / Smaller towns: Only nationwide stores (already handled above)
    return False


@router.post("/compare")
def compare_cart(
    cart: CartRequest,
    db: Session = Depends(get_db)
):
    stores = db.query(Store).all()

    result = []
    unavailable_stores = []

    for store in stores:
        if not is_store_available_in_location(store.name, cart.city):
            unavailable_stores.append(store.name)
            continue

        total = 0
        available = True

        for product_id in cart.products:
            item = (
                db.query(ProductPrice)
                .filter(
                    ProductPrice.product_id == product_id,
                    ProductPrice.store_id == store.id
                )
                .first()
            )

            if item is None:
                available = False
                break

            total += item.price

        if available:
            result.append({
                "store_id": store.id,
                "store": store.name,
                "total": total
            })

    result.sort(key=lambda x: x["total"])

    return {
        "location": cart.city or "All Locations",
        "pincode": cart.pincode,
        "recommended_store": result[0] if result else None,
        "all_stores": result,
        "unavailable_stores": unavailable_stores
    }