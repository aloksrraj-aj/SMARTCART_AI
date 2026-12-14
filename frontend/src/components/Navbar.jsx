import { useState } from "react";
import { Link, useNavigate, useLocation } from "react-router-dom";

function Navbar() {
    const [menuOpen, setMenuOpen] = useState(false);
    const navigate = useNavigate();
    const location = useLocation();

    const token = localStorage.getItem("token");
    const isLoggedIn = !!token;
    const isHome = location.pathname === "/";

    const logout = () => {
        localStorage.removeItem("token");
        setMenuOpen(false);
        navigate("/");
    };

    const closeMenu = () => setMenuOpen(false);

    const drawerLinkStyle = {
        display: "block",
        color: "#1F2937",
        textDecoration: "none",
        fontWeight: "600",
        padding: "12px 16px",
        borderRadius: "10px",
        marginBottom: "8px",
        background: "#F3F7F5",
    };

    return (
        <>
            <nav
                style={{
                    background: "#5F8D7A",
                    padding: "14px 5%",
                    display: "flex",
                    alignItems: "center",
                    gap: "14px",
                    boxShadow: "0 4px 14px rgba(0,0,0,0.08)",
                    position: "sticky",
                    top: 0,
                    zIndex: 1000,
                }}
            >
                <button
                    onClick={() => setMenuOpen(true)}
                    aria-label="Open menu"
                    style={{
                        background: "transparent",
                        border: "none",
                        color: "white",
                        fontSize: "26px",
                        cursor: "pointer",
                        padding: "4px 8px",
                        lineHeight: 1,
                    }}
                >
                    ☰
                </button>

                <div
                    onClick={() => navigate("/")}
                    style={{
                        display: "flex",
                        alignItems: "center",
                        gap: "10px",
                        cursor: "pointer",
                    }}
                >
                    <span style={{ fontSize: "26px" }}>🛒</span>
                    <div>
                        <h2
                            style={{
                                margin: 0,
                                color: "white",
                                fontSize: "20px",
                            }}
                        >
                            SmartCart AI
                        </h2>
                    </div>
                </div>
            </nav>

            {/* Dark background overlay when menu is open */}
            {menuOpen && (
                <div
                    onClick={closeMenu}
                    style={{
                        position: "fixed",
                        inset: 0,
                        background: "rgba(0, 0, 0, 0.45)",
                        zIndex: 1100,
                    }}
                />
            )}

            {/* Slide-out Menu Drawer */}
            <div
                style={{
                    position: "fixed",
                    top: 0,
                    left: menuOpen ? 0 : "-280px",
                    width: "260px",
                    height: "100vh",
                    background: "white",
                    boxShadow: "4px 0 20px rgba(0,0,0,0.15)",
                    transition: "left 0.25s ease",
                    zIndex: 1200,
                    padding: "20px 16px",
                    boxSizing: "border-box",
                    display: "flex",
                    flexDirection: "column",
                    justifyContent: "space-between",
                }}
            >
                <div>
                    <div
                        style={{
                            display: "flex",
                            justifyContent: "space-between",
                            alignItems: "center",
                            marginBottom: "24px",
                            paddingBottom: "12px",
                            borderBottom: "1px solid #E5E7EB",
                        }}
                    >
                        <strong style={{ color: "#355C4A", fontSize: "18px" }}>
                            🛒 SmartCart AI
                        </strong>
                        <button
                            onClick={closeMenu}
                            style={{
                                background: "transparent",
                                border: "none",
                                fontSize: "22px",
                                cursor: "pointer",
                                color: "#4B5563",
                            }}
                        >
                            ✕
                        </button>
                    </div>

                    {!isHome && (
                        <Link to="/" onClick={closeMenu} style={drawerLinkStyle}>
                            🏠 Home
                        </Link>
                    )}

                    {isLoggedIn ? (
                        <>
                            <Link to="/orders" onClick={closeMenu} style={drawerLinkStyle}>
                                📦 My Orders
                            </Link>

                            <Link to="/cart" onClick={closeMenu} style={drawerLinkStyle}>
                                🛒 My Cart
                            </Link>

                            <Link to="/profile" onClick={closeMenu} style={drawerLinkStyle}>
                                👤 Profile
                            </Link>
                        </>
                    ) : (
                        <>
                            <Link to="/login" onClick={closeMenu} style={drawerLinkStyle}>
                                🔑 Login
                            </Link>

                            <Link to="/signup" onClick={closeMenu} style={drawerLinkStyle}>
                                ✨ Signup
                            </Link>
                        </>
                    )}
                </div>

                {isLoggedIn && (
                    <button
                        onClick={logout}
                        style={{
                            width: "100%",
                            padding: "12px",
                            borderRadius: "10px",
                            border: "none",
                            background: "#DC2626",
                            color: "white",
                            fontWeight: "600",
                            cursor: "pointer",
                        }}
                    >
                        Logout
                    </button>
                )}
            </div>
        </>
    );
}

export default Navbar;