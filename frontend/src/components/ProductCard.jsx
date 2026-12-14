import Button from "./Button";

function getSafeRemoteImage(url) {
    if (!url || typeof url !== "string" || !url.startsWith("http")) return null;
    const low = url.toLowerCase();
    if (low.includes(".gif") || low.includes("wikipedia.org") || low.includes("wikimedia.org")) {
        return null;
    }
    return url;
}

function makeProductSvg(name, brand) {
    const safeName = (name || "Product").slice(0, 18).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    const safeBrand = (brand || "SmartCart").slice(0, 16).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    return (
        "data:image/svg+xml;utf8," +
        encodeURIComponent(
            `<svg xmlns="http://www.w3.org/2000/svg" width="140" height="140"><rect width="140" height="140" rx="14" fill="#EAF3EE"/><text x="50%" y="44%" dominant-baseline="middle" text-anchor="middle" font-family="Arial, sans-serif" font-size="11" font-weight="bold" fill="#5F8D7A">${safeBrand}</text><text x="50%" y="60%" dominant-baseline="middle" text-anchor="middle" font-family="Arial, sans-serif" font-size="12" font-weight="bold" fill="#244234">${safeName}</text></svg>`
        )
    );
}

function ProductCard({ product, onCompare, onAddToCart }) {
    const remoteImg = getSafeRemoteImage(product.image);

    return (
        <div
            onClick={onCompare}
            style={{
                background: "#fff",
                borderRadius: "16px",
                padding: "16px",
                border: "1px solid #E5E7EB",
                boxShadow: "0 4px 12px rgba(0,0,0,0.08)",
                cursor: "pointer",
                transition: "0.25s",
                display: "flex",
                flexDirection: "column",
                justifyContent: "space-between",
                minHeight: "360px"
            }}
            onMouseEnter={(e) => {
                e.currentTarget.style.transform = "translateY(-4px)";
                e.currentTarget.style.boxShadow =
                    "0 10px 22px rgba(0,0,0,0.12)";
            }}
            onMouseLeave={(e) => {
                e.currentTarget.style.transform = "translateY(0)";
                e.currentTarget.style.boxShadow =
                    "0 4px 12px rgba(0,0,0,0.08)";
            }}
        >
            <div>
                <div
                    style={{
                        height: "170px",
                        display: "flex",
                        justifyContent: "center",
                        alignItems: "center",
                        background: "#F8F8F8",
                        borderRadius: "12px",
                        marginBottom: "15px"
                    }}
                >
                    <img
                        key={product.id}
                        src={`/images/${product.name}.jpeg`}
                        alt={product.name}
                        loading="lazy"
                        onError={(e) => {
                            const step = e.currentTarget.dataset.step || "0";
                            if (step === "0" && remoteImg) {
                                e.currentTarget.dataset.step = "1";
                                e.currentTarget.src = remoteImg;
                            } else {
                                e.currentTarget.onerror = null;
                                e.currentTarget.src = makeProductSvg(product.name, product.brand);
                            }
                        }}
                        style={{
                            width: "140px",
                            height: "140px",
                            objectFit: "contain"
                        }}
                    />
                </div>

                <h3
                    style={{
                        color: "#355C4A",
                        margin: "0 0 8px",
                        fontSize: "18px",
                        minHeight: "48px"
                    }}
                >
                    {product.name}
                </h3>

                <p style={{ color: "#777", margin: "0" }}>
                    {product.brand}
                </p>

                <p style={{ color: "#999", marginTop: "6px", fontSize: "14px" }}>
                    {product.unit}
                </p>

                <div
                    style={{
                        marginTop: "12px",
                        display: "inline-block",
                        background: "#E9F8EE",
                        color: "#2E7D32",
                        padding: "6px 12px",
                        borderRadius: "20px",
                        fontSize: "12px",
                        fontWeight: 600
                    }}
                >
                    Compare live prices
                </div>
            </div>

            <div style={{ marginTop: "18px" }}>
                <Button
                    fullWidth
                    onClick={(e) => {
                        e.stopPropagation();
                        onAddToCart();
                    }}
                >
                    Add to Cart
                </Button>
            </div>
        </div>
    );
}
export default ProductCard;