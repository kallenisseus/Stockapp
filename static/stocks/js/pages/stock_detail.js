(() => {
    const pageConfig = document.getElementById("stock-detail-page-config");
    if (!pageConfig) {
        return;
    }

    const selectedCurrency = pageConfig.dataset.selectedCurrency || "USD";
    const companyTicker = pageConfig.dataset.companyTicker || "";
    const payloadUrl = pageConfig.dataset.payloadUrl || "";
    const backgroundPayloadUrl = pageConfig.dataset.backgroundPayloadUrl || "";
    const reportsPageUrl = pageConfig.dataset.reportsPageUrl || "";
    const newsPageUrl = pageConfig.dataset.newsPageUrl || "";
    const insiderPageUrl = pageConfig.dataset.insiderPageUrl || "";
    const noPriceLabel = pageConfig.dataset.noPriceLabel || "No price data";
    const loadFailedLabel = pageConfig.dataset.loadFailedLabel || "Could not load stock data right now.";
    const emptyNewsLabel = pageConfig.dataset.emptyNewsLabel || "No company news was found yet.";
    const emptyInsiderLabel = pageConfig.dataset.emptyInsiderLabel || "No insider trading filings were found for this company.";
    const emptyReportsLabel = pageConfig.dataset.emptyReportsLabel || "No quarterly, half-year, annual, or filing links were found yet.";
    const emptyOverviewLabel = pageConfig.dataset.emptyOverviewLabel || "No company overview was available yet.";
    const noMoreItemsLabel = pageConfig.dataset.noMoreItemsLabel || "No more items.";
    const loadMoreFailedLabel = pageConfig.dataset.loadMoreFailedLabel || "Could not load more items right now.";

    const escapeHtml = (value) => String(value ?? "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#39;");

    const priceFormatter = new Intl.NumberFormat(undefined, {
        style: "currency",
        currency: selectedCurrency,
        maximumFractionDigits: 2,
    });
    const priceAxisFormatter = new Intl.NumberFormat(undefined, {
        maximumFractionDigits: 2,
    });
    const compactNumberFormatter = new Intl.NumberFormat(undefined, {
        notation: "compact",
        maximumFractionDigits: 1,
    });

    const PRICE_AXIS_WIDTH = 44;
    const DEFAULT_PERIOD = "5y";
    const PERIOD_RENDER_ORDER = ["5y", "1y", "1mo", "1w", "1d"];
    const SHORT_PERIODS = new Set(["1d", "1w", "1mo"]);
    const DEFAULT_VOLUME_POWER_EXPONENT = 0.45;
    const DAILY_VOLUME_POWER_EXPONENT = 0.3;

    let allData = {};
    let metricSnapshots = [];
    let activePeriod = DEFAULT_PERIOD;
    let isBackgroundLoading = false;
    let hasBackgroundLoaded = false;
    let backgroundPayloadPromise = null;
    let alignCardsTimerId;
    let priceChart;
    let volumeChart;

    const chartLoading = document.getElementById("chart-loading");
    const periodChangeElement = document.getElementById("period-change");
    const metricGrid = document.getElementById("metric-grid");
    const metricEmpty = document.getElementById("metric-empty");
    const metricStatus = document.getElementById("metric-status");
    const metricLoading = document.getElementById("metric-loading");
    const metricRangeSelect = document.getElementById("metric-range-select");
    const metricDateInput = document.getElementById("metric-date-input");
    const websiteLink = document.getElementById("intelligence-website-link");
    const chartCardElement = document.querySelector(".stock-chart-card");
    const feedCardElement = document.querySelector(".stock-feed-card");
    const periodButtons = Array.from(document.querySelectorAll("[data-period]"));
    const priceChartCanvas = document.getElementById("priceChart");
    const volumeChartCanvas = document.getElementById("volumeChart");
    const defaultChartLoadingMarkup = chartLoading ? chartLoading.innerHTML : "";

    if (!priceChartCanvas || !volumeChartCanvas) {
        return;
    }

    const setPeriodButtonsDisabled = (isDisabled) => {
        periodButtons.forEach((button) => {
            button.disabled = isDisabled;
        });
    };

    const periodButtonLabel = (period) => {
        const button = periodButtons.find((candidate) => candidate.dataset.period === period);
        if (!button) {
            return String(period).toUpperCase();
        }
        return button.dataset.baseLabel || button.textContent.trim() || String(period).toUpperCase();
    };

    const showChartLoading = (message = "") => {
        if (!chartLoading) {
            return;
        }

        if (message) {
            chartLoading.innerHTML = `<span class="signal-empty">${escapeHtml(message)}</span>`;
        } else {
            chartLoading.innerHTML = defaultChartLoadingMarkup;
        }
        chartLoading.classList.remove("is-hidden");
    };

    const hideChartLoading = () => {
        if (!chartLoading) {
            return;
        }
        chartLoading.classList.add("is-hidden");
    };

    const SECTION_PAGE_SIZE = 8;
    const MAX_VISIBLE_SIGNAL_ITEMS = 4;
    const INTELLIGENCE_CATEGORIES = ["overview", "reports", "news", "insider"];
    const FEED_CATEGORY_BY_GROUP_ID = {
        "overview-group": "overview",
        "reports-group": "reports",
        "news-group": "news",
        "insider-group": "insider",
    };
    const FEED_GROUP_IDS = ["overview-group", "reports-group", "news-group", "insider-group"];
    const INTELLIGENCE_SECTION_CONFIG = {
        overview: {
            endpoint: "",
            loadingId: "overview-loading",
            contentId: "overview-content",
            scrollId: "overview-scroll",
            paginationLoadingId: null,
            paginationEndId: null,
            paginationErrorId: null,
            emptyLabel: emptyOverviewLabel,
        },
        reports: {
            endpoint: reportsPageUrl,
            loadingId: "reports-loading",
            contentId: "reports-content",
            scrollId: "reports-scroll",
            paginationLoadingId: "reports-pagination-loading",
            paginationEndId: "reports-pagination-end",
            paginationErrorId: "reports-pagination-error",
            emptyLabel: emptyReportsLabel,
        },
        news: {
            endpoint: newsPageUrl,
            loadingId: "news-loading",
            contentId: "news-content",
            scrollId: "news-scroll",
            paginationLoadingId: "news-pagination-loading",
            paginationEndId: "news-pagination-end",
            paginationErrorId: "news-pagination-error",
            emptyLabel: emptyNewsLabel,
        },
        insider: {
            endpoint: insiderPageUrl,
            loadingId: "insider-loading",
            contentId: "insider-content",
            scrollId: "insider-scroll",
            paginationLoadingId: "insider-pagination-loading",
            paginationEndId: "insider-pagination-end",
            paginationErrorId: "insider-pagination-error",
            emptyLabel: emptyInsiderLabel,
        },
    };
    const intelligenceSections = {};

    const getFeedGroups = () => (
        FEED_GROUP_IDS
            .map((groupId) => document.getElementById(groupId))
            .filter(Boolean)
    );

    const updateSignalGroupCompressionState = () => {
        const groups = getFeedGroups();
        const hasOpenGroup = groups.some((group) => group.open);

        if (feedCardElement) {
            feedCardElement.classList.toggle("feed-group-focus-mode", hasOpenGroup);
        }
    };

    const buildSignalItemHtml = (item) => {
        const source = item?.source ? `<span class="signal-source">${escapeHtml(item.source)}</span>` : "";
        const date = item?.date ? `<span>${escapeHtml(item.date)}</span>` : "";
        const form = item?.form ? `<span>${escapeHtml(item.form)}</span>` : "";
        const href = escapeHtml(item?.url || "#");
        const title = escapeHtml(item?.title || "");
        return `
            <a href="${href}" target="_blank" rel="noopener" class="signal-item">
                <div class="signal-meta">${source}${date}${form}</div>
                <p class="signal-title">${title}</p>
            </a>
        `;
    };

    const buildOverviewItemHtml = (item) => {
        const source = item?.source ? `<span class="signal-source">${escapeHtml(item.source)}</span>` : "";
        const date = item?.date ? `<span>${escapeHtml(item.date)}</span>` : "";
        const title = escapeHtml(item?.title || "Company Overview");
        const summary = escapeHtml(item?.summary || item?.description || item?.title || "");
        return `
            <article class="signal-item signal-item--overview">
                <div class="signal-meta">${source}${date}</div>
                <p class="signal-title">${title}</p>
                <p class="signal-overview-text">${summary}</p>
            </article>
        `;
    };

    const normalizeSectionPayload = (payload) => {
        if (Array.isArray(payload)) {
            return {
                items: payload,
                nextCursor: null,
                hasMore: false,
            };
        }
        const sectionPayload = payload && typeof payload === "object" ? payload : {};
        return {
            items: Array.isArray(sectionPayload.items) ? sectionPayload.items : [],
            nextCursor: sectionPayload.next_cursor || null,
            hasMore: Boolean(sectionPayload.has_more),
        };
    };

    const sectionItemKey = (item) => item?.url || `${item?.date || ""}|${item?.title || ""}|${item?.source || ""}`;

    const setSectionStatusText = (element, text) => {
        if (!element) {
            return;
        }
        element.textContent = text;
    };

    const getVisibleElementHeight = (element) => {
        if (!element || element.classList.contains("is-hidden")) {
            return 0;
        }
        const rect = element.getBoundingClientRect();
        if (!rect.height) {
            return 0;
        }
        const styles = window.getComputedStyle(element);
        const marginTop = parseFloat(styles.marginTop || "0") || 0;
        const marginBottom = parseFloat(styles.marginBottom || "0") || 0;
        return rect.height + marginTop + marginBottom;
    };

    const syncSectionScrollViewport = (section) => {
        if (!section || !section.scrollElement || !section.contentElement) {
            return;
        }

        const parentGroup = section.scrollElement.closest(".signal-group");
        if (parentGroup && !parentGroup.open) {
            section.scrollElement.style.height = "";
            section.scrollElement.style.maxHeight = "";
            return;
        }

        if (section.category === "overview") {
            const summary = parentGroup?.querySelector("summary");
            const parentHeight = parentGroup ? Math.floor(parentGroup.getBoundingClientRect().height) : 0;
            const summaryHeight = summary ? Math.ceil(summary.getBoundingClientRect().height) : 0;
            const availableHeight = Math.max(96, parentHeight - summaryHeight);
            if (availableHeight > 0) {
                section.scrollElement.style.height = `${availableHeight}px`;
                section.scrollElement.style.maxHeight = `${availableHeight}px`;
            } else {
                section.scrollElement.style.height = "";
                section.scrollElement.style.maxHeight = "";
            }
            return;
        }

        section.scrollElement.style.height = "";

        const list = section.contentElement.querySelector(".signal-list");
        if (!list) {
            section.scrollElement.style.maxHeight = "";
            return;
        }

        const items = Array.from(list.querySelectorAll(".signal-item"));
        if (!items.length) {
            section.scrollElement.style.maxHeight = "";
            return;
        }

        const visibleItems = items.slice(0, MAX_VISIBLE_SIGNAL_ITEMS);
        const listStyles = window.getComputedStyle(list);
        const rowGap = parseFloat(listStyles.rowGap || listStyles.gap || "0") || 0;
        const itemHeights = visibleItems.reduce((total, item) => total + item.getBoundingClientRect().height, 0);
        const gapsHeight = Math.max(0, visibleItems.length - 1) * rowGap;

        const scrollStyles = window.getComputedStyle(section.scrollElement);
        const paddingTop = parseFloat(scrollStyles.paddingTop || "0") || 0;
        const paddingBottom = parseFloat(scrollStyles.paddingBottom || "0") || 0;

        const footerHeight = getVisibleElementHeight(section.paginationLoadingElement)
            + getVisibleElementHeight(section.paginationEndElement)
            + getVisibleElementHeight(section.paginationErrorElement);

        const targetHeight = Math.ceil(itemHeights + gapsHeight + paddingTop + paddingBottom + footerHeight);
        const cssMaxHeight = Number.parseFloat(scrollStyles.maxHeight || "") || Number.POSITIVE_INFINITY;
        const boundedHeight = Math.min(targetHeight, cssMaxHeight);
        section.scrollElement.style.maxHeight = `${boundedHeight}px`;
    };

    const syncAllSectionScrollViewports = () => {
        INTELLIGENCE_CATEGORIES.forEach((category) => {
            syncSectionScrollViewport(intelligenceSections[category]);
        });
    };

    const setSectionPaginationUi = (section, { showLoading = false, showEnd = false, showError = false } = {}) => {
        if (section.paginationLoadingElement) {
            section.paginationLoadingElement.classList.toggle("is-hidden", !showLoading);
        }
        if (section.paginationEndElement) {
            section.paginationEndElement.classList.toggle("is-hidden", !showEnd);
        }
        if (section.paginationErrorElement) {
            section.paginationErrorElement.classList.toggle("is-hidden", !showError);
        }
        syncSectionScrollViewport(section);
    };

    const renderSectionItems = (section) => {
        if (!section.contentElement) {
            return;
        }

        section.contentElement.classList.remove("is-hidden");
        if (!section.items.length) {
            section.contentElement.innerHTML = `<p class="signal-empty mb-0">${escapeHtml(section.emptyLabel)}</p>`;
            syncSectionScrollViewport(section);
            queueAlignment();
            return;
        }

        if (section.category === "overview") {
            const rows = section.items.map(buildOverviewItemHtml).join("");
            section.contentElement.innerHTML = `<div class="signal-list signal-list--overview">${rows}</div>`;
            syncSectionScrollViewport(section);
            queueAlignment();
            return;
        }

        const rows = section.items.map(buildSignalItemHtml).join("");
        section.contentElement.innerHTML = `<div class="signal-list">${rows}</div>`;
        syncSectionScrollViewport(section);
        queueAlignment();
    };

    const appendSectionItems = (section, items, { replace = false } = {}) => {
        if (replace) {
            section.items = [];
            section.seenKeys = new Set();
        }

        const incoming = Array.isArray(items) ? items : [];
        incoming.forEach((item) => {
            const key = sectionItemKey(item);
            if (!key || section.seenKeys.has(key)) {
                return;
            }
            section.seenKeys.add(key);
            section.items.push(item);
        });
    };

    const initializeIntelligenceSections = () => {
        INTELLIGENCE_CATEGORIES.forEach((category) => {
            const config = INTELLIGENCE_SECTION_CONFIG[category];
            intelligenceSections[category] = {
                ...config,
                category,
                loadingElement: document.getElementById(config.loadingId),
                contentElement: document.getElementById(config.contentId),
                scrollElement: document.getElementById(config.scrollId),
                paginationLoadingElement: document.getElementById(config.paginationLoadingId),
                paginationEndElement: document.getElementById(config.paginationEndId),
                paginationErrorElement: document.getElementById(config.paginationErrorId),
                items: [],
                seenKeys: new Set(),
                nextCursor: null,
                hasMore: false,
                isLoadingMore: false,
                hasInitialLoad: false,
                listenerBound: false,
            };
            setSectionStatusText(intelligenceSections[category].paginationEndElement, noMoreItemsLabel);
            setSectionStatusText(intelligenceSections[category].paginationErrorElement, loadMoreFailedLabel);
        });
    };

    const normalizeOverviewSectionPayload = (payload) => {
        if (typeof payload === "string") {
            const text = payload.trim();
            return {
                items: text ? [{ title: "Company Overview", summary: text, source: "Company profile" }] : [],
                nextCursor: null,
                hasMore: false,
            };
        }

        if (payload && typeof payload === "object" && !Array.isArray(payload) && typeof payload.summary === "string") {
            const text = payload.summary.trim();
            return {
                items: text ? [{ title: "Company Overview", summary: text, source: payload.source || "Company profile" }] : [],
                nextCursor: null,
                hasMore: false,
            };
        }

        const normalized = normalizeSectionPayload(payload);
        return {
            ...normalized,
            hasMore: false,
        };
    };

    const parseIntelligenceSections = (intelligence) => {
        const sections = intelligence?.sections && typeof intelligence.sections === "object"
            ? intelligence.sections
            : {};

        return {
            overview: normalizeOverviewSectionPayload(sections.overview || intelligence?.overview_section || intelligence?.overview || []),
            reports: normalizeSectionPayload(sections.reports || intelligence?.reports || []),
            news: normalizeSectionPayload(sections.news || intelligence?.official_updates || []),
            insider: normalizeSectionPayload(sections.insider || intelligence?.insider_items || []),
        };
    };

    const ensureSectionFilled = async (category) => {
        const section = intelligenceSections[category];
        if (!section || !section.scrollElement || section.isLoadingMore || !section.hasMore) {
            return;
        }
        if (section.scrollElement.scrollHeight <= section.scrollElement.clientHeight + 24) {
            await loadMoreIntelligenceCategory(category);
        }
    };

    const applyInitialSectionPayload = async (category, payload) => {
        const section = intelligenceSections[category];
        if (!section) {
            return;
        }

        const normalized = normalizeSectionPayload(payload);
        appendSectionItems(section, normalized.items, { replace: true });
        section.nextCursor = normalized.nextCursor;
        section.hasMore = normalized.hasMore;
        section.hasInitialLoad = true;

        if (section.loadingElement) {
            section.loadingElement.classList.add("is-hidden");
        }
        renderSectionItems(section);
        setSectionPaginationUi(section, { showEnd: !section.hasMore && section.items.length > 0 });
        await ensureSectionFilled(category);
    };

    const loadMoreIntelligenceCategory = async (category) => {
        const section = intelligenceSections[category];
        if (!section || !section.endpoint || section.isLoadingMore || !section.hasMore) {
            return;
        }

        section.isLoadingMore = true;
        setSectionPaginationUi(section, { showLoading: true });

        const url = new URL(section.endpoint, window.location.origin);
        url.searchParams.set("limit", String(SECTION_PAGE_SIZE));
        if (section.nextCursor) {
            url.searchParams.set("cursor", section.nextCursor);
        }

        try {
            const response = await fetch(url.toString(), {
                headers: {
                    "X-Requested-With": "XMLHttpRequest",
                },
            });
            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }

            const payload = await response.json();
            const normalized = normalizeSectionPayload(payload);
            appendSectionItems(section, normalized.items);
            section.nextCursor = normalized.nextCursor;
            section.hasMore = normalized.hasMore;

            renderSectionItems(section);
            setSectionPaginationUi(section, {
                showEnd: !section.hasMore && section.items.length > 0,
            });
            await ensureSectionFilled(category);
        } catch (error) {
            console.error(`Could not load ${category} section page:`, error);
            setSectionPaginationUi(section, { showError: true });
        } finally {
            section.isLoadingMore = false;
            if (section.paginationLoadingElement) {
                section.paginationLoadingElement.classList.add("is-hidden");
            }
        }
    };

    const maybeLoadMoreOnScroll = (category) => {
        const section = intelligenceSections[category];
        if (!section || !section.scrollElement || !section.hasInitialLoad || section.isLoadingMore || !section.hasMore) {
            return;
        }

        const remaining = section.scrollElement.scrollHeight - section.scrollElement.scrollTop - section.scrollElement.clientHeight;
        if (remaining <= 56) {
            loadMoreIntelligenceCategory(category);
        }
    };

    const bindSectionScrollListeners = () => {
        INTELLIGENCE_CATEGORIES.forEach((category) => {
            const section = intelligenceSections[category];
            if (!section || !section.scrollElement || section.listenerBound) {
                return;
            }
            section.listenerBound = true;
            section.scrollElement.addEventListener("scroll", () => maybeLoadMoreOnScroll(category));
        });
    };

    const bindSignalGroupAccordion = () => {
        const groups = getFeedGroups();

        groups.forEach((group) => {
            const summary = group.querySelector("summary");
            if (!summary) {
                return;
            }
            summary.addEventListener("click", () => {
                window.setTimeout(() => {
                    if (!group.open) {
                        updateSignalGroupCompressionState();
                        return;
                    }

                    groups.forEach((candidate) => {
                        if (candidate !== group) {
                            candidate.open = false;
                        }
                    });
                    updateSignalGroupCompressionState();

                    const category = FEED_CATEGORY_BY_GROUP_ID[group.id];
                    if (category) {
                        syncSectionScrollViewport(intelligenceSections[category]);
                        maybeLoadMoreOnScroll(category);
                    }
                }, 0);
            });
        });
    };

    const collapseAllSignalGroups = () => {
        FEED_GROUP_IDS.forEach((groupId) => {
            const group = document.getElementById(groupId);
            if (group) {
                group.open = false;
            }
        });
        updateSignalGroupCompressionState();
    };

    const renderIntelligence = async (payload) => {
        const intelligence = payload && typeof payload === "object" ? payload : {};
        const website = intelligence.website || "";

        if (websiteLink) {
            if (website) {
                websiteLink.href = website;
                websiteLink.classList.remove("d-none");
            } else {
                websiteLink.classList.add("d-none");
            }
        }

        const sections = parseIntelligenceSections(intelligence);
        await applyInitialSectionPayload("overview", sections.overview);
        await applyInitialSectionPayload("reports", sections.reports);
        await applyInitialSectionPayload("news", sections.news);
        await applyInitialSectionPayload("insider", sections.insider);
    };

    const emptyIntelligenceSectionsPayload = () => ({
        overview: { items: [], next_cursor: null, has_more: false },
        reports: { items: [], next_cursor: null, has_more: false },
        news: { items: [], next_cursor: null, has_more: false },
        insider: { items: [], next_cursor: null, has_more: false },
    });

    const setMetricHistory = (historyRows) => {
        metricSnapshots = (Array.isArray(historyRows) ? historyRows : [])
            .map((snapshot) => ({
                ...snapshot,
                parsedDate: luxon.DateTime.fromISO(snapshot.date, { zone: "Europe/Stockholm" }).startOf("day"),
            }))
            .filter((snapshot) => snapshot.parsedDate.isValid)
            .sort((left, right) => right.parsedDate.toMillis() - left.parsedDate.toMillis());
    };

    const buildMetricCard = (metric) => `
        <div class="metric-card">
            <span class="metric-label">${escapeHtml(metric.label)}</span>
            <span class="metric-value">${escapeHtml(metric.value)}</span>
        </div>
    `;

    const renderMetricSnapshot = (snapshot, requestedDateLabel = "") => {
        if (!metricGrid || !metricEmpty || !metricStatus) {
            return;
        }

        if (!snapshot || !Array.isArray(snapshot.metrics) || !snapshot.metrics.length) {
            metricGrid.innerHTML = "";
            metricGrid.classList.add("is-hidden");
            metricEmpty.classList.remove("is-hidden");
            metricStatus.classList.add("is-hidden");
            metricStatus.textContent = "";
            return;
        }

        metricGrid.innerHTML = snapshot.metrics.map(buildMetricCard).join("");
        metricGrid.classList.remove("is-hidden");
        metricEmpty.classList.add("is-hidden");

        const statusParts = [`Showing ${snapshot.date}`];
        if (requestedDateLabel && requestedDateLabel !== snapshot.date) {
            statusParts.push(`closest to ${requestedDateLabel}`);
        }
        if (snapshot.source_currency) {
            statusParts.push(snapshot.source_currency);
        }
        metricStatus.textContent = statusParts.join(" | ");
        metricStatus.classList.remove("is-hidden");
    };

    const findClosestMetricSnapshot = (targetDate) => {
        if (!metricSnapshots.length || !targetDate || !targetDate.isValid) {
            return null;
        }

        let closest = metricSnapshots[0];
        let smallestDiff = Math.abs(closest.parsedDate.diff(targetDate, "days").days);

        metricSnapshots.forEach((snapshot) => {
            const diff = Math.abs(snapshot.parsedDate.diff(targetDate, "days").days);
            if (diff < smallestDiff) {
                closest = snapshot;
                smallestDiff = diff;
            }
        });

        return closest;
    };

    const resolveMetricTargetDate = () => {
        if (!metricRangeSelect || !metricDateInput) {
            return null;
        }

        const today = luxon.DateTime.now().setZone("Europe/Stockholm").startOf("day");
        switch (metricRangeSelect.value) {
            case "today":
                return today;
            case "yesterday":
                return today.minus({ days: 1 });
            case "week":
                return today.minus({ weeks: 1 });
            case "month":
                return today.minus({ months: 1 });
            case "year":
                return today.minus({ years: 1 });
            case "date":
                if (!metricDateInput.value) {
                    return null;
                }
                return luxon.DateTime.fromISO(metricDateInput.value, { zone: "Europe/Stockholm" }).startOf("day");
            default:
                return today;
        }
    };

    const updateMetricView = () => {
        if (!metricGrid || !metricEmpty || !metricStatus || !metricRangeSelect || !metricDateInput) {
            return;
        }

        metricDateInput.classList.toggle("is-hidden", metricRangeSelect.value !== "date");

        const targetDate = resolveMetricTargetDate();
        if (!targetDate) {
            renderMetricSnapshot(null);
            return;
        }

        const snapshot = findClosestMetricSnapshot(targetDate);
        renderMetricSnapshot(snapshot, targetDate.toISODate());
    };

    const alignPrimaryPanels = () => {
        if (!chartCardElement || !feedCardElement) {
            return;
        }

        chartCardElement.style.height = "";
        chartCardElement.style.minHeight = "";
        feedCardElement.style.height = "";
        feedCardElement.style.minHeight = "";
        syncAllSectionScrollViewports();
    };

    const queueAlignment = () => {
        window.clearTimeout(alignCardsTimerId);
        alignCardsTimerId = window.setTimeout(alignPrimaryPanels, 80);
    };

    const formatPrice = (value) => {
        if (typeof value !== "number" || Number.isNaN(value)) {
            return "-";
        }
        return priceFormatter.format(value);
    };

    const formatVolume = (value) => {
        if (typeof value !== "number" || Number.isNaN(value)) {
            return "-";
        }
        return compactNumberFormatter.format(value);
    };

    const formatTooltipDate = (value) => {
        const parsed = luxon.DateTime.fromISO(value).setZone("Europe/Stockholm");
        if (!parsed.isValid) {
            return value;
        }
        if (["1d", "1w", "1mo"].includes(activePeriod)) {
            return parsed.toLocaleString(luxon.DateTime.DATETIME_MED);
        }
        return parsed.toLocaleString(luxon.DateTime.DATE_MED);
    };

    const getVolumePowerExponent = (period) => (
        period === "1d" ? DAILY_VOLUME_POWER_EXPONENT : DEFAULT_VOLUME_POWER_EXPONENT
    );

    const compressVolumeValue = (value, scaleMode, exponent) => {
        if (!Number.isFinite(value) || value <= 0) {
            return 0;
        }
        return scaleMode === "power" ? Math.pow(value, exponent) : value;
    };

    const sizingPlugin = {
        id: "seriesSizing",
        beforeDatasetsDraw(chart) {
            const barCount = chart.data.labels.length || 1;
            const chartWidth = chart.chartArea ? chart.chartArea.width : chart.width;
            const slotWidth = chartWidth / barCount;
            const narrowWidth = Math.max(1, Math.min(2, Math.round(slotWidth * 0.08) || 1));
            const wideWidth = Math.max(1, Math.min(8, Math.round(slotWidth * 0.36) || 1));

            chart.data.datasets.forEach((dataset) => {
                dataset.barThickness = dataset.thick ? wideWidth : narrowWidth;
            });
        },
    };

    const buildChartState = (period) => {
        const periodData = allData[period] || {};
        const ohlcRows = Array.isArray(periodData.ohlc) ? periodData.ohlc : [];
        const tickPositions = Array.isArray(periodData.tick_positions) ? periodData.tick_positions : [];

        if (!ohlcRows.length) {
            return { labels: [], wickData: [], bodyData: [], volumeData: [] };
        }

        let minPrice = Number.POSITIVE_INFINITY;
        let maxPrice = Number.NEGATIVE_INFINITY;

        const points = ohlcRows.map((item, index) => {
            const point = {
                index,
                date: item.date,
                o: Number(item.open),
                h: Number(item.high),
                l: Number(item.low),
                c: Number(item.close),
                v: Number(item.volume ?? 0),
            };
            minPrice = Math.min(minPrice, point.l);
            maxPrice = Math.max(maxPrice, point.h);
            return point;
        }).filter((point) => (
            Number.isFinite(point.o) &&
            Number.isFinite(point.h) &&
            Number.isFinite(point.l) &&
            Number.isFinite(point.c)
        ));

        const priceRange = maxPrice > minPrice ? (maxPrice - minPrice) : Math.max(maxPrice, 1) * 0.01;
        const minBodyHeight = Math.max(priceRange * 0.0035, 0.0001);
        const labels = Array(points.length).fill("");

        tickPositions.forEach((tick) => {
            if (
                Number.isInteger(tick.index) &&
                tick.index >= 0 &&
                tick.index < labels.length
            ) {
                labels[tick.index] = tick.label;
            }
        });

        const wickData = points.map((point) => ({
            x: point.index,
            y: [point.l, point.h],
            point,
        }));

        const bodyData = points.map((point) => {
            let bodyLow = Math.min(point.o, point.c);
            let bodyHigh = Math.max(point.o, point.c);

            if ((bodyHigh - bodyLow) < minBodyHeight) {
                const center = (point.o + point.c) / 2;
                bodyLow = center - (minBodyHeight / 2);
                bodyHigh = center + (minBodyHeight / 2);
            }

            return {
                x: point.index,
                y: [bodyLow, bodyHigh],
                point,
            };
        });

        const positiveVolumes = points
            .map((point) => point.v)
            .filter((value) => Number.isFinite(value) && value > 0)
            .sort((left, right) => left - right);
        const baselineVolume = positiveVolumes.length
            ? positiveVolumes[Math.min(positiveVolumes.length - 1, Math.floor(positiveVolumes.length * 0.6))]
            : 0;
        const maxVolume = positiveVolumes.length ? positiveVolumes[positiveVolumes.length - 1] : 0;
        const volumeScale = (
            baselineVolume > 0 &&
            maxVolume >= baselineVolume * 15
        ) ? "power" : "linear";
        const volumeExponent = getVolumePowerExponent(period);

        const volumeData = points.map((point) => ({
            x: point.index,
            y: compressVolumeValue(Number.isFinite(point.v) ? point.v : 0, volumeScale, volumeExponent),
            point,
        }));

        return { labels, wickData, bodyData, volumeData };
    };

    const updatePeriodChange = (period) => {
        const periodData = allData[period] || {};
        const changePrice = Number(periodData.change_price || 0);
        const changePercent = Number(periodData.change_percent || 0);
        if (!periodChangeElement) {
            return;
        }

        const latestPoint = Array.isArray(periodData.ohlc) && periodData.ohlc.length
            ? periodData.ohlc[periodData.ohlc.length - 1]
            : null;

        periodChangeElement.classList.remove("stock-chart-change--loading");

        if (!periodData.ohlc || !periodData.ohlc.length) {
            periodChangeElement.innerHTML = `<span class="stock-chart-change-price">${noPriceLabel}</span>`;
            return;
        }

        const positive = changePrice >= 0;
        const arrow = positive ? "&#9650;" : "&#9660;";
        const sign = positive ? "+" : "-";
        const formattedChange = formatPrice(Math.abs(changePrice));
        const latestClose = latestPoint ? Number(latestPoint.close) : Number.NaN;
        const formattedPrice = formatPrice(latestClose);

        periodChangeElement.innerHTML = `
            <span class="stock-chart-change-price">${formattedPrice}</span>
            <span class="stock-chart-change-move" style="color: ${positive ? "#1b8f77" : "#d65555"}">
                ${arrow} ${sign}${formattedChange} (${changePercent.toFixed(2)}%)
            </span>
        `;
    };

    const xTickCallback = function(value) {
        return this.getLabelForValue(value);
    };

    const priceChartOptions = {
        responsive: true,
        maintainAspectRatio: false,
        normalized: true,
        animation: false,
        parsing: { xAxisKey: "x", yAxisKey: "y" },
        scales: {
            x: {
                type: "category",
                offset: true,
                grid: {
                    display: false,
                    drawBorder: false,
                    drawTicks: false,
                },
                border: { display: false },
                ticks: {
                    display: false,
                },
            },
            y: {
                beginAtZero: false,
                grace: "32%",
                afterFit: (scale) => {
                    scale.width = PRICE_AXIS_WIDTH;
                },
                grid: {
                    color: "rgba(18, 62, 85, 0.08)",
                    drawBorder: false,
                },
                border: { display: false },
                ticks: {
                    maxTicksLimit: 6,
                    padding: 2,
                    color: "#5f7381",
                    font: {
                        size: 9,
                        weight: "600",
                    },
                    callback: (value) => priceAxisFormatter.format(Number(value)),
                },
            },
        },
        plugins: {
            legend: { display: false },
            tooltip: {
                mode: "nearest",
                intersect: false,
                filter: (tooltipItem) => {
                    const dataset = tooltipItem?.chart?.data?.datasets?.[tooltipItem.datasetIndex];
                    return tooltipItem.datasetIndex === 1 || Boolean(dataset?.isPaperMarker);
                },
                callbacks: {
                    title: (items) => {
                        const first = items?.[0];
                        if (!first?.raw) {
                            return "";
                        }
                        if (first?.dataset?.isPaperMarker) {
                            return formatTooltipDate(first.raw?.marker?.executed_at || "");
                        }
                        return formatTooltipDate(first.raw?.point?.date || "");
                    },
                    label: (context) => {
                        if (context.dataset?.isPaperMarker) {
                            const marker = context.raw?.marker;
                            if (!marker) {
                                return [];
                            }
                            const direction = marker.transaction_type === "BUY" ? "Buy" : "Sell";
                            return [
                                `${direction} ${marker.quantity} shares`,
                                `Price: ${formatPrice(marker.price_per_share)}`,
                                `Total: ${formatPrice(marker.total_amount)}`,
                            ];
                        }
                        const point = context.raw?.point;
                        if (!point) {
                            return [];
                        }
                        return [
                            `Open:  ${formatPrice(point.o)}`,
                            `High:  ${formatPrice(point.h)}`,
                            `Low:   ${formatPrice(point.l)}`,
                            `Close: ${formatPrice(point.c)}`,
                        ];
                    },
                },
            },
        },
    };

    const volumeChartOptions = {
        responsive: true,
        maintainAspectRatio: false,
        normalized: true,
        animation: false,
        layout: {
            padding: {
                left: PRICE_AXIS_WIDTH,
            },
        },
        parsing: { xAxisKey: "x", yAxisKey: "y" },
        scales: {
            x: {
                type: "category",
                offset: true,
                grid: {
                    display: false,
                    drawBorder: false,
                    drawTicks: false,
                },
                border: { display: false },
                ticks: {
                    autoSkip: false,
                    maxRotation: 0,
                    minRotation: 0,
                    padding: 1,
                    color: "#5f7381",
                    font: {
                        size: 7,
                        weight: "500",
                    },
                    callback: xTickCallback,
                },
            },
            y: {
                display: false,
                position: "right",
                beginAtZero: true,
                grid: {
                    display: false,
                    drawBorder: false,
                },
                border: { display: false },
            },
        },
        plugins: {
            legend: { display: false },
            tooltip: {
                mode: "nearest",
                intersect: false,
                callbacks: {
                    title: (items) => formatTooltipDate(items?.[0]?.raw?.point?.date || ""),
                    label: (context) => `Volume: ${formatVolume(Number(context?.raw?.point?.v))}`,
                },
            },
        },
    };

    const createPriceDatasets = (state) => ([
        {
            label: `${companyTicker} Wick`,
            type: "bar",
            data: state.wickData,
            grouped: false,
            backgroundColor: (context) => (
                context.raw && context.raw.point.c >= context.raw.point.o ? "#1b8f77" : "#d65555"
            ),
            borderSkipped: false,
            borderRadius: 0,
            order: 1,
            thick: false,
        },
        {
            label: `${companyTicker} Body`,
            type: "bar",
            data: state.bodyData,
            grouped: false,
            backgroundColor: (context) => (
                context.raw && context.raw.point.c >= context.raw.point.o ? "rgba(27, 143, 119, 0.32)" : "rgba(214, 85, 85, 0.32)"
            ),
            borderColor: (context) => (
                context.raw && context.raw.point.c >= context.raw.point.o ? "#1b8f77" : "#d65555"
            ),
            borderWidth: 1,
            borderSkipped: false,
            borderRadius: 0,
            order: 2,
            thick: true,
        },
    ]);

    const createVolumeDatasets = (state) => ([
        {
            label: `${companyTicker} Volume`,
            type: "bar",
            data: state.volumeData,
            grouped: false,
            backgroundColor: (context) => (
                context.raw && context.raw.point.c >= context.raw.point.o ? "rgba(27, 143, 119, 0.28)" : "rgba(214, 85, 85, 0.28)"
            ),
            borderColor: (context) => (
                context.raw && context.raw.point.c >= context.raw.point.o ? "rgba(27, 143, 119, 0.55)" : "rgba(214, 85, 85, 0.55)"
            ),
            borderWidth: 1,
            borderRadius: 2,
            thick: true,
        },
    ]);

    const priceChartContext = priceChartCanvas.getContext("2d");
    const volumeChartContext = volumeChartCanvas.getContext("2d");

    const hasPeriodData = (period) => {
        const dataset = allData[period];
        return Boolean(dataset && Array.isArray(dataset.ohlc) && dataset.ohlc.length);
    };

    const getFirstAvailablePeriod = () => (
        PERIOD_RENDER_ORDER.find((period) => hasPeriodData(period)) || null
    );

    const updatePeriodButtonStates = () => {
        periodButtons.forEach((button) => {
            const period = button.dataset.period;
            const hasData = hasPeriodData(period);
            const showLoading = isBackgroundLoading && SHORT_PERIODS.has(period) && !hasData;
            const unavailable = hasBackgroundLoaded && !isBackgroundLoading && !hasData;

            button.disabled = showLoading || unavailable;
            button.classList.toggle("d-none", unavailable);
            button.classList.toggle("period-loading", showLoading);
            button.classList.toggle("period-unavailable", unavailable);
            button.setAttribute("aria-busy", showLoading ? "true" : "false");
        });
    };

    const resolveRenderablePeriod = (preferredPeriod = DEFAULT_PERIOD) => (
        hasPeriodData(preferredPeriod) ? preferredPeriod : getFirstAvailablePeriod()
    );

    const setActivePeriodButton = (period) => {
        periodButtons.forEach((candidate) => {
            candidate.classList.remove("active", "btn-primary");
            candidate.classList.add("btn-outline-primary");
        });

        const activeButton = periodButtons.find((candidate) => candidate.dataset.period === period);
        if (activeButton) {
            activeButton.classList.add("active", "btn-primary");
            activeButton.classList.remove("btn-outline-primary");
        }
    };

    const refreshPeriodButtons = () => {
        updatePeriodButtonStates();
    };

    const showPendingPeriodFeedback = (period) => {
        if (!periodChangeElement) {
            return;
        }
        const label = escapeHtml(periodButtonLabel(period));
        periodChangeElement.classList.remove("stock-chart-change--loading");
        periodChangeElement.innerHTML = `
            <span class="stock-chart-change-loading">
                <span class="stock-loading-spinner" aria-hidden="true"></span>
                Loading ${label}
            </span>
        `;
    };

    const renderPeriod = (period) => {
        activePeriod = period;
        const state = buildChartState(period);
        const periodData = allData[period] || {};

        if (!priceChart) {
            priceChart = new Chart(priceChartContext, {
                data: {
                    labels: state.labels,
                    datasets: createPriceDatasets(state),
                },
                options: priceChartOptions,
                plugins: [sizingPlugin],
            });
        } else {
            priceChart.data.labels = state.labels;
            priceChart.data.datasets = createPriceDatasets(state);
            priceChart.update();
        }

        if (!volumeChart) {
            volumeChart = new Chart(volumeChartContext, {
                data: {
                    labels: state.labels,
                    datasets: createVolumeDatasets(state),
                },
                options: volumeChartOptions,
                plugins: [sizingPlugin],
            });
        } else {
            volumeChart.data.labels = state.labels;
            volumeChart.data.datasets = createVolumeDatasets(state);
            volumeChart.update();
        }

        updatePeriodChange(period);
        window.dispatchEvent(new CustomEvent("stock:price-chart-rendered", {
            detail: {
                period,
                ohlc: Array.isArray(periodData.ohlc) ? periodData.ohlc : [],
                chart: priceChart,
            },
        }));
    };

    const showMetricLoadFailure = () => {
        if (!metricLoading || !metricEmpty || !metricGrid || !metricStatus) {
            return;
        }
        metricLoading.classList.add("is-hidden");
        metricGrid.classList.add("is-hidden");
        metricStatus.classList.add("is-hidden");
        metricStatus.textContent = "";
        metricEmpty.textContent = loadFailedLabel;
        metricEmpty.classList.remove("is-hidden");
    };

    const renderLoadedState = (preferredPeriod = DEFAULT_PERIOD) => {
        refreshPeriodButtons();
        const periodToRender = resolveRenderablePeriod(preferredPeriod);
        if (!periodToRender) {
            showChartLoading(noPriceLabel);
            return;
        }

        setActivePeriodButton(periodToRender);
        renderPeriod(periodToRender);
        hideChartLoading();
        alignPrimaryPanels();
        window.requestAnimationFrame(alignPrimaryPanels);
        window.setTimeout(alignPrimaryPanels, 180);
    };

    const applyMetricPayload = (historyRows) => {
        setMetricHistory(historyRows);
        if (metricLoading) {
            metricLoading.classList.add("is-hidden");
        }
        if (metricDateInput && !metricDateInput.value) {
            metricDateInput.value = metricSnapshots.length
                ? metricSnapshots[0].date
                : luxon.DateTime.now().setZone("Europe/Stockholm").toISODate();
        }
        updateMetricView();
    };

    const loadBackgroundPayload = async () => {
        if (!backgroundPayloadUrl) {
            await renderIntelligence({
                sections: emptyIntelligenceSectionsPayload(),
            });
            hasBackgroundLoaded = true;
            return false;
        }

        try {
            const response = await fetch(backgroundPayloadUrl, {
                headers: {
                    "X-Requested-With": "XMLHttpRequest",
                },
            });

            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }

            const payload = await response.json();
            const backgroundData = payload.all_data && typeof payload.all_data === "object" ? payload.all_data : {};
            allData = { ...allData, ...backgroundData };

            applyMetricPayload(payload.metric_history);
            await renderIntelligence(payload.company_intelligence);
            hasBackgroundLoaded = true;
            renderLoadedState(activePeriod);
            return true;
        } catch (error) {
            console.error("Could not load stock background payload:", error);
            hasBackgroundLoaded = false;
            await renderIntelligence({
                sections: emptyIntelligenceSectionsPayload(),
            });
            if (!resolveRenderablePeriod(activePeriod)) {
                showChartLoading(loadFailedLabel);
            }
            return false;
        }
    };

    const startBackgroundPayloadLoad = () => {
        if (isBackgroundLoading) {
            return backgroundPayloadPromise;
        }

        isBackgroundLoading = true;
        updatePeriodButtonStates();
        backgroundPayloadPromise = loadBackgroundPayload()
            .finally(() => {
                isBackgroundLoading = false;
                updatePeriodButtonStates();
            });
        return backgroundPayloadPromise;
    };

    const loadInitialPayload = async () => {
        if (!payloadUrl) {
            showChartLoading(loadFailedLabel);
            showMetricLoadFailure();
            await renderIntelligence({
                sections: emptyIntelligenceSectionsPayload(),
            });
            return;
        }

        try {
            const response = await fetch(payloadUrl, {
                headers: {
                    "X-Requested-With": "XMLHttpRequest",
                },
            });

            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }

            const payload = await response.json();
            allData = payload.all_data && typeof payload.all_data === "object" ? payload.all_data : {};
            applyMetricPayload(payload.metric_history);
            renderLoadedState(DEFAULT_PERIOD);
            startBackgroundPayloadLoad();
        } catch (error) {
            console.error("Could not load stock payload:", error);
            showChartLoading(loadFailedLabel);
            showMetricLoadFailure();
            await renderIntelligence({
                sections: emptyIntelligenceSectionsPayload(),
            });
        }
    };

    document.addEventListener("DOMContentLoaded", () => {
        collapseAllSignalGroups();
        initializeIntelligenceSections();
        bindSectionScrollListeners();
        bindSignalGroupAccordion();
        setPeriodButtonsDisabled(false);
        periodButtons.forEach((button) => {
            button.dataset.baseLabel = button.textContent.trim();
        });
        updatePeriodButtonStates();

        periodButtons.forEach((button) => {
            button.addEventListener("click", function() {
                const period = this.dataset.period;
                if (this.classList.contains("d-none") || this.disabled) {
                    return;
                }
                if (!hasPeriodData(period)) {
                    activePeriod = period;
                    setActivePeriodButton(period);
                    showPendingPeriodFeedback(period);
                    startBackgroundPayloadLoad();
                    return;
                }
                setActivePeriodButton(period);
                renderPeriod(period);
            });
        });

        if (metricRangeSelect) {
            metricRangeSelect.addEventListener("change", updateMetricView);
        }

        if (metricDateInput) {
            metricDateInput.addEventListener("change", updateMetricView);
        }

        window.addEventListener("resize", queueAlignment);
        showChartLoading();
        loadInitialPayload();
    });
})();
