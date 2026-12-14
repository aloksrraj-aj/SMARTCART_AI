import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

function FloatingCartBar() {
    const [count, setCount] = useState(0);
    const navigate = useNavigate();
    const location = useLocation();

    const hiddenRoutes = ["/cart", "/login", "/signup", "/payment"];

    useEffect(() => {
        const updateCount = () => {
            try {
                const items = JSON.parse(localStorage.getItem("cart")) || [];
                setCount(Array.isArray(items) ? items.length : 0);
            } catch {
                setCount(0);
            }
        };

        updateCount();
        const interval = setInterval(updateCount, 500);
        window.addEventListener("storage", updateCount);

        return () => {
            clearInterval(interval);
            window.removeEventListener("storage", updateCount);
        };
    }, [location.pathname]);

    if (count === 0 || hiddenRoutes.includes(location.pathname)) {
        return null;
    }

    return (
        <div
            onClick={() => navigate("/cart")}
            style={{
                position: "fixed",
                bottom: "16px",
                left: "50%",
                transform: "translateX(-50%)",
                width: "90%",
                maxWidth: "420px",
                background: "#355C4A",
                color: "white",
                padding: "12px 18px",
                borderRadius: "14px",
                boxShadow: "0 8px 20px rgba(0,0,0,0.22)",
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                cursor: "pointer",
                zIndex: 999,
            }}
        >
            <span style={{ fontWeight: "600", fontSize: "15px" }}>
                🛒 {count} {count === 1 ? "item" : "items"} in Cart
            </span>

            <span
                style={{
                    background: "white",
                    color: "#355C4A",
                    padding: "6px 12px",
                    borderRadius: "8px",
                    fontWeight: "700",
                    fontSize: "13px",
                }}
            >
                View Cart →
            </span>
        </div>
    );
}

export default FloatingCartBar;