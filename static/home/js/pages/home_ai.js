(() => {
    const config = document.getElementById("home-ai-config");
    if (!config) {
        return;
    }

    const askUrl = config.dataset.askUrl || "";
    const predictionUrl = config.dataset.predictionUrl || "";
    const globalNewsPageUrl = config.dataset.globalNewsPageUrl || "";
    const messagesElement = document.getElementById("home-ai-messages");
    const formElement = document.getElementById("home-ai-form");
    const inputElement = document.getElementById("home-ai-input");
    const predictionButton = document.getElementById("home-ai-prediction-button");
    const globalNewsListElement = document.getElementById("home-global-news-list");
    const globalNewsMoreButton = document.getElementById("home-global-news-more");
    let globalNewsCursor = config.dataset.globalNewsCursor || "";
    let globalNewsHasMore = (config.dataset.globalNewsHasMore || "").toLowerCase() === "true";
    let isGlobalNewsLoading = false;
    let homeAiHistory = [];
    let isPredictionLoading = false;
    const renderedGlobalNewsUrls = new Set(
        Array.from(globalNewsListElement?.querySelectorAll(".home-global-news-item") || [])
            .map((element) => element.getAttribute("href") || "")
            .filter(Boolean),
    );

    const escapeHtml = (value) => String(value ?? "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#39;");

    const csrfToken = () => {
        const tokenCookie = document.cookie
            .split(";")
            .map((part) => part.trim())
            .find((part) => part.startsWith("csrftoken="));
        if (!tokenCookie) {
            return "";
        }
        return decodeURIComponent(tokenCookie.split("=")[1]);
    };

    const appendMessage = (role, text) => {
        if (!messagesElement) {
            return;
        }
        const roleClass = role === "user" ? "stock-ai-message stock-ai-message--user" : "stock-ai-message stock-ai-message--assistant";
        const safeText = escapeHtml(text).replaceAll("\n", "<br>");
        messagesElement.insertAdjacentHTML("beforeend", `<div class="${roleClass}">${safeText}</div>`);
        messagesElement.scrollTop = messagesElement.scrollHeight;
    };

    const appendAssistantHtml = (html, extraClass = "", position = "end") => {
        if (!messagesElement) {
            return;
        }
        const className = `stock-ai-message stock-ai-message--assistant ${extraClass}`.trim();
        const insertPosition = position === "start" ? "afterbegin" : "beforeend";
        messagesElement.insertAdjacentHTML(insertPosition, `<div class="${className}">${html}</div>`);
        messagesElement.scrollTop = messagesElement.scrollHeight;
    };

    const normalizeWholeShares = (value) => {
        const raw = String(value ?? "").trim();
        if (!raw) {
            return "0";
        }
        const parsed = Number(raw.replace(",", "."));
        if (!Number.isFinite(parsed) || parsed <= 0) {
            return "0";
        }
        return String(Math.floor(parsed));
    };

    const renderPredictionActions = (actions) => {
        const rows = Array.isArray(actions) ? actions : [];
        if (!rows.length) {
            return `<span class="home-prediction-chip home-prediction-chip--neutral">No direct trade</span>`;
        }
        const seen = new Set();
        return rows.map((row) => {
            const action = escapeHtml(String(row?.action || "hold").replaceAll("_", " "));
            const ticker = escapeHtml(row?.ticker || "");
            const quantity = escapeHtml(normalizeWholeShares(row?.quantity));
            const dedupeKey = `${action}|${ticker}|${quantity}`;
            if (seen.has(dedupeKey)) {
                return "";
            }
            seen.add(dedupeKey);
            const actionClass = action.includes("buy")
                ? "home-prediction-chip--buy"
                : action.includes("sell") || action.includes("trim")
                    ? "home-prediction-chip--sell"
                    : "home-prediction-chip--hold";
            const actionLabel = action.includes("trim")
                ? `TRIM ${ticker}: sell ${quantity} share(s)`
                : action.includes("sell")
                    ? `SELL ${ticker}: sell ${quantity} share(s)`
                    : action.includes("buy")
                        ? `BUY ${ticker}: buy ${quantity} share(s)`
                        : action.includes("hold")
                            ? `HOLD ${ticker}: keep ${quantity} share(s)`
                            : `${action.toUpperCase()} ${ticker}: ${quantity} share(s)`;
            return `<span class="home-prediction-chip ${actionClass}">${actionLabel}</span>`;
        }).filter(Boolean).join("");
    };

    const renderPredictionFactors = (factors) => {
        const rows = Array.isArray(factors) ? factors : [];
        if (!rows.length) {
            return "<p class=\"home-prediction-paragraph\">No clear factor data available.</p>";
        }
        const seen = new Set();
        const listItems = rows.map((factor) => {
            const text = escapeHtml(String(factor || "").trim());
            if (!text) {
                return "";
            }
            const key = text.toLowerCase();
            if (seen.has(key)) {
                return "";
            }
            seen.add(key);
            return `<li>${text}</li>`;
        }).filter(Boolean);

        if (!listItems.length) {
            return "<p class=\"home-prediction-paragraph\">No clear factor data available.</p>";
        }
        return `<ul class="home-prediction-factor-list">${listItems.join("")}</ul>`;
    };

    const renderPredictionMessage = (prediction) => {
        if (!prediction || typeof prediction !== "object") {
            return "";
        }

        const disclaimer = escapeHtml(prediction.disclaimer || "");
        const recommendation = (prediction.recommendation && typeof prediction.recommendation === "object")
            ? prediction.recommendation
            : {};
        const thesis = (prediction.new_prediction_thesis && typeof prediction.new_prediction_thesis === "object")
            ? prediction.new_prediction_thesis
            : {};
        const comparison = (prediction.cross_stock_comparison && typeof prediction.cross_stock_comparison === "object")
            ? prediction.cross_stock_comparison
            : {};
        const stockUpdates = Array.isArray(prediction.per_stock_thesis_updates)
            ? prediction.per_stock_thesis_updates
            : [];
        const comparisonRows = Array.isArray(comparison.ranking) ? comparison.ranking : [];
        const comparisonHtml = (
            comparison.best_risk_reward
            || comparison.strongest_fundamentals
            || comparison.most_speculative
            || comparison.most_overvalued
            || comparison.most_near_term_catalyst
            || comparisonRows.length
        ) ? `
            <section class="home-prediction-primary">
                <h5 class="home-prediction-subheading">Stock comparison</h5>
                ${comparison.best_risk_reward ? `<p class="home-prediction-paragraph"><strong>Best risk/reward:</strong> ${escapeHtml(comparison.best_risk_reward)}</p>` : ""}
                ${comparison.strongest_fundamentals ? `<p class="home-prediction-paragraph"><strong>Strongest fundamentals:</strong> ${escapeHtml(comparison.strongest_fundamentals)}</p>` : ""}
                ${comparison.most_speculative ? `<p class="home-prediction-paragraph"><strong>Most speculative:</strong> ${escapeHtml(comparison.most_speculative)}</p>` : ""}
                ${comparison.most_overvalued ? `<p class="home-prediction-paragraph"><strong>Most overvalued:</strong> ${escapeHtml(comparison.most_overvalued)}</p>` : ""}
                ${comparison.most_near_term_catalyst ? `<p class="home-prediction-paragraph"><strong>Near-term catalyst:</strong> ${escapeHtml(comparison.most_near_term_catalyst)}</p>` : ""}
                ${comparisonRows.length ? `<ul class="home-prediction-factor-list">${comparisonRows.map((row) => {
                    const rank = escapeHtml(row?.rank || "");
                    const ticker = escapeHtml(row?.ticker || "");
                    const reason = escapeHtml(row?.reason || "");
                    return `<li><strong>${rank}. ${ticker}</strong> ${reason}</li>`;
                }).join("")}</ul>` : ""}
            </section>
        ` : "";
        const stockUpdateHtml = stockUpdates.length
            ? `<ul class="home-prediction-factor-list">${stockUpdates.map((row) => {
                const ticker = escapeHtml(row?.ticker || "");
                const state = escapeHtml(row?.state || "uncertain");
                const summaryText = escapeHtml(row?.summary || "");
                return `<li><strong>${ticker}</strong> ${state}: ${summaryText}</li>`;
            }).join("")}</ul>`
            : "";

        return `
            <p class="home-prediction-summary">${escapeHtml(recommendation.summary || "")}</p>
            <section class="home-prediction-primary">
                <h4 class="home-prediction-heading">Recommendation</h4>
                <p class="home-prediction-title">${escapeHtml(String(recommendation.action_type || "hold").replaceAll("_", " ").toUpperCase())}</p>
                <div class="home-prediction-actions">${renderPredictionActions(recommendation.actions)}</div>
            </section>
            <section class="home-prediction-primary">
                <h5 class="home-prediction-subheading">Why this view</h5>
                <p class="home-prediction-paragraph">${escapeHtml(recommendation.why_this_action || "")}</p>
                <p class="home-prediction-paragraph"><strong>Why not alternatives:</strong> ${escapeHtml(recommendation.why_not_the_alternatives || "")}</p>
            </section>
            <section class="home-prediction-primary">
                <h5 class="home-prediction-subheading">Key evidence</h5>
                ${renderPredictionFactors(recommendation.key_evidence)}
            </section>
            ${comparisonHtml}
            <section class="home-prediction-risk">
                <h5 class="home-prediction-subheading">Risk and review trigger</h5>
                <p class="home-prediction-paragraph"><strong>Main risk:</strong> ${escapeHtml(recommendation.main_risk || "")}</p>
                <div class="home-prediction-paragraph"><strong>What would change the view:</strong>${renderPredictionFactors(recommendation.what_would_change_my_view)}</div>
            </section>
            <section class="home-prediction-primary">
                <h5 class="home-prediction-subheading">Prediction thesis</h5>
                <p class="home-prediction-paragraph"><strong>${escapeHtml(thesis.state || "")}</strong> ${escapeHtml(thesis.summary || "")}</p>
                ${renderPredictionFactors(thesis.portfolio_watch_triggers)}
                ${stockUpdateHtml}
            </section>
            ${disclaimer ? `<p class="home-prediction-disclaimer">${disclaimer}</p>` : ""}
        `;
    };

    const predictionToHistoryText = (prediction) => {
        if (!prediction || typeof prediction !== "object") {
            return "";
        }
        const recommendation = prediction.recommendation || {};
        return [
            recommendation.summary || "",
            recommendation.action_type || "",
            recommendation.action_summary || "",
            recommendation.why_this_action || "",
        ].filter(Boolean).join("\n");
    };

    const removeLatestLoadingPlaceholder = () => {
        const placeholders = messagesElement ? messagesElement.querySelectorAll(".stock-ai-message--assistant") : [];
        const lastAssistant = placeholders.length ? placeholders[placeholders.length - 1] : null;
        if (lastAssistant && lastAssistant.textContent === "Loading...") {
            lastAssistant.remove();
        }
    };

    const clearPredictionMessages = () => {
        if (!messagesElement) {
            return;
        }
        messagesElement.querySelectorAll(".home-ai-prediction-message").forEach((element) => element.remove());
    };

    const renderPredictionLoadingMessage = () => `
        <p class="home-prediction-summary">Generating a new simulated portfolio recommendation...</p>
    `;

    const setPredictionLoadingState = (isLoading) => {
        isPredictionLoading = isLoading;
        if (!predictionButton) {
            return;
        }
        const defaultLabel = predictionButton.dataset.labelDefault || "New prediction";
        const loadingLabel = predictionButton.dataset.labelLoading || "Generating...";
        predictionButton.disabled = isLoading || predictionButton.dataset.initiallyDisabled === "true";
        predictionButton.textContent = isLoading ? loadingLabel : defaultLabel;
    };

    const updateHistory = (question, answer) => {
        homeAiHistory.push({ role: "user", content: question });
        homeAiHistory.push({ role: "assistant", content: answer });
        if (homeAiHistory.length > 12) {
            homeAiHistory = homeAiHistory.slice(homeAiHistory.length - 12);
        }
    };

    const updateGlobalNewsMoreButton = () => {
        if (!globalNewsMoreButton) {
            return;
        }
        const defaultLabel = globalNewsMoreButton.dataset.labelDefault || "Load more";
        const loadingLabel = globalNewsMoreButton.dataset.labelLoading || "Loading...";
        globalNewsMoreButton.hidden = !globalNewsHasMore;
        globalNewsMoreButton.disabled = isGlobalNewsLoading || !globalNewsHasMore;
        globalNewsMoreButton.textContent = isGlobalNewsLoading ? loadingLabel : defaultLabel;
    };

    const renderGlobalNewsItem = (item) => {
        const title = escapeHtml(item?.title || "");
        const url = escapeHtml(item?.url || "#");
        const source = escapeHtml(item?.source || "");
        const date = escapeHtml(item?.date || "");
        const category = escapeHtml(String(item?.category || "").toUpperCase());
        const impact = escapeHtml(item?.impact_summary || item?.summary || "");

        const metaParts = [];
        if (source) {
            metaParts.push(`<span class="home-global-news-source">${source}</span>`);
        }
        if (date) {
            metaParts.push(`<span>${date}</span>`);
        }
        if (category) {
            metaParts.push(`<span>${category}</span>`);
        }
        const meta = metaParts.length ? `<div class="home-global-news-meta">${metaParts.join("")}</div>` : "";

        return `
            <a href="${url}" target="_blank" rel="noopener" class="home-global-news-item">
                ${meta}
                <p class="home-global-news-title mb-1">${title}</p>
                ${impact ? `<p class="home-global-news-impact mb-0">${impact}</p>` : ""}
            </a>
        `;
    };

    const renderGlobalNewsEmptyState = () => {
        if (!globalNewsListElement) {
            return;
        }
        globalNewsListElement.innerHTML = "<p class=\"signal-empty mb-0\">No global news available right now.</p>";
    };

    const applyGlobalNewsPayload = (payload, { replace = false } = {}) => {
        if (!globalNewsListElement) {
            return;
        }

        const items = Array.isArray(payload?.items) ? payload.items : [];
        if (replace) {
            renderedGlobalNewsUrls.clear();
            globalNewsListElement.innerHTML = "";
        }

        if (!items.length && replace) {
            renderGlobalNewsEmptyState();
        }

        items.forEach((item) => {
            const url = item?.url || "";
            if (!url || renderedGlobalNewsUrls.has(url)) {
                return;
            }
            const emptyState = globalNewsListElement.querySelector(".signal-empty");
            if (emptyState) {
                emptyState.remove();
            }
            renderedGlobalNewsUrls.add(url);
            globalNewsListElement.insertAdjacentHTML("beforeend", renderGlobalNewsItem(item));
        });

        globalNewsCursor = payload?.next_cursor || "";
        globalNewsHasMore = Boolean(payload?.has_more);
    };

    const reloadGlobalNews = async () => {
        if (!globalNewsPageUrl || isGlobalNewsLoading) {
            return;
        }
        isGlobalNewsLoading = true;
        updateGlobalNewsMoreButton();

        try {
            const params = new URLSearchParams({ limit: "6" });
            const response = await fetch(`${globalNewsPageUrl}?${params.toString()}`, {
                method: "GET",
                headers: {
                    "X-Requested-With": "XMLHttpRequest",
                },
            });
            const payload = await response.json();
            if (!response.ok) {
                throw new Error(payload.error || `HTTP ${response.status}`);
            }
            applyGlobalNewsPayload(payload, { replace: true });
        } catch (_error) {
            if (!renderedGlobalNewsUrls.size) {
                renderGlobalNewsEmptyState();
            }
        } finally {
            isGlobalNewsLoading = false;
            updateGlobalNewsMoreButton();
        }
    };

    const loadMoreGlobalNews = async () => {
        if (!globalNewsPageUrl || !globalNewsHasMore || isGlobalNewsLoading) {
            return;
        }
        isGlobalNewsLoading = true;
        updateGlobalNewsMoreButton();

        try {
            const params = new URLSearchParams({ limit: "6" });
            if (globalNewsCursor) {
                params.set("cursor", globalNewsCursor);
            }
            const response = await fetch(`${globalNewsPageUrl}?${params.toString()}`, {
                method: "GET",
                headers: {
                    "X-Requested-With": "XMLHttpRequest",
                },
            });
            const payload = await response.json();
            if (!response.ok) {
                throw new Error(payload.error || `HTTP ${response.status}`);
            }
            applyGlobalNewsPayload(payload, { replace: false });
        } catch (_error) {
            globalNewsHasMore = false;
        } finally {
            isGlobalNewsLoading = false;
            updateGlobalNewsMoreButton();
        }
    };

    const askQuestion = async (question) => {
        if (!askUrl || !question) {
            return;
        }
        appendMessage("user", question);
        appendMessage("assistant", "Loading...");

        try {
            const response = await fetch(askUrl, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-Requested-With": "XMLHttpRequest",
                    "X-CSRFToken": csrfToken(),
                },
                body: JSON.stringify({
                    question,
                    history: homeAiHistory,
                }),
            });
            const payload = await response.json();
            if (!response.ok) {
                throw new Error(payload.error || `HTTP ${response.status}`);
            }

            removeLatestLoadingPlaceholder();
            const assistantText = `${payload.answer}\n\n${payload.disclaimer || ""}`;
            appendMessage("assistant", assistantText);
            updateHistory(question, payload.answer);
        } catch (error) {
            removeLatestLoadingPlaceholder();
            appendMessage("assistant", `Could not fetch AI response: ${error.message}`);
        }
    };

    const requestNewPrediction = async () => {
        if (!predictionUrl || isPredictionLoading) {
            return;
        }

        const question = "New prediction";
        clearPredictionMessages();
        appendAssistantHtml(
            renderPredictionLoadingMessage(),
            "home-ai-prediction-message home-prediction-response home-prediction-response--loading home-ai-prediction-loading",
            "start",
        );
        setPredictionLoadingState(true);

        try {
            const response = await fetch(predictionUrl, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-Requested-With": "XMLHttpRequest",
                    "X-CSRFToken": csrfToken(),
                },
                body: JSON.stringify({
                    history: homeAiHistory,
                }),
            });
            const payload = await response.json();
            if (!response.ok) {
                throw new Error(payload.error || `HTTP ${response.status}`);
            }

            await reloadGlobalNews();
            clearPredictionMessages();
            if (payload.prediction && typeof payload.prediction === "object") {
                const predictionHtml = renderPredictionMessage(payload.prediction);
                appendAssistantHtml(predictionHtml, "home-ai-prediction-message home-prediction-response", "start");
                updateHistory(question, predictionToHistoryText(payload.prediction));
            } else {
                const assistantText = `${payload.answer}\n\n${payload.disclaimer || ""}`;
                appendMessage("assistant", assistantText);
                updateHistory(question, payload.answer);
            }
        } catch (error) {
            clearPredictionMessages();
            appendMessage("assistant", `Could not generate prediction: ${error.message}`);
        } finally {
            setPredictionLoadingState(false);
        }
    };

    const initializeHomeAi = () => {
        if (config.dataset.initialized === "true") {
            return;
        }
        config.dataset.initialized = "true";

        if (predictionButton) {
            predictionButton.dataset.initiallyDisabled = predictionButton.disabled ? "true" : "false";
            predictionButton.addEventListener("click", requestNewPrediction);
        }

        if (formElement) {
            formElement.addEventListener("submit", (event) => {
                event.preventDefault();
                if (!inputElement) {
                    return;
                }
                const question = inputElement.value.trim();
                if (!question) {
                    return;
                }
                inputElement.value = "";
                askQuestion(question);
            });
        }

        if (globalNewsMoreButton) {
            updateGlobalNewsMoreButton();
            globalNewsMoreButton.addEventListener("click", loadMoreGlobalNews);
        }
    };

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initializeHomeAi, { once: true });
    } else {
        initializeHomeAi();
    }
})();
