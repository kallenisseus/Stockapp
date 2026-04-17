(() => {
    const pageConfig = document.getElementById("stock-detail-page-config");
    if (!pageConfig) {
        return;
    }

    const selectedCurrency = pageConfig.dataset.selectedCurrency || "USD";
    const isAuthenticated = pageConfig.dataset.userAuthenticated === "true";
    const paperPayloadUrl = pageConfig.dataset.paperPayloadUrl || "";
    const paperTradeUrl = pageConfig.dataset.paperTradeUrl || "";
    const stockAiAskUrl = pageConfig.dataset.stockAiAskUrl || "";

    const paperLoadingElement = document.getElementById("paper-portfolio-loading");
    const paperContentElement = document.getElementById("paper-portfolio-content");
    const paperErrorElement = document.getElementById("paper-portfolio-error");
    const paperTradeForm = document.getElementById("paper-trade-form");
    const paperTradeQuantity = document.getElementById("paper-trade-quantity");
    const paperBuySubmit = document.getElementById("paper-buy-submit");
    const paperSellSubmit = document.getElementById("paper-sell-submit");
    const paperTradeCost = document.getElementById("paper-trade-cost");
    const paperStockPosition = document.getElementById("paper-stock-position");
    const paperStockTransactions = document.getElementById("paper-stock-transactions");

    const aiMessages = document.getElementById("stock-ai-messages");
    const aiForm = document.getElementById("stock-ai-form");
    const aiInput = document.getElementById("stock-ai-input");

    const moneyFormatter = new Intl.NumberFormat(undefined, {
        style: "currency",
        currency: selectedCurrency,
        maximumFractionDigits: 2,
    });

    let isTradeSubmitting = false;
    let currentMarkers = [];
    let lastChartRender = null;
    let stockAiHistory = [];
    let latestReferencePrice = null;

    const escapeHtml = (value) => String(value ?? "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#39;");

    const formatMoney = (value) => {
        const numeric = Number(value);
        if (!Number.isFinite(numeric)) {
            return "-";
        }
        return moneyFormatter.format(numeric);
    };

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

    const fetchJson = async (url, options = {}) => {
        const response = await fetch(url, {
            ...options,
            headers: {
                "Content-Type": "application/json",
                "X-Requested-With": "XMLHttpRequest",
                "X-CSRFToken": csrfToken(),
                ...(options.headers || {}),
            },
        });
        let payload = {};
        try {
            payload = await response.json();
        } catch (_error) {
            payload = {};
        }
        if (!response.ok) {
            const message = payload.error || `HTTP ${response.status}`;
            throw new Error(message);
        }
        return payload;
    };

    const setPaperLoading = (isLoading) => {
        if (paperLoadingElement) {
            paperLoadingElement.classList.toggle("is-hidden", !isLoading);
        }
        if (paperContentElement) {
            paperContentElement.classList.toggle("is-hidden", isLoading);
        }
    };

    const setPaperError = (message = "") => {
        if (!paperErrorElement) {
            return;
        }
        if (!message) {
            paperErrorElement.classList.add("d-none");
            paperErrorElement.textContent = "";
            return;
        }
        paperErrorElement.textContent = message;
        paperErrorElement.classList.remove("d-none");
    };

    const renderTradeCost = () => {
        if (!paperTradeCost) {
            return;
        }

        const quantity = Number(paperTradeQuantity?.value || "");
        if (!Number.isFinite(quantity) || quantity <= 0 || !Number.isFinite(latestReferencePrice)) {
            paperTradeCost.textContent = "Estimated total: -";
            return;
        }

        const estimatedTotal = quantity * latestReferencePrice;
        paperTradeCost.textContent = `Estimated total: ${formatMoney(estimatedTotal)} (${formatMoney(latestReferencePrice)}/share)`;
    };

    const renderStockPosition = (position) => {
        if (!paperStockPosition) {
            return;
        }
        if (!position) {
            paperStockPosition.innerHTML = `<p class="signal-empty mb-0">No simulated holdings for this stock.</p>`;
            return;
        }

        paperStockPosition.innerHTML = `
            <div class="paper-position-grid">
                <div><span class="paper-position-label">Shares</span><span class="paper-position-value">${escapeHtml(position.quantity)}</span></div>
                <div><span class="paper-position-label">Cost</span><span class="paper-position-value">${formatMoney(position.cost_basis)}</span></div>
            </div>
        `;
    };

    const renderTransactions = (items) => {
        if (!paperStockTransactions) {
            return;
        }
        const rows = Array.isArray(items) ? items : [];
        if (!rows.length) {
            paperStockTransactions.innerHTML = `<p class="signal-empty mb-0">No transactions yet.</p>`;
            return;
        }

        const markup = rows.map((item) => {
            const labelClass = item.transaction_type === "BUY" ? "paper-tx-type paper-tx-type--buy" : "paper-tx-type paper-tx-type--sell";
            return `
                <div class="paper-tx-row">
                    <div class="paper-tx-meta">
                        <span class="${labelClass}">${escapeHtml(item.transaction_type)}</span>
                        <span>${new Date(item.executed_at).toLocaleString()}</span>
                    </div>
                    <div class="paper-tx-values">
                        <span>${escapeHtml(item.quantity || "-")} sh</span>
                        <span>${formatMoney(item.price_per_share)}</span>
                        <strong>${formatMoney(item.total_amount)}</strong>
                    </div>
                </div>
            `;
        }).join("");

        paperStockTransactions.innerHTML = markup;
    };

    const renderPortfolioPayload = (payload) => {
        renderStockPosition(payload?.stock_position || null);
        renderTransactions(payload?.stock_transactions?.items || []);
        const parsedReferencePrice = Number(payload?.reference_price);
        latestReferencePrice = Number.isFinite(parsedReferencePrice) && parsedReferencePrice > 0
            ? parsedReferencePrice
            : null;
        renderTradeCost();
        currentMarkers = Array.isArray(payload?.chart_markers) ? payload.chart_markers : [];
        applyChartMarkers();
    };

    const nearestPointIndex = (ohlc, markerDateValue) => {
        const markerDate = new Date(markerDateValue);
        if (!Number.isFinite(markerDate.getTime())) {
            return -1;
        }
        for (let index = 0; index < ohlc.length; index += 1) {
            const pointDate = new Date(ohlc[index].date);
            if (!Number.isFinite(pointDate.getTime())) {
                continue;
            }
            if (pointDate >= markerDate) {
                return index;
            }
        }
        return ohlc.length - 1;
    };

    const buildMarkerDataset = (markers, ohlc, type) => {
        const filtered = markers.filter((marker) => marker.transaction_type === type);
        const data = filtered
            .map((marker) => {
                const index = nearestPointIndex(ohlc, marker.executed_at);
                if (index < 0 || index >= ohlc.length) {
                    return null;
                }
                const point = ohlc[index];
                return {
                    x: index,
                    y: Number(point.close),
                    marker,
                };
            })
            .filter(Boolean);

        if (!data.length) {
            return null;
        }

        return {
            label: type === "BUY" ? "Paper Buys" : "Paper Sells",
            type: "scatter",
            data,
            isPaperMarker: true,
            showLine: false,
            pointRadius: 4,
            pointHoverRadius: 5,
            pointStyle: type === "BUY" ? "triangle" : "rectRot",
            borderColor: type === "BUY" ? "#1b8f77" : "#d65555",
            backgroundColor: type === "BUY" ? "#1b8f77" : "#d65555",
            order: 99,
        };
    };

    const applyChartMarkers = () => {
        if (!lastChartRender?.chart) {
            return;
        }
        const chart = lastChartRender.chart;
        const ohlc = Array.isArray(lastChartRender.ohlc) ? lastChartRender.ohlc : [];
        if (!Array.isArray(chart.data?.datasets)) {
            return;
        }

        chart.data.datasets = chart.data.datasets.filter((dataset) => !dataset.isPaperMarker);
        if (!ohlc.length || !currentMarkers.length) {
            chart.update();
            return;
        }

        const buyDataset = buildMarkerDataset(currentMarkers, ohlc, "BUY");
        const sellDataset = buildMarkerDataset(currentMarkers, ohlc, "SELL");
        if (buyDataset) {
            chart.data.datasets.push(buyDataset);
        }
        if (sellDataset) {
            chart.data.datasets.push(sellDataset);
        }
        chart.update();
    };

    const loadPaperPayload = async () => {
        if (!isAuthenticated || !paperPayloadUrl) {
            return;
        }
        setPaperError("");
        setPaperLoading(true);
        try {
            const payload = await fetchJson(paperPayloadUrl, { method: "GET" });
            renderPortfolioPayload(payload);
        } catch (error) {
            setPaperError(error.message || "Could not load paper portfolio.");
        } finally {
            setPaperLoading(false);
        }
    };

    const submitTrade = async (action) => {
        if (!paperTradeUrl || isTradeSubmitting) {
            return;
        }
        const quantity = paperTradeQuantity ? paperTradeQuantity.value : "";

        if (!quantity || Number(quantity) <= 0) {
            setPaperError("Enter a valid share quantity.");
            return;
        }

        isTradeSubmitting = true;
        if (paperBuySubmit) {
            paperBuySubmit.disabled = true;
        }
        if (paperSellSubmit) {
            paperSellSubmit.disabled = true;
        }
        setPaperError("");
        try {
            const payload = await fetchJson(paperTradeUrl, {
                method: "POST",
                body: JSON.stringify({ action, quantity }),
            });
            renderPortfolioPayload(payload);
            if (paperTradeQuantity) {
                paperTradeQuantity.value = "";
            }
            renderTradeCost();
        } catch (error) {
            setPaperError(error.message || "Trade failed.");
        } finally {
            isTradeSubmitting = false;
            if (paperBuySubmit) {
                paperBuySubmit.disabled = false;
            }
            if (paperSellSubmit) {
                paperSellSubmit.disabled = false;
            }
        }
    };

    const appendAiMessage = (role, text) => {
        if (!aiMessages) {
            return;
        }
        const roleClass = role === "user" ? "stock-ai-message stock-ai-message--user" : "stock-ai-message stock-ai-message--assistant";
        const safeText = escapeHtml(text).replaceAll("\n", "<br>");
        aiMessages.insertAdjacentHTML(
            "beforeend",
            `<div class="${roleClass}">${safeText}</div>`,
        );
        aiMessages.scrollTop = aiMessages.scrollHeight;
    };

    const askStockAi = async (question) => {
        if (!stockAiAskUrl || !question) {
            return;
        }
        appendAiMessage("user", question);
        appendAiMessage("assistant", "Loading...");

        try {
            const response = await fetchJson(stockAiAskUrl, {
                method: "POST",
                body: JSON.stringify({
                    question,
                    history: stockAiHistory,
                }),
            });
            const placeholders = aiMessages ? aiMessages.querySelectorAll(".stock-ai-message--assistant") : [];
            const lastAssistant = placeholders.length ? placeholders[placeholders.length - 1] : null;
            if (lastAssistant && lastAssistant.textContent === "Loading...") {
                lastAssistant.remove();
            }

            const assistantText = `${response.answer}\n\n${response.disclaimer || ""}`;
            appendAiMessage("assistant", assistantText);
            stockAiHistory.push({ role: "user", content: question });
            stockAiHistory.push({ role: "assistant", content: response.answer });
            if (stockAiHistory.length > 12) {
                stockAiHistory = stockAiHistory.slice(stockAiHistory.length - 12);
            }
        } catch (error) {
            const placeholders = aiMessages ? aiMessages.querySelectorAll(".stock-ai-message--assistant") : [];
            const lastAssistant = placeholders.length ? placeholders[placeholders.length - 1] : null;
            if (lastAssistant && lastAssistant.textContent === "Loading...") {
                lastAssistant.remove();
            }
            appendAiMessage("assistant", `Could not generate response: ${error.message}`);
        }
    };

    document.addEventListener("DOMContentLoaded", () => {
        if (paperTradeForm) {
            paperTradeForm.addEventListener("submit", (event) => {
                event.preventDefault();
                submitTrade("buy");
            });
        }
        if (paperTradeQuantity) {
            paperTradeQuantity.addEventListener("input", renderTradeCost);
        }
        if (paperBuySubmit) {
            paperBuySubmit.addEventListener("click", () => submitTrade("buy"));
        }
        if (paperSellSubmit) {
            paperSellSubmit.addEventListener("click", () => submitTrade("sell"));
        }

        if (aiForm) {
            aiForm.addEventListener("submit", (event) => {
                event.preventDefault();
                if (!aiInput) {
                    return;
                }
                const question = aiInput.value.trim();
                if (!question) {
                    return;
                }
                aiInput.value = "";
                askStockAi(question);
            });
        }

        window.addEventListener("stock:price-chart-rendered", (event) => {
            lastChartRender = event.detail || null;
            applyChartMarkers();
        });

        loadPaperPayload();
    });
})();
