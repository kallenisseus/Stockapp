import re

REQUEST_TIMEOUT = 12
SEC_HEADERS = {
    "User-Agent": "StockApp/1.0 admin@local.dev",
    "Accept": "application/json,text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}
SITE_HEADERS = {
    "User-Agent": "StockApp/1.0 (+https://localhost)",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}
FI_PDMR_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "sv-SE,sv;q=0.9,en;q=0.8",
}
FI_PDMR_BASE_URL = "https://marknadssok.fi.se"
FI_PDMR_SEARCH_URL = f"{FI_PDMR_BASE_URL}/Publiceringsklient/sv-SE/Search/Search"

REPORT_KEYWORDS = (
    "quarterly",
    "quarter",
    "q1",
    "q2",
    "q3",
    "q4",
    "half year",
    "half-year",
    "halfyear",
    "interim",
    "annual report",
    "annual",
    "year-end",
    "earnings",
    "results",
    "report",
    "reports",
    "guidance",
    "outlook",
    "budget",
    "capital markets day",
    "delarsrapport",
    "delÃ¥rsrapport",
    "arsredovisning",
    "Ã¥rsredovisning",
    "bokslut",
)
UPDATE_KEYWORDS = (
    "press release",
    "press",
    "news",
    "media",
    "release",
    "announcement",
    "regulatory",
    "investor news",
)
GENERIC_UPDATE_TITLES = {
    "news",
    "news & media",
    "stories",
    "press releases",
    "press room images",
    "press and analyst conference calls",
    "financial news and press releases",
}
GENERIC_ITEM_TITLES = GENERIC_UPDATE_TITLES | {
    "all",
    "en",
    "sv",
    "investor news",
    "manage services",
    "manage vendors",
    "next",
    "next Â»",
    "previous",
    "previous Â»",
    "reports",
    "report",
    "regulatory",
    "non-regulatory",
    "non regulatory",
    "manage options",
    "cookie settings",
    "cookies",
    "company news",
}
GENERIC_ITEM_WORDS = {
    "all",
    "analyst",
    "and",
    "call",
    "calls",
    "conference",
    "cookie",
    "cookies",
    "en",
    "financial",
    "images",
    "investor",
    "manage",
    "media",
    "news",
    "non",
    "options",
    "press",
    "previous",
    "preferences",
    "regulatory",
    "release",
    "releases",
    "report",
    "reports",
    "room",
    "service",
    "services",
    "settings",
    "stories",
    "sv",
    "vendor",
    "vendors",
    "view",
    "next",
}
SOURCE_PAGE_KEYWORDS = (
    "investor",
    "investors",
    "ir",
    "news",
    "press",
    "media",
    "reports",
    "financial",
    "releases",
)
SEC_FORM_LABELS = {
    "10-Q": "Quarterly report",
    "10-K": "Annual report",
    "20-F": "Annual report",
    "40-F": "Annual report",
    "6-K": "Foreign issuer report",
    "8-K": "Material company update",
    "4": "Insider trading filing",
    "4/A": "Insider trading amendment",
}
SEC_FORM_PRIORITY = {"10-Q", "10-K", "20-F", "40-F", "6-K", "8-K", "4", "4/A"}
PROFILE_METRICS = (
    ("trailingPE", "Trailing P/E"),
    ("forwardPE", "Forward P/E"),
    ("priceToBook", "Price / Book"),
    ("marketCap", "Market Cap"),
    ("enterpriseValue", "Enterprise Value"),
    ("dividendYield", "Dividend Yield"),
    ("beta", "Beta"),
    ("fiftyTwoWeekHigh", "52W High"),
    ("fiftyTwoWeekLow", "52W Low"),
    ("regularMarketVolume", "Volume"),
)
LEGAL_SUFFIX_TOKENS = {
    "ab",
    "ag",
    "asa",
    "co",
    "company",
    "corp",
    "corporation",
    "gmbh",
    "inc",
    "limited",
    "llc",
    "ltd",
    "nv",
    "oyj",
    "plc",
    "publ",
    "sa",
    "se",
}
MONTH_NAME_REGEX = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|"
    r"nov(?:ember)?|dec(?:ember)?)"
)
DATE_VALUE_REGEX = (
    rf"(?:\d{{4}}-\d{{2}}-\d{{2}}|"
    rf"\d{{1,2}}[/.]\d{{1,2}}[/.]\d{{2,4}}|"
    rf"\d{{1,2}}\s+{MONTH_NAME_REGEX}\s+\d{{4}}|"
    rf"{MONTH_NAME_REGEX}\s+\d{{1,2}},\s+\d{{4}})"
)
TITLE_DATE_PREFIX_RE = re.compile(
    rf"^(?:(?:published|publication\s+date|posted|released|date)\s*[:\-]\s*)?"
    rf"(?P<date>{DATE_VALUE_REGEX})(?P<separator>\s+|[|:;\-Ã¢â‚¬â€œÃ¢â‚¬â€]\s*)",
    re.IGNORECASE,
)
CONTEXTUAL_DATE_RE = re.compile(
    rf"\b(?:published|publication\s+date|posted|released|date)\s*[:\-]?\s*"
    rf"(?P<date>{DATE_VALUE_REGEX})\b",
    re.IGNORECASE,
)
GENERIC_DATE_RE = re.compile(rf"\b(?P<date>{DATE_VALUE_REGEX})\b", re.IGNORECASE)
DATE_CONTEXT_TOKENS = ("date", "time", "publish", "posted", "release")
DATE_ATTRIBUTE_NAMES = (
    "datetime",
    "data-date",
    "data-datetime",
    "data-publish-date",
    "data-published",
    "data-time",
)
