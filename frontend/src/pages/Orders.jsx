import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import toast from "react-hot-toast";
import Navbar from "../components/Navbar";
import api from "../services/api";

function Orders() {
    const [orders, setOrders] = useState([]);
    const [loading, setLoading] = useState(true);
    const navigate = useNavigate();

    useEffect(() => {
        fetchOrders();
    }, []);

    const fetchOrders = async () => {
        try {
            const response = await api.get("/orders/my-orders");
            setOrders(response.data || []);
        } catch (error) {
            console.error(error);
            toast.error("Unable to load order history");
        } finally {
            setLoading(false);
        }
    };

    const handleOrderAgain = (order) => {
        if (!order.items || order.items.length === 0) {
            toast.error("No items found in this order");
            return;
        }

        const existingCart = JSON.parse(localStorage.getItem("cart")) || [];
        const updatedCart = [...existingCart];

        order.items.forEach((item) => {
            const alreadyInCart = updatedCart.some(
                (cartItem) => cartItem.id === item.product_id
            );

            if (!alreadyInCart) {
                updatedCart.push({
                    id: item.product_id,
                    name: item.product_name,
                    brand: item.brand || "—",
                    unit: item.unit || "—",
                });
            }
        });

        localStorage.setItem("cart", JSON.stringify(updatedCart));
        toast.success("Items added to cart!");
        navigate("/cart");
    };

    return (
        <>
            <Navbar />

            <div
                style={{
                    maxWidth: "900px",
                    width: "92%",
                    margin: "30px auto 90px",
                }}
            >
                <div style={{ textAlign: "center", marginBottom: "28px" }}>
                    <h1 style={{ color: "#355C4A", marginBottom: "8px", fontSize: "32px" }}>
                        📦 My Orders
                    </h1>
                    <p style={{ color: "#666", margin: 0 }}>
                        Your past grocery orders and receipts
                    </p>
                </div>

                {loading ? (
                    <p style={{ textAlign: "center", color: "#666" }}>
                        Loading your orders...
                    </p>
                ) : orders.length === 0 ? (
                    <div
                        style={{
                            textAlign: "center",
                            marginTop: "60px",
                            color: "#777",
                        }}
                    >
                        <h1 style={{ fontSize: "50px", margin: 0 }}>📦</h1>
                        <h2>No orders yet</h2>
                        <p>When you place an order from your cart, it will appear here.</p>
                    </div>
                ) : (
                    <div style={{ display: "flex", flexDirection: "column", gap: "18px" }}>
                        {orders.map((order) => (
                            <div
                                key={order.id}
                                style={{
                                    background: "#FFFFFF",
                                    borderRadius: "16px",
                                    padding: "18px",
                                    border: "1px solid #E5E7EB",
                                    boxShadow: "0 4px 12px rgba(0,0,0,0.06)",
                                }}
                            >
                                <div
                                    style={{
                                        display: "flex",
                                        justifyContent: "space-between",
                                        alignItems: "center",
                                        borderBottom: "1px solid #F3F4F6",
                                        paddingBottom: "12px",
                                        marginBottom: "12px",
                                        flexWrap: "wrap",
                                        gap: "8px",
                                    }}
                                >
                                    <div>
                                        <h3 style={{ margin: 0, color: "#355C4A" }}>
                                            {order.store_name || "Store"}
                                        </h3>
                                        <small style={{ color: "#6B7280" }}>
                                            Order #{order.id}
                                            {order.created_at
                                                ? ` • ${new Date(order.created_at).toLocaleString()}`
                                                : ""}
                                        </small>
                                    </div>

                                    <div style={{ textAlign: "right" }}>
                                        <span
                                            style={{
                                                display: "inline-block",
                                                background: "#ECFDF5",
                                                color: "#16A34A",
                                                padding: "4px 10px",
                                                borderRadius: "20px",
                                                fontSize: "12px",
                                                fontWeight: "600",
                                                marginBottom: "4px",
                                            }}
                                        >
                                            {order.status || "Placed"}
                                        </span>
                                        <h3 style={{ margin: 0, color: "#16A34A" }}>
                                            ₹{order.total_amount}
                                        </h3>
                                    </div>
                                </div>

                                {order.items && order.items.length > 0 && (
                                    <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
                                        {order.items.map((item, idx) => (
                                            <div
                                                key={idx}
                                                style={{
                                                    display: "flex",
                                                    justifyContent: "space-between",
                                                    fontSize: "14px",
                                                    color: "#374151",
                                                }}
                                            >
                                                <span>
                                                    {item.product_name} × {item.quantity}
                                                </span>
                                                <strong>₹{item.subtotal}</strong>
                                            </div>
                                        ))}
                                    </div>
                                )}

                                <div
                                    style={{
                                        marginTop: "14px",
                                        paddingTop: "12px",
                                        borderTop: "1px solid #F3F4F6",
                                        display: "flex",
                                        justifyContent: "flex-end",
                                    }}
                                >
                                    <button
                                        onClick={() => handleOrderAgain(order)}
                                        style={{
                                            background: "#5F8D7A",
                                            color: "white",
                                            border: "none",
                                            padding: "9px 16px",
                                            borderRadius: "10px",
                                            fontWeight: "600",
                                            fontSize: "14px",
                                            cursor: "pointer",
                                        }}
                                    >
                                        🔄 Order Again
                                    </button>
                                </div>
                            </div>
                        ))}
                    </div>
                )}
            </div>
        </>
    );
}

export default Orders;