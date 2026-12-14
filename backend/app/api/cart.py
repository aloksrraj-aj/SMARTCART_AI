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
    "delhi", "noida", "gautam buddha nagar", "gurgaon", "gurugram",
    "faridabad", "ghaziabad", "mumbai", "thane", "navi mumbai",
    "bengaluru", "bangalore", "hyderabad", "pune", "chennai",
    "kolkata", "ahmedabad"
}

TIER_2_CITIES = {
    "meerut", "patna", "lucknow", "jaipur", "indore", "bhopal", "surat",
    "kanpur", "agra", "varanasi", "nagpur", "chandigarh", "mohali",
    "dehradun", "ranchi", "bhubaneswar", "coimbatore", "kochi",
    "vadodara", "ludhiana", "amritsar", "visakhapatnam", "guwahati",
    "jodhpur", "udaipur", "mysuru", "mysore"
}

TIER_3_CITIES = {
    "sitamarhi", "muzaffarpur", "darbhanga", "gaya", "bhagalpur",
    "purnia", "saharsa", "gorakhpur", "aligarh", "bareilly",
    "moradabad", "saharanpur", "jhansi", "mathura", "prayagraj",
    "allahabad", "firozabad", "hapur", "bulandshahr", "rohtak",
    "panipat", "karnal", "hisar", "kota", "ajmer", "bikaner",
    "jalandhar", "patiala", "jammu", "siliguri", "durgapur",
    "asansol", "jamshedpur", "dhanbad", "bilaspur", "raipur",
    "gwalior", "jabalpur", "ujjain", "nashik", "aurangabad",
    "solapur", "kolhapur"
}


def get_city_tier(city: str | None) -> int:
    if not city:
        return 0  # No location filter

    city_lower = city.strip().lower()

    if any(t1 in city_lower for t1 in TIER_1_CITIES):
        return 1
    if any(t2 in city_lower for t2 in TIER_2_CITIES):
        return 2
    if any(t3 in city_lower for t3 in TIER_3_CITIES):
        return 3
    return 4


def is_store_available_in_location(store_name: str, city: str | None) -> bool:
    tier = get_city_tier(city)
    if tier == 0:
        return True

    name = store_name.strip().lower()

    # Tier 1: All stores available
    if tier == 1:
        return True

    # Tier 2: All except Amazon, Flipkart, Swiggy Instamart, and DMart
    if tier == 2:
        excluded = ["amazon", "flipkart", "swiggy", "instamart", "dmart"]
        return not any(k in name for k in excluded)

    # Tier 3: Only Zepto, Blinkit, and JioMart
    if tier == 3:
        allowed = ["zepto", "blinkit", "jiomart"]
        return any(k in name for k in allowed)

    # Tier 4 and lower: None available
    return False


@router.post("/compare")
def compare_cart(
    cart: CartRequest,
    db: Session = Depends(get_db)
):
    stores = db.query(Store).all()
    tier = get_city_tier(cart.city)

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
        "city_tier": f"Tier {tier}" if tier > 0 else "All",
        "pincode": cart.pincode,
        "recommended_store": result[0] if result else None,
        "all_stores": result,
        "unavailable_stores": unavailable_stores
    }