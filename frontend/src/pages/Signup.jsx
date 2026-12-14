import { useState } from "react";
import { useNavigate } from "react-router-dom";
import toast from "react-hot-toast";

import api from "../services/api";

import Input from "../components/Input";
import Button from "../components/Button";
import "../styles/login.css";

function Signup() {
    const navigate = useNavigate();

    const [step, setStep] = useState(1); // 1 = Details, 2 = OTP Verification
    const [otp, setOtp] = useState("");
    const [demoOtp, setDemoOtp] = useState("");
    const [loading, setLoading] = useState(false);

    const [user, setUser] = useState({
        full_name: "",
        email: "",
        phone: "",
        password: "",
    });

    const handleSendOtp = async () => {
        if (!user.full_name || !user.email || !user.phone || !user.password) {
            toast.error("Please fill all fields");
            return;
        }

        if (user.password.length < 6) {
            toast.error("Password must be at least 6 characters");
            return;
        }

        try {
            setLoading(true);
            const response = await api.post("/send-otp", {
                email: user.email.trim(),
                purpose: "signup",
            });

            if (response.data.demo_otp) {
                setDemoOtp(response.data.demo_otp);
                toast.success("OTP generated! Check the code shown below.");
            } else {
                setDemoOtp("");
                toast.success("OTP sent to your email!");
            }

            setStep(2);
        } catch (error) {
            toast.error(error.response?.data?.detail || "Unable to send OTP");
        } finally {
            setLoading(false);
        }
    };

    const handleVerifyAndSignup = async () => {
        if (!otp.trim()) {
            toast.error("Please enter the OTP");
            return;
        }

        try {
            setLoading(true);

            // Step 1: Verify OTP
            await api.post("/verify-otp", {
                email: user.email.trim(),
                otp: otp.trim(),
            });

            // Step 2: Create account
            const response = await api.post("/signup", user);
            toast.success(response.data.message || "Account created!");
            navigate("/login");
        } catch (error) {
            console.log(error);
            if (error.response) {
                toast.error(
                    error.response.data.detail ||
                        error.response.data.message ||
                        "Signup Failed"
                );
            } else {
                toast.error("Unable to connect to server");
            }
        } finally {
            setLoading(false);
        }
    };

    return (
        <div className="login-container">
            <div className="login-card">
                <div className="logo">🛒</div>

                <h1>{step === 1 ? "Create Account" : "Verify Email"}</h1>

                <p>
                    {step === 1
                        ? "Join SmartCart AI and compare grocery prices easily."
                        : `Enter the 6-digit OTP sent to ${user.email}`}
                </p>

                {demoOtp && step === 2 && (
                    <div
                        style={{
                            background: "#FEF9C3",
                            border: "1px solid #FDE047",
                            color: "#854D0E",
                            padding: "10px",
                            borderRadius: "10px",
                            marginBottom: "14px",
                            fontSize: "14px",
                        }}
                    >
                        <strong>Demo OTP:</strong> {demoOtp}
                    </div>
                )}

                {step === 1 ? (
                    <>
                        <Input
                            placeholder="Full Name"
                            value={user.full_name}
                            onChange={(e) =>
                                setUser({ ...user, full_name: e.target.value })
                            }
                        />

                        <Input
                            type="email"
                            placeholder="Email"
                            value={user.email}
                            onChange={(e) =>
                                setUser({ ...user, email: e.target.value })
                            }
                        />

                        <Input
                            placeholder="Phone Number"
                            value={user.phone}
                            onChange={(e) =>
                                setUser({ ...user, phone: e.target.value })
                            }
                        />

                        <Input
                            type="password"
                            placeholder="Password"
                            value={user.password}
                            onChange={(e) =>
                                setUser({ ...user, password: e.target.value })
                            }
                        />

                        <Button onClick={handleSendOtp} fullWidth disabled={loading}>
                            {loading ? "Sending OTP..." : "Send OTP & Verify"}
                        </Button>
                    </>
                ) : (
                    <>
                        <Input
                            type="text"
                            placeholder="Enter 6-digit OTP"
                            value={otp}
                            onChange={(e) => setOtp(e.target.value.replace(/\D/g, ""))}
                        />

                        <Button
                            onClick={handleVerifyAndSignup}
                            fullWidth
                            disabled={loading}
                        >
                            {loading ? "Verifying..." : "Verify & Create Account"}
                        </Button>

                        <button
                            onClick={() => {
                                setStep(1);
                                setOtp("");
                                setDemoOtp("");
                            }}
                            style={{
                                marginTop: "12px",
                                background: "transparent",
                                border: "none",
                                color: "#6B7280",
                                cursor: "pointer",
                                fontSize: "14px",
                            }}
                        >
                            ← Edit Details / Resend OTP
                        </button>
                    </>
                )}

                <br />
                <br />

                <p>Already have an account?</p>

                <button
                    onClick={() => navigate("/login")}
                    style={{
                        background: "transparent",
                        border: "none",
                        color: "#5F8D7A",
                        cursor: "pointer",
                        fontWeight: "600",
                        fontSize: "15px",
                    }}
                >
                    Login
                </button>
            </div>
        </div>
    );
}

export default Signup;