const Theme = (() => {
    const STORAGE_KEY = "sanitizator_theme";

    function _getSystemPreference() {
        return window.matchMedia("(prefers-color-scheme: light)").matches
            ? "light"
            : "dark";
    }

    function _getSavedTheme() {
        return localStorage.getItem(STORAGE_KEY);
    }

    function get() {
        return _getSavedTheme() || _getSystemPreference();
    }

    function apply(theme) {
        document.documentElement.setAttribute("data-theme", theme);
    }

    function toggle() {
        const current = get();
        const next = current === "dark" ? "light" : "dark";
        localStorage.setItem(STORAGE_KEY, next);
        apply(next);
    }

    function init() {
        apply(get());
    }

    return { init, toggle, get, apply };
})();


Theme.init();
