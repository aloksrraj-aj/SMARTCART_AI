import { useState } from "react";
import { useNavigate } from "react-router-dom";
import toast from "react-hot-toast";
import api from "../services/api";

const QUICK_PROMPTS = [
    "Puja ka saman lena h",
    "Diwali ki safai karne ka saman",
    "4 logo ke liye paneer banana hai",
    "₹500 ke andar breakfast items batao"
];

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

function makeItemSvg(name, brand) {
    const safeName = (name || "Item")
        .slice(0, 14)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
    const safeBrand = (brand || "SmartCart")
        .slice(0, 12)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");

    return (
        "data:image/svg+xml;utf8," +
        encodeURIComponent(
            `<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80"><rect width="80" height="80" rx="8" fill="#EBF3EF"/><text x="50%" y="42%" dominant-baseline="middle" text-anchor="middle" font-family="Arial, sans-serif" font-size="8" font-weight="bold" fill="#5F8D7A">${safeBrand}</text><text x="50%" y="58%" dominant-baseline="middle" text-anchor="middle" font-family="Arial, sans-serif" font-size="10" font-weight="bold" fill="#244234">${safeName}</text></svg>`
        )
    );
}

function AiGroceryAssistant({ onCatalogUpdated }) {
    const navigate = useNavigate();

    const [prompt, setPrompt] = useState("");
    const [loading, setLoading] = useState(false);
    const [result, setResult] = useState(null);

    const handleAskAI = async (customPrompt) => {
        const finalPrompt = (customPrompt ?? prompt).trim();
        if (!finalPrompt) {
            toast.error("Pehle apni zaroorat ya product likhein");
            return;
        }

        if (customPrompt) {
            setPrompt(customPrompt);
        }

        try {
            setLoading(true);
            const savedPincode = localStorage.getItem("userPincode") || "";
            const { data } = await api.post("/ai/assistant", {
                prompt: finalPrompt,
                pincode: savedPincode
            });
            setResult(data);
            if (onCatalogUpdated) {
                onCatalogUpdated();
            }
        } catch (error) {
            console.error(error);
            toast.error(
                error.response?.data?.detail ||
                "AI Assistant abhi response nahi de pa raha"
            );
        } finally {
            setLoading(false);
        }
    };

    const handleAddSingleItem = (item) => {
        const token = localStorage.getItem("token");
        if (!token) {
            toast("Please login to add items to your cart.");
            return;
        }

        const cart = JSON.parse(localStorage.getItem("cart")) || [];
        const exists = cart.find((c) => c.id === item.id);

        if (exists) {
            toast("Already in cart: " + item.name);
            return;
        }

        cart.push({
            id: item.id,
            name: item.name,
            brand: item.brand,
            image: item.image,
            unit: item.unit,
            category_id: item.category_id,
            quantity: item.quantity || 1
        });

        localStorage.setItem("cart", JSON.stringify(cart));
        toast.success(`${item.name} added to cart!`);
    };

    const handleAddAllAndCompare = () => {
        const token = localStorage.getItem("token");
        if (!token) {
            toast("Please login to add items to your cart.");
            navigate("/login");
            return;
        }

        if (!result?.items?.length) return;

        const cart = JSON.parse(localStorage.getItem("cart")) || [];
        let addedCount = 0;

        result.items.forEach((item) => {
            const exists = cart.find((c) => c.id === item.id);
            if (!exists) {
                cart.push({
                    id: item.id,
                    name: item.name,
                    brand: item.brand,
                    image: item.image,
                    unit: item.unit,
                    category_id: item.category_id,
                    quantity: item.quantity || 1
                });
                addedCount++;
            }
        });

        localStorage.setItem("cart", JSON.stringify(cart));
        toast.success(
            addedCount > 0
                ? `${addedCount} items cart mein add ho gaye!`
                : "Saare items pehle se cart mein hain!"
        );
        navigate("/cart");
    };

    return (
        <div
            style={{
                background: "linear-gradient(135deg, #F3F8F5 0%, #FFFFFF 100%)",
                border: "1px solid #CFE0D7",
                borderRadius: "16px",
                padding: "24px",
                marginBottom: "32px",
                boxShadow: "0 6px 20px rgba(53, 92, 74, 0.08)"
            }}
        >
            <div
                style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    flexWrap: "wrap",
                    gap: "10px",
                    marginBottom: "12px"
                }}
            >
                <h2 style={{ margin: 0, color: "#355C4A", fontSize: "22px" }}>
                    ✨ AI Smart Grocery & Recipe Assistant
                </h2>
                <span
                    style={{
                        background: "#355C4A",
                        color: "#FFF",
                        fontSize: "12px",
                        padding: "4px 12px",
                        borderRadius: "20px",
                        fontWeight: "600"
                    }}
                >
                    Auto Cart + Store Compare
                </span>
            </div>

            <p style={{ margin: "0 0 16px 0", color: "#555", fontSize: "14px" }}>
                Recipe, puja, safai ya budget likhein — AI automatic saman ki list bana kar sabse sasta store compare karega.
            </p>

            {/* Input Bar */}
            <div
                style={{
                    display: "flex",
                    gap: "10px",
                    flexWrap: "wrap",
                    marginBottom: "14px"
                }}
            >
                <input
                    type="text"
                    placeholder='e.g. "Puja ka saman lena h", "4 logo ke liye paneer", ya "₹500 ke andar breakfast"'
                    value={prompt}
                    onChange={(e) => setPrompt(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && handleAskAI()}
                    style={{
                        flex: "1 1 280px",
                        padding: "13px 16px",
                        borderRadius: "10px",
                        border: "1px solid #B8CCC1",
                        fontSize: "15px",
                        outline: "none"
                    }}
                />
                <button
                    onClick={() => handleAskAI()}
                    disabled={loading}
                    style={{
                        padding: "13px 24px",
                        borderRadius: "10px",
                        border: "none",
                        background: "#355C4A",
                        color: "#FFF",
                        fontWeight: "600",
                        fontSize: "15px",
                        cursor: loading ? "not-allowed" : "pointer"
                    }}
                >
                    {loading ? "Thinking..." : "Ask AI ✨"}
                </button>
            </div>

            {/* Quick Suggestion Chips */}
            <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
                {QUICK_PROMPTS.map((chip) => (
                    <button
                        key={chip}
                        onClick={() => handleAskAI(chip)}
                        disabled={loading}
                        style={{
                            padding: "6px 12px",
                            borderRadius: "16px",
                            border: "1px solid #C5D8CE",
                            background: "#FFFFFF",
                            color: "#355C4A",
                            fontSize: "13px",
                            cursor: "pointer"
                        }}
                    >
                        {chip}
                    </button>
                ))}
            </div>

            {/* AI Result Box (100% Native App Items) */}
            {result && (
                <div
                    style={{
                        marginTop: "22px",
                        paddingTop: "20px",
                        borderTop: "1px solid #DCE7E1"
                    }}
                >
                    <div
                        style={{
                            display: "flex",
                            justifyContent: "space-between",
                            alignItems: "center",
                            flexWrap: "wrap",
                            gap: "12px",
                            marginBottom: "14px"
                        }}
                    >
                        <div>
                            <h3 style={{ margin: 0, color: "#244234" }}>
                                {result.title}
                            </h3>
                            <p style={{ margin: "4px 0 0 0", color: "#555", fontSize: "14px" }}>
                                {result.summary}
                            </p>
                        </div>

                        {result.cheapest_store && (
                            <div
                                style={{
                                    background: "#E6F4EA",
                                    border: "1px solid #A8DAB5",
                                    padding: "10px 16px",
                                    borderRadius: "12px"
                                }}
                            >
                                <div style={{ fontSize: "12px", color: "#1E7E34", fontWeight: "700" }}>
                                    🏆 CHEAPEST STORE FOR THIS BASKET
                                </div>
                                <div style={{ fontSize: "16px", fontWeight: "700", color: "#155724" }}>
                                    {result.cheapest_store.store_name}: ₹{result.cheapest_store.total_price}
                                    {result.cheapest_store.savings > 0 && (
                                        <span style={{ fontSize: "13px", marginLeft: "8px" }}>
                                            (Save ₹{result.cheapest_store.savings})
                                        </span>
                                    )}
                                </div>
                            </div>
                        )}
                    </div>

                    {result.items?.length > 0 && (
                        <>
                            <div
                                style={{
                                    display: "grid",
                                    gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
                                    gap: "12px",
                                    marginBottom: "18px"
                                }}
                            >
                                {result.items.map((item) => {
                                    const remoteImg = getSafeRemoteImage(item.image);

                                    return (
                                        <div
                                            key={item.id}
                                            onClick={() => navigate(`/product/${item.id}`)}
                                            style={{
                                                background: "#FFFFFF",
                                                border: "1px solid #E2E8E5",
                                                borderRadius: "12px",
                                                padding: "14px",
                                                cursor: "pointer",
                                                display: "flex",
                                                flexDirection: "column",
                                                justifyContent: "space-between"
                                            }}
                                        >
                                            <div>
                                                <div
                                                    style={{
                                                        height: "90px",
                                                        display: "flex",
                                                        justifyContent: "center",
                                                        alignItems: "center",
                                                        background: "#F8FAF9",
                                                        borderRadius: "8px",
                                                        marginBottom: "10px"
                                                    }}
                                                >
                                                    <img
                                                        key={item.id}
                                                        src={`/images/${item.name}.jpeg`}
                                                        alt={item.name}
                                                        loading="lazy"
                                                        onError={(e) => {
                                                            const step = e.currentTarget.dataset.step || "0";
                                                            if (step === "0" && remoteImg) {
                                                                e.currentTarget.dataset.step = "1";
                                                                e.currentTarget.src = remoteImg;
                                                            } else {
                                                                e.currentTarget.onerror = null;
                                                                e.currentTarget.src = makeItemSvg(
                                                                    item.name,
                                                                    item.brand
                                                                );
                                                            }
                                                        }}
                                                        style={{
                                                            width: "76px",
                                                            height: "76px",
                                                            objectFit: "contain"
                                                        }}
                                                    />
                                                </div>

                                                <div style={{ fontWeight: "600", color: "#222", fontSize: "15px" }}>
                                                    {item.name}
                                                </div>
                                                <div style={{ fontSize: "12px", color: "#666", marginTop: "2px" }}>
                                                    {item.brand} • {item.unit} × {item.quantity}
                                                </div>
                                                <div
                                                    style={{
                                                        marginTop: "6px",
                                                        fontWeight: "700",
                                                        color: "#355C4A",
                                                        fontSize: "15px"
                                                    }}
                                                >
                                                    From ₹{item.min_price}
                                                </div>
                                            </div>

                                            <button
                                                onClick={(e) => {
                                                    e.stopPropagation();
                                                    handleAddSingleItem(item);
                                                }}
                                                style={{
                                                    marginTop: "10px",
                                                    padding: "7px 12px",
                                                    borderRadius: "8px",
                                                    border: "1px solid #355C4A",
                                                    background: "#F5F9F7",
                                                    color: "#355C4A",
                                                    fontWeight: "600",
                                                    fontSize: "13px",
                                                    cursor: "pointer"
                                                }}
                                            >
                                                + Add to Cart
                                            </button>
                                        </div>
                                    );
                                })}
                            </div>

                            {result.store_comparison?.length > 0 && (
                                <div
                                    style={{
                                        display: "flex",
                                        gap: "10px",
                                        flexWrap: "wrap",
                                        marginBottom: "16px"
                                    }}
                                >
                                    {result.store_comparison.map((st, idx) => (
                                        <div
                                            key={st.store_name}
                                            style={{
                                                padding: "8px 14px",
                                                borderRadius: "10px",
                                                background: idx === 0 ? "#355C4A" : "#F1F3F2",
                                                color: idx === 0 ? "#FFF" : "#333",
                                                fontSize: "13px",
                                                fontWeight: "600"
                                            }}
                                        >
                                            {st.store_name}: ₹{st.total_price} ({st.matched_count}/{result.items.length} items)
                                        </div>
                                    ))}
                                </div>
                            )}

                            <button
                                onClick={handleAddAllAndCompare}
                                style={{
                                    width: "100%",
                                    padding: "13px",
                                    borderRadius: "10px",
                                    border: "none",
                                    background: "#355C4A",
                                    color: "#FFF",
                                    fontWeight: "700",
                                    fontSize: "15px",
                                    cursor: "pointer"
                                }}
                            >
                                🛒 Add All {result.items.length} Items to Cart & Compare Stores
                            </button>
                        </>
                    )}
                </div>
            )}
        </div>
    );
}

export default AiGroceryAssistant;