export const dashboardUrl = `${window.location.origin}/`;
export const loginPageUrl = "/src/pages/signin.html";
export const signupPageUrl = "/src/pages/signup.html";

export function isValidToken(token) {
    if (typeof token !== "string") return false;

    const parts = token.split(".");
    if (parts.length !== 3 || parts.some((part) => !part)) return false;

    try {
        const decode = (part) => {
            const base64 = part.replace(/-/g, "+").replace(/_/g, "/");
            const padded = base64.padEnd(Math.ceil(base64.length / 4) * 4, "=");
            return JSON.parse(atob(padded));
        };
        
        const header = decode(parts[0]);
        const payload = decode(parts[1]);

        return header.alg === "HS256"
            && Number.isFinite(payload.exp)
            && payload.exp * 1000 > Date.now()
            && /^[A-Za-z0-9_-]+$/.test(parts[2]);
    } catch {
        return false;
    }
}

export function getValidToken() {
    const token = localStorage.getItem("token");
    if (isValidToken(token)) return token;
    if (token) clearAuthSession();
    return null;
}

export function saveAuthSession(user) {
    if (!isValidToken(user?.token)) return false;

    localStorage.setItem("token", user.token);
    if (typeof user.name === "string") localStorage.setItem("name", user.name);
    if (typeof user.email === "string") localStorage.setItem("email", user.email);
    return true;
}

export function clearAuthSession() {
    localStorage.removeItem("token");
    localStorage.removeItem("name");
    localStorage.removeItem("email");
}

export function redirectToDashboard() {
    window.location.replace(dashboardUrl);
}

export function redirectToLogin() {
    clearAuthSession();
    window.location.replace(loginPageUrl);
}
