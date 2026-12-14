import { useState } from "react";
import { useNavigate } from "react-router-dom";
import toast from "react-hot-toast";

import api from "../services/api";
import "../styles/login.css";
import Button from "../components/Button";
import Input from "../components/Input";

function ForgotPassword() {
    const navigate = useNavigate();

    const [step, setStep] = useState(1); // 1 = Enter Email, 2 = Enter OTP & New Password
    const [email, setEmail] = useState("");
    const [otp, setOtp] = useState("");
    const [newPassword, setNewPassword] = useState("");
    const [demoOtp, setDemoOtp] = useState("");
    const [loading, setLoading] = useState(false);

    const handleSendOtp = async () => {
        if (!email.trim()) {
            toast.error("Please enter your email");
            return;
        }

        try {
            setLoading(true);
            const response = await api.post("/send-otp", {
                email: email.trim(),
                purpose: "forgot_password",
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

    const handleResetPassword = async () => {
        if (!otp.trim() || !newPassword.trim()) {
            toast.error("Please enter OTP and new password");
            return;
        }

        try {
            setLoading(true);
            const response = await api.post("/reset-password", {
                email: email.trim(),
                otp: otp.trim(),
                new_password: newPassword,
            });

            toast.success(response.data.message || "Password reset successfully!");
            navigate("/login");
        } catch (error) {
            toast.error(error.response?.data?.detail || "Failed to reset password");
        } finally {
            setLoading(false);
        }
    };

    return (
        <div className="login-container">
            <div className="login-card">
                <div className="logo">🔑</div>

                <h1>Forgot Password</h1>

                <p>
                    {step === 1
                        ? "Enter your registered email to receive an OTP."
                        : `Enter the 6-digit OTP sent to ${email}`}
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
                            type="email"
                            placeholder="Registered Email"
                            value={email}
                            onChange={(e) => setEmail(e.target.value)}
                        />

                        <Button onClick={handleSendOtp} fullWidth disabled={loading}>
                            {loading ? "Sending OTP..." : "Send OTP"}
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

                        <Input
                            type="password"
                            placeholder="New Password (min 6 chars)"
                            value={newPassword}
                            onChange={(e) => setNewPassword(e.target.value)}
                        />

                        <Button onClick={handleResetPassword} fullWidth disabled={loading}>
                            {loading ? "Resetting..." : "Reset Password"}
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
                            ← Change Email / Resend OTP
                        </button>
                    </>
                )}

                <br />
                <br />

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
                    Back to Login
                </button>
            </div>
        </div>
    );
}

export default ForgotPassword;