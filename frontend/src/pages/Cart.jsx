import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import toast from "react-hot-toast";

import Navbar from "../components/Navbar";
import Button from "../components/Button";
import api from "../services/api";

function Cart() {
    const navigate = useNavigate();

    const [cart, setCart] = useState([]);
    const [comparison, setComparison] = useState([]);
    const [unavailableStores, setUnavailableStores] = useState([]);
    const [hasCompared, setHasCompared] = useState(false);
    const [comparing, setComparing] = useState(false);
    const [loadingStore, setLoadingStore] = useState(null);

    const [pincode, setPincode] = useState("");
    const [locationInfo, setLocationInfo] = useState(null);
    const [checkingPincode, setCheckingPincode] = useState(false);

    useEffect(() => {
        loadCart();
        const savedLoc = JSON.parse(localStorage.getItem("userLocation"));
        if (savedLoc) {
            setLocationInfo(savedLoc);
            setPincode(savedLoc.pincode || "");
        }
    }, []);

    const loadCart = async () => {
        const items = JSON.parse(localStorage.getItem("cart")) || [];
        setCart(items);

        // Sync latest product images/details from backend if any cart item is missing a photo
        if (items.length > 0 && items.some((it) => !it.image)) {
            try {
                const res = await api.get("/products");
                const latestMap = new Map(
                    (res.data || []).map((p) => [p.id, p])
                );
                let changed = false;
                const syncedItems = items.map((it) => {
                    const fresh = latestMap.get(it.id);
                    if (fresh && fresh.image && fresh.image !== it.image) {
                        changed = true;
                        return {
                            ...it,
                            image: fresh.image,
                            brand: fresh.brand || it.brand,
                            unit: fresh.unit || it.unit,
                        };
                    }
                    return it;
                });
                if (changed) {
                    localStorage.setItem("cart", JSON.stringify(syncedItems));
                    setCart(syncedItems);
                }
            } catch (err) {
                console.log(err);
            }
        }
    };

    const checkPincode = async () => {
        const cleanPin = pincode.trim();
        if (!/^\d{6}$/.test(cleanPin)) {
            toast.error("Please enter a valid 6-digit pincode");
            return;
        }

        try {
            setCheckingPincode(true);
            const res = await fetch(`https://api.postalpincode.in/pincode/${cleanPin}`);
            const data = await res.json();

            if (data?.[0]?.Status === "Success" && data[0].PostOffice?.length > 0) {
                const po = data[0].PostOffice[0];
                const loc = {
                    pincode: cleanPin,
                    area: po.Name,
                    city: po.District || po.Division || po.Name,
                    state: po.State,
                };
                setLocationInfo(loc);
                localStorage.setItem("userLocation", JSON.stringify(loc));
                setComparison([]);
                setUnavailableStores([]);
                setHasCompared(false);
                toast.success(`Location set to ${loc.city} (${cleanPin})`);
            } else {
                toast.error("Invalid pincode. Please check and try again.");
            }
        } catch (error) {
            console.error(error);
            toast.error("Unable to verify pincode right now");
        } finally {
            setCheckingPincode(false);
        }
    };

    const clearLocation = () => {
        localStorage.removeItem("userLocation");
        setLocationInfo(null);
        setPincode("");
        setComparison([]);
        setUnavailableStores([]);
        setHasCompared(false);
        toast.success("Location filter cleared");
    };

    const removeFromCart = (id) => {
        const updatedCart = cart.filter((item) => item.id !== id);
        localStorage.setItem("cart", JSON.stringify(updatedCart));
        setCart(updatedCart);
        setComparison([]);
        setUnavailableStores([]);
        setHasCompared(false);
        toast.success("Product removed");
    };

    const compareCart = async () => {
        if (cart.length === 0) {
            toast.error("Your cart is empty");
            return;
        }

        try {
            setComparing(true);
            const productIds = cart.map((item) => item.id);

            // Sync live Google prices & photos for cart items
            await api.post("/ai/refresh-products-live", {
                product_ids: productIds,
            }).catch(() => {});

            await loadCart();

            const response = await api.post("/cart/compare", {
                products: productIds,
                pincode: locationInfo?.pincode || null,
                city: locationInfo?.city || null,
            });

            setComparison(response.data.all_stores || []);
            setUnavailableStores(response.data.unavailable_stores || []);
            setHasCompared(true);
            toast.success("Live Google comparison completed");
        } catch (error) {
            console.log(error);
            toast.error("Unable to compare cart");
        } finally {
            setComparing(false);
        }
    };

    const placeOrder = async (store) => {
        try {
            setLoadingStore(store.store_id);

            const items = cart.map((product) => ({
                product_id: product.id,
                quantity: 1,
            }));

            const response = await api.post("/orders/place", {
                store_id: store.store_id,
                items,
            });

            toast.success(`Order placed with ${response.data.store}`);

            localStorage.removeItem("cart");
            setCart([]);
            setComparison([]);
            setUnavailableStores([]);
            setHasCompared(false);

            navigate("/payment", {
                state: {
                    totalAmount: store.total,
                    store: response.data.store,
                },
            });
        } catch (error) {
            console.log(error);
            toast.error(error.response?.data?.detail || "Unable to place order");
        } finally {
            setLoadingStore(null);
        }
    };

    const getStoreLogo = (storeName) => {
        const name = storeName.toLowerCase();

        if (name.includes("blinkit")) return "/store-logos/blinkit.png";
        if (name.includes("zepto")) return "/store-logos/zepto.png";
        if (name.includes("jiomart")) return "/store-logos/jiomart.jpeg";
        if (name.includes("bigbasket")) return "/store-logos/bigbasket.png";
        if (name.includes("swiggy")) return "/store-logos/swiggy.jpeg";
        if (name.includes("dmart")) return "/store-logos/dmart.jpeg";
        if (name.includes("amazon")) return "/store-logos/amazon.png";
        if (name.includes("flipkart")) return "/store-logos/flipkart.png";

        return "/store-logos/default.png";
    };

    return (
        <>
            <Navbar />

            <div
                style={{
                    maxWidth: "1200px",
                    width: "92%",
                    margin: "30px auto 60px",
                }}
            >
                <div style={{ textAlign: "center", marginBottom: "25px" }}>
                    <h1
                        style={{
                            color: "#355C4A",
                            marginBottom: "8px",
                            fontSize: "34px",
                        }}
                    >
                        🛒 My Cart
                    </h1>

                    <p style={{ color: "#666", fontSize: "16px", margin: 0 }}>
                        {cart.length} Product(s) in your cart
                    </p>
                </div>

                {/* Location / Pincode Selector */}
                <div
                    style={{
                        background: "#F3F7F5",
                        border: "1px solid #D1E2DA",
                        borderRadius: "14px",
                        padding: "16px",
                        marginBottom: "28px",
                        maxWidth: "600px",
                        marginLeft: "auto",
                        marginRight: "auto",
                    }}
                >
                    <div
                        style={{
                            fontWeight: "600",
                            color: "#355C4A",
                            marginBottom: "10px",
                            fontSize: "15px",
                        }}
                    >
                        📍 Delivery Location (Only available stores will be shown)
                    </div>

                    <div style={{ display: "flex", gap: "10px", flexWrap: "wrap" }}>
                        <input
                            type="text"
                            maxLength={6}
                            value={pincode}
                            onChange={(e) => setPincode(e.target.value.replace(/\D/g, ""))}
                            placeholder="Enter 6-digit Pincode (e.g. 250001)"
                            style={{
                                flex: 1,
                                minWidth: "180px",
                                padding: "10px 14px",
                                borderRadius: "10px",
                                border: "1px solid #CBD5E1",
                                fontSize: "15px",
                                outline: "none",
                            }}
                        />

                        <button
                            onClick={checkPincode}
                            disabled={checkingPincode}
                            style={{
                                background: "#5F8D7A",
                                color: "white",
                                border: "none",
                                padding: "10px 18px",
                                borderRadius: "10px",
                                fontWeight: "600",
                                cursor: "pointer",
                            }}
                        >
                            {checkingPincode ? "Checking..." : "Check"}
                        </button>
                    </div>

                    {locationInfo && (
                        <div
                            style={{
                                marginTop: "10px",
                                display: "flex",
                                justifyContent: "space-between",
                                alignItems: "center",
                                flexWrap: "wrap",
                                gap: "8px",
                                fontSize: "14px",
                                color: "#166534",
                            }}
                        >
                            <span>
                                ✅ Showing stores for{" "}
                                <strong>
                                    {locationInfo.area}, {locationInfo.city} ({locationInfo.pincode})
                                </strong>
                            </span>
                            <button
                                onClick={clearLocation}
                                style={{
                                    background: "transparent",
                                    border: "none",
                                    color: "#DC2626",
                                    fontWeight: "600",
                                    cursor: "pointer",
                                    fontSize: "13px",
                                }}
                            >
                                Clear
                            </button>
                        </div>
                    )}
                </div>

                {cart.length === 0 ? (
                    <div
                        style={{
                            textAlign: "center",
                            marginTop: "60px",
                            color: "#777",
                        }}
                    >
                        <h1 style={{ fontSize: "60px", margin: 0 }}>🛒</h1>
                        <h2>Your cart is empty</h2>
                        <p>Add products from the Home page to begin comparing prices.</p>
                    </div>
                ) : (
                    <div
                        style={{
                            display: "grid",
                            gridTemplateColumns: "repeat(auto-fit,minmax(240px,1fr))",
                            gap: "20px",
                        }}
                    >
                        {cart.map((product) => {
                            const imgSrc =
                                product.image && product.image.startsWith("http")
                                    ? product.image
                                    : `/images/${product.name}.jpeg`;

                            return (
                                <div
                                    key={product.id}
                                    onClick={() => navigate(`/product/${product.id}`)}
                                    style={{
                                        background: "#FFFFFF",
                                        borderRadius: "16px",
                                        padding: "18px",
                                        border: "1px solid #E5E7EB",
                                        boxShadow: "0 6px 15px rgba(0,0,0,0.08)",
                                        cursor: "pointer",
                                    }}
                                >
                                    <div
                                        style={{
                                            display: "flex",
                                            alignItems: "center",
                                            gap: "18px",
                                        }}
                                    >
                                        <img
                                            src={imgSrc}
                                            alt={product.name}
                                            onError={(e) => {
                                                const step = e.currentTarget.dataset.step || "0";
                                                if (step === "0" && product.image && product.image.startsWith("http")) {
                                                    e.currentTarget.dataset.step = "1";
                                                    e.currentTarget.src = `/images/${product.name}.jpeg`;
                                                } else {
                                                    e.currentTarget.onerror = null;
                                                    const safeLabel = (product.name || "Item")
                                                        .slice(0, 14)
                                                        .replace(/&/g, "&amp;")
                                                        .replace(/</g, "&lt;")
                                                        .replace(/>/g, "&gt;");
                                                    e.currentTarget.src =
                                                        "data:image/svg+xml;utf8," +
                                                        encodeURIComponent(
                                                            `<svg xmlns="http://www.w3.org/2000/svg" width="90" height="90"><rect width="90" height="90" rx="10" fill="#EBF3EF"/><text x="50%" y="52%" dominant-baseline="middle" text-anchor="middle" font-family="Arial, sans-serif" font-size="11" font-weight="bold" fill="#355C4A">${safeLabel}</text></svg>`
                                                        );
                                                }
                                            }}
                                            style={{
                                                width: "90px",
                                                height: "90px",
                                                objectFit: "contain",
                                                borderRadius: "10px",
                                                background: "#F8F8F8",
                                                padding: "5px",
                                            }}
                                        />

                                        <div style={{ flex: 1 }}>
                                            <h2
                                                style={{
                                                    margin: 0,
                                                    color: "#355C4A",
                                                    fontSize: "20px",
                                                }}
                                            >
                                                {product.name}
                                            </h2>

                                            <p style={{ marginTop: "8px", color: "#666", marginBottom: "4px" }}>
                                                <strong>Brand:</strong> {product.brand}
                                            </p>

                                            <p style={{ marginTop: "4px", color: "#666", marginBottom: "10px" }}>
                                                <strong>Unit:</strong> {product.unit}
                                            </p>

                                            <div
                                                onClick={(e) => e.stopPropagation()}
                                                style={{ display: "inline-block" }}
                                            >
                                                <Button onClick={() => removeFromCart(product.id)}>
                                                    Remove
                                                </Button>
                                            </div>
                                        </div>
                                    </div>
                                </div>
                            );
                        })}
                    </div>
                )}

                {cart.length > 0 && (
                    <div style={{ marginTop: "35px" }}>
                        <Button fullWidth onClick={compareCart} disabled={comparing}>
                            {comparing ? "Fetching Live Google Prices..." : "Compare My Cart"}
                        </Button>
                    </div>
                )}

                {comparison.length > 0 && (
                    <div style={{ marginTop: "45px" }}>
                        <h2
                            style={{
                                color: "#355C4A",
                                textAlign: "center",
                                marginBottom: "22px",
                            }}
                        >
                            🏆 Store Comparison
                            {locationInfo ? ` (${locationInfo.city})` : ""}
                        </h2>

                        {comparison.map((store, index) => (
                            <div
                                key={store.store_id}
                                style={{
                                    background: index === 0 ? "#ECFDF5" : "#FFFFFF",
                                    border:
                                        index === 0
                                            ? "2px solid #22C55E"
                                            : "1px solid #E5E7EB",
                                    borderRadius: "18px",
                                    padding: "20px",
                                    marginBottom: "16px",
                                    display: "flex",
                                    justifyContent: "space-between",
                                    alignItems: "center",
                                    boxShadow: "0 5px 12px rgba(0,0,0,0.08)",
                                }}
                            >
                                <div
                                    style={{
                                        display: "flex",
                                        alignItems: "center",
                                        gap: "15px",
                                    }}
                                >
                                    <img
                                        src={getStoreLogo(store.store)}
                                        alt={store.store}
                                        style={{
                                            width: "50px",
                                            height: "50px",
                                            objectFit: "contain",
                                        }}
                                    />

                                    <div>
                                        <h3 style={{ margin: 0, color: "#355C4A" }}>
                                            {store.store}
                                        </h3>

                                        {index === 0 && (
                                            <span
                                                style={{
                                                    color: "#16A34A",
                                                    fontWeight: "bold",
                                                    fontSize: "14px",
                                                }}
                                            >
                                                🏆 Best Price
                                            </span>
                                        )}
                                    </div>
                                </div>

                                <div style={{ textAlign: "right" }}>
                                    <h2 style={{ margin: 0, color: "#16A34A" }}>
                                        ₹{store.total}
                                    </h2>

                                    <Button
                                        onClick={() => placeOrder(store)}
                                        disabled={loadingStore === store.store_id}
                                    >
                                        {loadingStore === store.store_id
                                            ? "Placing..."
                                            : "Place Order"}
                                    </Button>
                                </div>
                            </div>
                        ))}

                        {unavailableStores.length > 0 && (
                            <div
                                style={{
                                    marginTop: "16px",
                                    padding: "12px 16px",
                                    background: "#FEF2F2",
                                    border: "1px solid #FECACA",
                                    borderRadius: "12px",
                                    color: "#991B1B",
                                    fontSize: "14px",
                                }}
                            >
                                <strong>Not available in {locationInfo?.city}:</strong>{" "}
                                {unavailableStores.join(", ")}
                            </div>
                        )}
                    </div>
                )}

                {hasCompared && comparison.length === 0 && (
                    <div
                        style={{
                            marginTop: "35px",
                            padding: "24px",
                            background: "#FEF2F2",
                            border: "1px solid #FECACA",
                            borderRadius: "16px",
                            textAlign: "center",
                            color: "#991B1B",
                        }}
                    >
                        <h3 style={{ margin: "0 0 8px 0" }}>
                            🚫 No Quick-Commerce Stores Available
                        </h3>
                        <p style={{ margin: 0, fontSize: "15px" }}>
                            Quick-commerce delivery is not available in{" "}
                            <strong>{locationInfo?.city || "this location"}</strong> yet.
                        </p>
                    </div>
                )}
            </div>
        </>
    );
}

export default Cart;