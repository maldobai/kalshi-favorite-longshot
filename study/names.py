from .replay import CRYPTO, OTHER, SPORTS, WEATHER

LABELS = dict(
    zip(
        SPORTS + WEATHER + CRYPTO + OTHER,
        [
            "NBA",
            "MLB",
            "NHL",
            "NFL",
            "College football",
            "College basketball (M)",
            "WNBA",
            "College basketball (W)",
            "ATP tennis",
            "WTA tennis",
            "New York",
            "Chicago",
            "Los Angeles",
            "Miami",
            "Austin",
            "Philadelphia",
            "Boston",
            "Dallas",
            "Bitcoin",
            "Ether",
            "Solana",
            "XRP",
            "Dogecoin",
            "S&P 500 ranges",
            "Nasdaq-100 ranges",
            "S&P 500 thresholds",
            "Nasdaq-100 thresholds",
        ],
    )
)
FAMILIES = dict(
    Sports="Sports", Crypto="Crypto", Weather="Temperature", Equity="Equity indices"
)
for f, n in FAMILIES.items():
    LABELS["All " + f] = n + " combined"
TIMES = {
    "pre30": "30 min before start",
    "pre5": "5 min before start",
    "post45": "45 min after listed start",
    "local10": "10 a.m. local",
    "minute5": "5 min after open",
    "minute10": "10 min after open",
    "ny13": "1 p.m. Eastern",
}
