const API_BASE = "/api/v1";

function getToken() {
    return localStorage.getItem("access_token");
}

function getUserInfo() {
    try {
        return JSON.parse(localStorage.getItem("user_info") || "{}");
    } catch {
        return {};
    }
}

function requireAuth() {
    if (!getToken()) {
        window.location.href = "/app/login.html";
    }
}

function clearLocalSession() {
    localStorage.removeItem("access_token");
    localStorage.removeItem("refresh_token");
    localStorage.removeItem("user_info");
    sessionStorage.removeItem("preloader_shown");
}

async function logoutUser() {
    const token = getToken();
    if (token) {
        try {
            await fetch(`${API_BASE}/auth/logout`, {
                method: "POST",
                headers: { Authorization: `Bearer ${token}` },
            });
        } catch { }
    }
    clearLocalSession();
    window.location.href = "/app/login.html";
}

function showToast(message, type = "info") {
    let stack = document.getElementById("toast-stack");
    if (!stack) {
        stack = document.createElement("div");
        stack.id = "toast-stack";
        document.body.appendChild(stack);
    }
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    stack.appendChild(el);
    setTimeout(() => el.remove(), 3500);
}

function showNotificationAlert(title, body = "") {
    showToast(body ? `${title}: ${body}` : title, "info");
    if ("Notification" in window && Notification.permission === "granted") {
        try {
            new Notification(title, { body });
        } catch { }
    }
}

function setRouteProgress(percent) {
    let bar = document.getElementById("route-progress");
    if (!bar) {
        bar = document.createElement("div");
        bar.id = "route-progress";
        document.body.appendChild(bar);
    }
    bar.style.opacity = "1";
    bar.style.width = `${percent}%`;
    if (percent >= 100) {
        setTimeout(() => {
            bar.style.opacity = "0";
            setTimeout(() => { bar.style.width = "0%"; }, 220);
        }, 200);
    }
}

function formatErrorDetail(data, fallback) {
    if (Array.isArray(data?.detail)) {
        return data.detail.map((d) => `${d.loc?.slice(-1)[0] || "field"}: ${d.msg}`).join(" | ");
    }
    return data?.detail || fallback;
}

async function apiRequest(endpoint, options = {}) {
    setRouteProgress(35);
    const token = getToken();
    const headers = { ...(options.headers || {}) };

    if (!(options.body instanceof FormData) && !(options.body instanceof URLSearchParams) && !headers["Content-Type"]) {
        headers["Content-Type"] = "application/json";
    }
    if (token) {
        headers["Authorization"] = `Bearer ${token}`;
    }

    try {
        const response = await fetch(`${API_BASE}${endpoint}`, { ...options, headers });
        setRouteProgress(80);

        if (response.status === 401) {
            clearLocalSession();
            window.location.href = "/app/login.html";
            throw new Error("Session expired. Please sign in again.");
        }

        if (response.status === 204) {
            setRouteProgress(100);
            return null;
        }

        const contentType = response.headers.get("content-type") || "";
        if (contentType.includes("application/json")) {
            const data = await response.json();
            if (!response.ok) {
                const msg = formatErrorDetail(data, `Request failed (${response.status})`);
                throw new Error(response.status === 429 ? `Rate limit: ${msg}` : msg);
            }
            setRouteProgress(100);
            return data;
        }

        if (!response.ok) {
            throw new Error(response.status === 429 ? "Too many requests. Please wait a moment." : `Server error (${response.status})`);
        }
        setRouteProgress(100);
        return response;
    } catch (err) {
        setRouteProgress(100);
        if (err instanceof TypeError) {
            throw new Error("Network/fetch failed. Check if FastAPI server is running.");
        }
        throw err;
    }
}

async function downloadExport(endpoint, filename) {
    const token = getToken();
    try {
        showToast("Preparing report...");
        const response = await fetch(`${API_BASE}${endpoint}`, {
            method: "GET",
            headers: token ? { Authorization: `Bearer ${token}` } : {},
        });

        if (response.status === 401) {
            clearLocalSession();
            window.location.href = "/app/login.html";
            return;
        }

        if (!response.ok) {
            const errData = await response.json().catch(() => ({}));
            throw new Error(formatErrorDetail(errData, `Export failed (${response.status})`));
        }

        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        showToast(`${filename} downloaded`, "success");
    } catch (err) {
        showToast(err.message, "error");
    }
}