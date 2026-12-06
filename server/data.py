"""Synthetic retail data. Brand names are real so staff can relate; models, prices and stock are fictional."""
import os
from datetime import datetime, date, time

LOCATIONS = {
    "PUN-KOT": {"name": "Kothrud store", "kind": "store", "area": "Kothrud"},
    "PUN-HIN": {"name": "Hinjewadi store", "kind": "store", "area": "Hinjewadi"},
    "NSK-CRD": {"name": "Nashik College Road store", "kind": "store", "area": "Nashik"},
    "WH-PUN": {"name": "Pune warehouse", "kind": "warehouse", "area": "Pune"},
}
AREA_TO_STORE = {"kothrud": "PUN-KOT", "hinjewadi": "PUN-HIN", "nashik": "NSK-CRD"}
SAME_CITY = {"PUN-KOT": "pune", "PUN-HIN": "pune", "WH-PUN": "pune", "NSK-CRD": "nashik"}

# cost is internal and must never be returned by a tool (associates cannot see margin)
PRODUCTS = [
    dict(sku="CN-AC15-5S", name="LG 1.5 Ton 5-Star Inverter Split AC", category="ac", capacity=1.5, stars=5, price=38990, mrp=52990, cost=31200),
    dict(sku="CN-AC15-3S", name="LG 1.5 Ton 3-Star Inverter Split AC", category="ac", capacity=1.5, stars=3, price=33490, mrp=46990, cost=27100),
    dict(sku="CN-AC10-3S", name="LG 1.0 Ton 3-Star Inverter Split AC", category="ac", capacity=1.0, stars=3, price=29990, mrp=41990, cost=24000),
    dict(sku="CN-AC20-5S", name="LG 2.0 Ton 5-Star Inverter Split AC", category="ac", capacity=2.0, stars=5, price=48990, mrp=66990, cost=39800),
    dict(sku="HW-AC15-5S", name="Samsung 1.5 Ton 5-Star Inverter Split AC", category="ac", capacity=1.5, stars=5, price=36990, mrp=49990, cost=30000),
    dict(sku="VZ-TV55-4K", name="Sony 55 inch 4K Smart TV", category="tv", size=55, price=42990, mrp=64990, cost=34500),
    dict(sku="VZ-TV43-FHD", name="Sony 43 inch Full HD Smart TV", category="tv", size=43, price=24990, mrp=36990, cost=20100),
    dict(sku="HW-TV50-4K", name="Samsung 50 inch 4K Smart TV", category="tv", size=50, price=34990, mrp=49990, cost=28400),
    dict(sku="VZ-TV65-4K", name="Sony 65 inch 4K Smart TV", category="tv", size=65, price=67990, mrp=99990, cost=55000),
    dict(sku="HW-RF260-DD", name="Samsung 260 L Double Door Refrigerator", category="refrigerator", litres=260, price=27990, mrp=36990, cost=22500),
    dict(sku="CN-RF340-FF", name="LG 340 L Frost Free Refrigerator", category="refrigerator", litres=340, price=35990, mrp=47990, cost=29200),
    dict(sku="AM-WM8-FL", name="Whirlpool 8 kg Front Load Washing Machine", category="washing machine", kg=8, price=31990, mrp=42990, cost=26000),
    dict(sku="AM-WM7-TL", name="Whirlpool 7 kg Top Load Washing Machine", category="washing machine", kg=7, price=19990, mrp=27990, cost=15900),
]

STOCK = {  # on-hand units per location
    "CN-AC15-5S": {"PUN-KOT": 0, "PUN-HIN": 2, "NSK-CRD": 0, "WH-PUN": 3},
    "CN-AC15-3S": {"PUN-KOT": 4, "PUN-HIN": 3, "NSK-CRD": 2, "WH-PUN": 10},
    "CN-AC10-3S": {"PUN-KOT": 2, "PUN-HIN": 0, "NSK-CRD": 1, "WH-PUN": 6},
    "CN-AC20-5S": {"PUN-KOT": 1, "PUN-HIN": 1, "NSK-CRD": 0, "WH-PUN": 2},
    "HW-AC15-5S": {"PUN-KOT": 3, "PUN-HIN": 0, "NSK-CRD": 1, "WH-PUN": 5},
    "VZ-TV55-4K": {"PUN-KOT": 2, "PUN-HIN": 1, "NSK-CRD": 2, "WH-PUN": 8},
    "VZ-TV43-FHD": {"PUN-KOT": 5, "PUN-HIN": 3, "NSK-CRD": 4, "WH-PUN": 12},
    "HW-TV50-4K": {"PUN-KOT": 0, "PUN-HIN": 2, "NSK-CRD": 1, "WH-PUN": 4},
    "VZ-TV65-4K": {"PUN-KOT": 1, "PUN-HIN": 0, "NSK-CRD": 0, "WH-PUN": 2},
    "HW-RF260-DD": {"PUN-KOT": 3, "PUN-HIN": 2, "NSK-CRD": 2, "WH-PUN": 9},
    "CN-RF340-FF": {"PUN-KOT": 1, "PUN-HIN": 0, "NSK-CRD": 1, "WH-PUN": 4},
    "AM-WM8-FL": {"PUN-KOT": 2, "PUN-HIN": 2, "NSK-CRD": 0, "WH-PUN": 6},
    "AM-WM7-TL": {"PUN-KOT": 4, "PUN-HIN": 3, "NSK-CRD": 3, "WH-PUN": 7},
}

SYNONYMS = {
    "ac": ["ac", "air", "conditioner", "split", "aircon"],
    "tv": ["tv", "television", "led", "smart"],
    "refrigerator": ["fridge", "refrigerator", "freezer", "double", "door"],
    "washing machine": ["washing", "machine", "washer", "front", "top", "load"],
}

DELIVERY_SLOTS = ["10 am - 12 pm", "2 pm - 4 pm", "4 pm - 6 pm", "6 pm - 8 pm"]
SAME_DAY_CUTOFF = time(14, 0)


def demo_now() -> datetime:
    """Stable 'now' for demos. Override with DEMO_NOW='2026-12-05 11:00'."""
    v = os.getenv("DEMO_NOW")
    if v:
        return datetime.strptime(v, "%Y-%m-%d %H:%M")
    return datetime.combine(date.today(), time(11, 0))


# sample history so the manager dashboard is not empty (clearly marked as sample)
SEED_LOST_SALES = [
    ("CN-AC15-5S", "out_of_stock", 6), ("1.0 ton 5-star AC (not stocked)", "no_model", 5),
    ("VZ-TV65-4K", "out_of_stock", 3), ("CN-RF340-FF", "out_of_stock", 2),
    ("AM-WM8-FL", "out_of_stock", 2), ("HW-AC15-5S", "price", 1),
]
