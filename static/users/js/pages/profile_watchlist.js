document.addEventListener("DOMContentLoaded", () => {
    const input = document.getElementById("id_ticker");
    const suggestions = document.getElementById("watchlist-suggestions");
    const config = document.getElementById("profile-watchlist-config");
    const suggestionsUrl = config?.dataset.suggestionsUrl;

    if (!input || !suggestions || !suggestionsUrl) {
        return;
    }

    let debounceId = null;

    const hideSuggestions = () => {
        suggestions.classList.add("is-hidden");
        suggestions.innerHTML = "";
    };

    const loadSuggestions = async () => {
        const query = input.value.trim();
        if (!query) {
            hideSuggestions();
            return;
        }

        try {
            const response = await fetch(`${suggestionsUrl}?q=${encodeURIComponent(query)}`, {
                headers: {
                    "X-Requested-With": "XMLHttpRequest",
                },
            });
            if (!response.ok) {
                hideSuggestions();
                return;
            }

            const data = await response.json();
            suggestions.innerHTML = data.results_html || "";
            const hasContent = suggestions.textContent.trim().length > 0;
            suggestions.classList.toggle("is-hidden", !hasContent);
        } catch (_error) {
            hideSuggestions();
        }
    };

    input.addEventListener("input", () => {
        clearTimeout(debounceId);
        debounceId = window.setTimeout(loadSuggestions, 220);
    });

    input.addEventListener("focus", () => {
        if (input.value.trim()) {
            loadSuggestions();
        }
    });

    suggestions.addEventListener("click", (event) => {
        const suggestion = event.target.closest("[data-watchlist-suggestion]");
        if (!suggestion) {
            return;
        }

        input.value = suggestion.dataset.ticker || "";
        hideSuggestions();
        input.focus();
    });

    document.addEventListener("click", (event) => {
        if (event.target === input || suggestions.contains(event.target)) {
            return;
        }
        hideSuggestions();
    });

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
            hideSuggestions();
        }
    });
});
