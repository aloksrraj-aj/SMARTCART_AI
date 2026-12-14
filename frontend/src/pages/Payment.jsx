import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import toast from "react-hot-toast";

import Navbar from "../components/Navbar";
import Button from "../components/Button";
import api from "../services/api";
import colors from "../styles/colors";
import theme from "../styles/theme";

const loadRazorpayScript = () => {
    return new Promise((resolve) => {
        if (window.Razorpay) {
            resolve(true);
            return;
        }
        const script = document.createElement("script");
        script.src = "https://checkout.razorpay.com/v1/checkout.js";
        script.onload = () => resolve(true);
        script.onerror = () => resolve(false);
        document.body.appendChild(script);
    });
};

function Payment() {
    const navigate = useNavigate();
    const location = useLocation();

    const totalAmount = location.state?.totalAmount || 0;
    const store = location.state?.store || "SmartCart AI";

    const [paymentMethod, setPaymentMethod] = useState("RAZORPAY");
    const [loading, setLoading] = useState(false);

    const handleRazorpayPayment = async () => {
        try {
            setLoading(true);

            const scriptLoaded = await loadRazorpayScript();
            if (!scriptLoaded) {
                toast.error("Unable to load Razorpay Checkout. Check internet connection.");
                return;
            }

            // 1. Create Razorpay Order on Backend
            const { data } = await api.post("/payment/create-order", {
                amount: totalAmount,
                store_name: store,
            });

            // 2. Open Razorpay Checkout Popup
            const options = {
                key: data.key_id,
                amount: data.amount,
                currency: data.currency,
                name: "SmartCart AI",
                description: `Grocery Order - ${store}`,
                order_id: data.order_id,
                prefill: {
                    name: data.user?.name || "",
                    email: data.user?.email || "",
                    contact: data.user?.contact || "",
                },
                theme: {
                    color: "#355C4A",
                },
                handler: async function (response) {
                    try {
                        // 3. Verify Signature on Backend
                        await api.post("/payment/verify", {
                            razorpay_order_id: response.razorpay_order_id,
                            razorpay_payment_id: response.razorpay_payment_id,
                            razorpay_signature: response.razorpay_signature,
                        });

                        toast.success("Payment Successful & Verified!");
                        setTimeout(() => {
                            navigate("/orders");
                        }, 1000);
                    } catch (err) {
                        toast.error(
                            err.response?.data?.detail || "Payment verification failed"
                        );
                    }
                },
                modal: {
                    ondismiss: function () {
                        toast.error("Payment cancelled");
                    },
                },
            };

            const rzp = new window.Razorpay(options);
            rzp.on("payment.failed", function (response) {
                toast.error(response.error?.description || "Payment failed");
            });
            rzp.open();
        } catch (error) {
            console.error(error);
            toast.error(
                error.response?.data?.detail || "Unable to initiate Razorpay payment"
            );
        } finally {
            setLoading(false);
        }
    };

    const handlePayment = () => {
        if (!totalAmount || totalAmount <= 0) {
            toast.error("Invalid order amount");
            navigate("/cart");
            return;
        }

        if (!paymentMethod) {
            toast.error("Please select a payment method");
            return;
        }

        if (paymentMethod === "COD") {
            toast.success("Order confirmed with Cash on Delivery!");
            setTimeout(() => {
                navigate("/orders");
            }, 1000);
            return;
        }

        handleRazorpayPayment();
    };

    return (
        <>
            <Navbar />

            <div
                style={{
                    maxWidth: "600px",
                    width: "92%",
                    margin: "40px auto",
                }}
            >
                <div
                    style={{
                        background: "#FFFFFF",
                        padding: "35px",
                        borderRadius: theme.borderRadius,
                        boxShadow: theme.shadow,
                        border: "1px solid #E8ECEB",
                    }}
                >
                    <h1
                        style={{
                            color: colors.primary,
                            textAlign: "center",
                            marginBottom: "15px",
                        }}
                    >
                        💳 Payment
                    </h1>

                    <p
                        style={{
                            textAlign: "center",
                            color: "#666",
                            marginBottom: "30px",
                        }}
                    >
                        Complete your order payment securely
                    </p>

                    <div
                        style={{
                            background: "#F6F8F7",
                            padding: "18px",
                            borderRadius: "12px",
                            marginBottom: "25px",
                        }}
                    >
                        <h2
                            style={{
                                margin: 0,
                                color: colors.primary,
                            }}
                        >
                            ₹ {totalAmount}
                        </h2>

                        <p
                            style={{
                                marginTop: "8px",
                                marginBottom: 0,
                                color: "#666",
                            }}
                        >
                            Store: <strong>{store}</strong>
                        </p>
                    </div>

                    <label
                        style={{
                            display: "block",
                            marginBottom: "10px",
                            fontWeight: "600",
                        }}
                    >
                        Payment Method
                    </label>

                    <select
                        value={paymentMethod}
                        onChange={(e) => setPaymentMethod(e.target.value)}
                        style={{
                            width: "100%",
                            padding: "14px",
                            borderRadius: "10px",
                            border: "1px solid #CCC",
                            fontSize: "16px",
                            marginBottom: "25px",
                        }}
                    >
                        <option value="RAZORPAY">
                            Online Payment (UPI / Card / Netbanking - Razorpay)
                        </option>
                        <option value="COD">Cash on Delivery (COD)</option>
                    </select>

                    <Button fullWidth onClick={handlePayment} disabled={loading}>
                        {loading
                            ? "Opening Razorpay..."
                            : paymentMethod === "COD"
                            ? `Confirm COD Order (₹ ${totalAmount})`
                            : `Pay ₹ ${totalAmount} with Razorpay`}
                    </Button>
                </div>
            </div>
        </>
    );
}

export default Payment;