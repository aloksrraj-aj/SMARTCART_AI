import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import toast from "react-hot-toast";

import Navbar from "../components/Navbar";
import Button from "../components/Button";
import api from "../services/api";

function getSafeRemoteImage(url) {
    if (!url || typeof url !== "string" || !url.startsWith("http")) return null;
    const low = url.toLowerCase();
    if (
        low.includes(".gif") ||
        low.includes("wikipedia.org") ||
        low.includes("wikimedia.org")
    ) {
        return null;
    }
    return url;
}

function makeProductSvg(name, brand) {
    const safeName = (name || "Product")
        .slice(0, 20)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
    const safeBrand = (brand || "SmartCart")
        .slice(0, 18)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");

    return (
        "data:image/svg+xml;utf8," +
        encodeURIComponent(
            `<svg xmlns="http://www.w3.org/2000/svg" width="220" height="220"><rect width="220" height="220" rx="16" fill="#EAF3EE"/><text x="50%" y="44%" dominant-baseline="middle" text-anchor="middle" font-family="Arial, sans-serif" font-size="14" font-weight="bold" fill="#5F8D7A">${safeBrand}</text><text x="50%" y="58%" dominant-baseline="middle" text-anchor="middle" font-family="Arial, sans-serif" font-size="16" font-weight="bold" fill="#244234">${safeName}</text></svg>`
        )
    );
}

function ProductDetails() {
    const { id } = useParams();
    const navigate = useNavigate();

    const [product, setProduct] = useState(null);
    const [loading, setLoading] = useState(true);
    const [refreshing, setRefreshing] = useState(false);

    useEffect(() => {
        loadProduct(false);
    }, [id]);

    const loadProduct = async (forceRefresh = false) => {
        try {
            if (forceRefresh) {
                setRefreshing(true);
            } else {
                setLoading(true);
            }
            const response = await api.get(`/products/${id}`, {
                params: { refresh: forceRefresh }
            });
            setProduct(response.data);
            if (forceRefresh) {
                toast.success("Live prices & details updated from Google!");
            }
        } catch (error) {
            console.log(error);
            toast.error("Unable to load product");
        } finally {
            setLoading(false);
            setRefreshing(false);
        }
    };

    const addToCart = () => {
        const token = localStorage.getItem("token");

        if (!token) {
            toast("Please login to add items to your cart.");
            return;
        }

        let cart = JSON.parse(localStorage.getItem("cart")) || [];

        const exists = cart.find((item) => item.id === product.id);

        if (exists) {
            toast.error("Product already in cart");
            return;
        }

        cart.push(product);
        localStorage.setItem("cart", JSON.stringify(cart));
        toast.success("Added to Cart");
    };

    if (loading) {
        return (
            <>
                <Navbar />
                <div style={{ textAlign: "center", marginTop: "100px" }}>
                    <h2>Fetching live Google prices & product details...</h2>
                </div>
            </>
        );
    }

    if (!product || product.message === "Product not found") {
        return (
            <>
                <Navbar />
                <div style={{ textAlign: "center", marginTop: "100px" }}>
                    <h2>Product not found</h2>
                </div>
            </>
        );
    }

    const getStoreLogo = (store) => {
        const name = store.toLowerCase();

        if (name.includes("blinkit")) return "/store-logos/blinkit.png";
        if (name.includes("zepto")) return "/store-logos/zepto.png";
        if (name.includes("jiomart")) return "/store-logos/jiomart.jpeg";
        if (name.includes("bigbasket")) return "/store-logos/bigbasket.png";
        if (name.includes("swiggy")) return "/store-logos/swiggy.jpeg";
        if (name.includes("amazon")) return "/store-logos/amazon.png";
        if (name.includes("flipkart")) return "/store-logos/flipkart.png";
        if (name.includes("dmart")) return "/store-logos/dmart.jpeg";

        return "/store-logos/default.png";
    };

    const remoteImg = getSafeRemoteImage(product.image);

    return (
        <>
            <Navbar />

            <div
                style={{
                    maxWidth: "1100px",
                    width: "92%",
                    margin: "40px auto"
                }}
            >
                <div
                    style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        flexWrap: "wrap",
                        gap: "12px"
                    }}
                >
                    <Button onClick={() => navigate(-1)}>← Back</Button>

                    <button
                        onClick={() => loadProduct(true)}
                        disabled={refreshing}
                        style={{
                            padding: "10px 18px",
                            borderRadius: "10px",
                            border: "1px solid #355C4A",
                            background: "#F3F8F5",
                            color: "#355C4A",
                            fontWeight: "600",
                            cursor: refreshing ? "not-allowed" : "pointer"
                        }}
                    >
                        {refreshing ? "Refreshing from Google..." : "🔄 Refresh Live Google Prices"}
                    </button>
                </div>

                <div
                    style={{
                        background: "#fff",
                        borderRadius: "18px",
                        padding: "30px",
                        marginTop: "20px",
                        boxShadow: "0 10px 25px rgba(0,0,0,.08)"
                    }}
                >
                    <div
                        style={{
                            display: "flex",
                            gap: "40px",
                            flexWrap: "wrap",
                            alignItems: "center"
                        }}
                    >
                        <div
                            style={{
                                flex: "0 0 280px",
                                display: "flex",
                                justifyContent: "center",
                                background: "#F8F9FA",
                                borderRadius: "16px",
                                padding: "20px"
                            }}
                        >
                            <img
                                key={product.id}
                                src={`/images/${product.name}.jpeg`}
                                alt={product.name}
                                onError={(e) => {
                                    const step = e.currentTarget.dataset.step || "0";
                                    if (step === "0" && remoteImg) {
                                        e.currentTarget.dataset.step = "1";
                                        e.currentTarget.src = remoteImg;
                                    } else {
                                        e.currentTarget.onerror = null;
                                        e.currentTarget.src = makeProductSvg(
                                            product.name,
                                            product.brand
                                        );
                                    }
                                }}
                                style={{
                                    width: "240px",
                                    height: "240px",
                                    objectFit: "contain"
                                }}
                            />
                        </div>

                        <div style={{ flex: 1, minWidth: "260px" }}>
                            <span
                                style={{
                                    display: "inline-block",
                                    background: "#E6F4EA",
                                    color: "#1E7E34",
                                    padding: "4px 12px",
                                    borderRadius: "20px",
                                    fontSize: "12px",
                                    fontWeight: "700",
                                    marginBottom: "10px"
                                }}
                            >
                                ✓ Live Google Verified Product & Prices
                            </span>

                            <h1 style={{ color: "#355C4A", margin: "0 0 12px 0" }}>
                                {product.name}
                            </h1>

                            <p style={{ margin: "6px 0", fontSize: "15px" }}>
                                <strong>Brand:</strong> {product.brand}
                            </p>

                            <p style={{ margin: "6px 0", fontSize: "15px" }}>
                                <strong>Pack Size / Unit:</strong> {product.unit}
                            </p>

                            {product.shelf_life && (
                                <p
                                    style={{
                                        margin: "10px 0",
                                        padding: "8px 12px",
                                        background: "#FFFBEB",
                                        border: "1px solid #FDE68A",
                                        borderRadius: "10px",
                                        color: "#92400E",
                                        fontSize: "14px"
                                    }}
                                >
                                    <strong>⏳ Expiry / Shelf Life:</strong> {product.shelf_life}
                                </p>
                            )}

                            <div style={{ marginTop: "20px" }}>
                                <Button onClick={addToCart}>Add to Cart</Button>
                            </div>
                        </div>
                    </div>

                    {/* Actual Product Information & Specs */}
                    <div
                        style={{
                            marginTop: "30px",
                            background: "#F8FAFC",
                            border: "1px solid #E2E8F0",
                            borderRadius: "14px",
                            padding: "20px"
                        }}
                    >
                        <h3 style={{ margin: "0 0 14px 0", color: "#355C4A" }}>
                            📋 Product Details & Specifications
                        </h3>

                        {product.description && (
                            <div style={{ marginBottom: "12px" }}>
                                <strong style={{ color: "#1E293B" }}>About the Product:</strong>
                                <p style={{ margin: "4px 0 0 0", color: "#475569", lineHeight: "1.5" }}>
                                    {product.description}
                                </p>
                            </div>
                        )}

                        <div
                            style={{
                                display: "grid",
                                gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))",
                                gap: "14px",
                                marginTop: "12px"
                            }}
                        >
                            {product.ingredients && (
                                <div
                                    style={{
                                        background: "#FFFFFF",
                                        padding: "12px",
                                        borderRadius: "10px",
                                        border: "1px solid #E2E8F0"
                                    }}
                                >
                                    <div style={{ fontWeight: "700", fontSize: "13px", color: "#355C4A" }}>
                                        🥗 Ingredients
                                    </div>
                                    <div style={{ fontSize: "13px", color: "#475569", marginTop: "4px" }}>
                                        {product.ingredients}
                                    </div>
                                </div>
                            )}

                            {product.storage_instructions && (
                                <div
                                    style={{
                                        background: "#FFFFFF",
                                        padding: "12px",
                                        borderRadius: "10px",
                                        border: "1px solid #E2E8F0"
                                    }}
                                >
                                    <div style={{ fontWeight: "700", fontSize: "13px", color: "#355C4A" }}>
                                        ❄️ Storage Instructions
                                    </div>
                                    <div style={{ fontSize: "13px", color: "#475569", marginTop: "4px" }}>
                                        {product.storage_instructions}
                                    </div>
                                </div>
                            )}

                            {product.country_of_origin && (
                                <div
                                    style={{
                                        background: "#FFFFFF",
                                        padding: "12px",
                                        borderRadius: "10px",
                                        border: "1px solid #E2E8F0"
                                    }}
                                >
                                    <div style={{ fontWeight: "700", fontSize: "13px", color: "#355C4A" }}>
                                        🇮🇳 Country of Origin
                                    </div>
                                    <div style={{ fontSize: "13px", color: "#475569", marginTop: "4px" }}>
                                        {product.country_of_origin}
                                    </div>
                                </div>
                            )}
                        </div>
                    </div>

                    <hr style={{ margin: "32px 0" }} />

                    <h2 style={{ color: "#355C4A", marginBottom: "20px" }}>
                        🏪 Live Store Price Comparison
                    </h2>

                    {!product.stores || product.stores.length === 0 ? (
                        <div style={{ textAlign: "center", color: "#777", padding: "30px" }}>
                            <h3>No stores available</h3>
                        </div>
                    ) : (
                        (product.stores || []).map((store, index) => (
                            <div
                                key={store.store_id}
                                style={{
                                    background: index === 0 ? "#EAF8EC" : "#FFFFFF",
                                    border: "1px solid #E5E7EB",
                                    borderRadius: "12px",
                                    padding: "12px 18px",
                                    marginBottom: "10px",
                                    display: "flex",
                                    justifyContent: "space-between",
                                    alignItems: "center"
                                }}
                            >
                                <div style={{ display: "flex", alignItems: "center", gap: "15px" }}>
                                    <img
                                        src={getStoreLogo(store.store)}
                                        alt={store.store}
                                        style={{
                                            width: "45px",
                                            height: "45px",
                                            objectFit: "contain"
                                        }}
                                    />

                                    <div>
                                        <h4 style={{ margin: 0, color: "#355C4A" }}>
                                            {store.store}
                                        </h4>

                                        <p style={{ margin: "6px 0 0", color: "#666", fontSize: "14px" }}>
                                            Stock: <strong>{store.stock}</strong>
                                        </p>
                                    </div>
                                </div>

                                <div style={{ textAlign: "right" }}>
                                    <h3 style={{ color: "#2E7D32", margin: 0, fontSize: "24px" }}>
                                        ₹ {store.price}
                                    </h3>
                                </div>
                            </div>
                        ))
                    )}
                </div>
            </div>
        </>
    );
}

export default ProductDetails;