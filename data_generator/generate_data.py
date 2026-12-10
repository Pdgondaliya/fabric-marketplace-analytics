"""
Generates fake data for a talent booking marketplace.

Clients book talents (singers, DJs, anchors...) for events and pay online.
Payments are held until the event is done, then released to the talent.
Some bookings get cancelled and refunded.

The raw files are deliberately a bit messy (duplicate rows, mixed-case
statuses, two date formats, a few blank cities and bad amounts) because
real exports look like that, and the silver notebook has to clean it up.

Usage:
    python generate_data.py              -> writes CSVs into ../data/raw
    python generate_data.py --out other  -> writes somewhere else

Only the Python standard library is used, nothing to install.
"""

import argparse
import csv
import os
import random
from datetime import date, datetime, timedelta

SEED = 42
START = date(2024, 1, 1)
END = date(2025, 12, 31)

N_CLIENTS = 5000
N_TALENTS = 400
N_BOOKINGS = 8000

CITIES = ["Mumbai", "Delhi", "Bengaluru", "Ahmedabad", "Surat", "Pune",
          "Hyderabad", "Jaipur", "Kolkata", "Chennai"]

# category -> (min price, max price) in INR
CATEGORIES = {
    "Singer": (8000, 60000),
    "DJ": (10000, 50000),
    "Dancer": (5000, 30000),
    "Anchor": (6000, 35000),
    "Live Band": (25000, 150000),
    "Photographer": (7000, 40000),
    "Magician": (5000, 25000),
    "Stand-up Comedian": (10000, 80000),
}

EVENT_TYPES = ["Wedding", "Birthday", "Corporate", "College Fest", "Private Party", "Launch Event"]
PAY_METHODS = ["upi", "card", "netbanking", "wallet"]

FIRST = ["Aarav", "Vivaan", "Aditya", "Krish", "Rohan", "Kabir", "Ishaan", "Arjun", "Dhruv", "Yash",
         "Ananya", "Diya", "Priya", "Sneha", "Kavya", "Meera", "Riya", "Nisha", "Pooja", "Tanvi"]
LAST = ["Shah", "Patel", "Mehta", "Sharma", "Verma", "Iyer", "Reddy", "Nair", "Desai", "Joshi",
        "Kapoor", "Gupta", "Singh", "Rao", "Bose"]


def rand_date(rng, start, end):
    return start + timedelta(days=rng.randint(0, (end - start).days))


def rand_ts(rng, d):
    return datetime(d.year, d.month, d.day, rng.randint(8, 22), rng.randint(0, 59), rng.randint(0, 59))


def messy_ts(rng, ts):
    # about 10% of rows come out in dd/MM/yyyy format, like an export from a different tool
    if rng.random() < 0.10:
        return ts.strftime("%d/%m/%Y %H:%M")
    return ts.strftime("%Y-%m-%d %H:%M:%S")


def messy_status(rng, s):
    r = rng.random()
    if r < 0.05:
        return s.upper()
    if r < 0.08:
        return f" {s.title()} "
    return s


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print(f"  {os.path.basename(path):<14} {len(rows):>6} rows")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "data", "raw"))
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    rng = random.Random(SEED)

    # clients
    clients = []
    for i in range(1, N_CLIENTS + 1):
        joined = rand_date(rng, START, END - timedelta(days=30))
        city = rng.choice(CITIES) if rng.random() > 0.03 else ""
        clients.append([f"C{i:05d}", f"{rng.choice(FIRST)} {rng.choice(LAST)}", city,
                        messy_ts(rng, rand_ts(rng, joined))])

    # talents
    talents = []
    talent_info = {}
    for i in range(1, N_TALENTS + 1):
        cat = rng.choice(list(CATEGORIES))
        lo, hi = CATEGORIES[cat]
        base = round(rng.randint(lo, hi), -2)
        city = rng.choice(CITIES)
        joined = rand_date(rng, START, END - timedelta(days=60))
        rating = round(rng.uniform(3.2, 5.0), 1)
        tid = f"T{i:04d}"
        talent_info[tid] = (cat, city, base, joined)
        talents.append([tid, f"{rng.choice(FIRST)} {rng.choice(LAST)}", cat, city, base, rating,
                        messy_ts(rng, rand_ts(rng, joined))])

    # a few popular talents get most bookings, like a real marketplace
    talent_ids = list(talent_info)
    weights = [rng.paretovariate(1.5) for _ in talent_ids]
    client_ids = [c[0] for c in clients]
    # most clients book once, a few come back again and again
    client_weights = [rng.paretovariate(2.5) for _ in client_ids]

    bookings, payments = [], []
    pay_no = 0
    for i in range(1, N_BOOKINGS + 1):
        bid = f"B{i:06d}"
        tid = rng.choices(talent_ids, weights=weights)[0]
        cat, city, base, t_joined = talent_info[tid]
        cid = rng.choices(client_ids, weights=client_weights)[0]

        created = rand_date(rng, max(START, t_joined), END - timedelta(days=7))
        event = created + timedelta(days=rng.randint(3, 90))
        # wedding season (Nov-Feb) is busier and pricier
        season = 1.25 if created.month in (11, 12, 1, 2) else 1.0
        amount = int(round(base * season * rng.uniform(0.85, 1.3), -2))

        r = rng.random()
        if r < 0.12:
            status = "cancelled"
        elif r < 0.20:
            status = "requested"     # talent never accepted
        elif event > END:
            status = "confirmed"     # event not happened yet
        else:
            status = "completed"

        event_type = rng.choice(EVENT_TYPES)
        created_ts = rand_ts(rng, created)
        row = [bid, cid, tid, cat, city, event_type, event.isoformat(), amount,
               messy_status(rng, status), messy_ts(rng, created_ts)]
        if rng.random() < 0.005:
            row[7] = -amount         # bad amount from an old bug
        bookings.append(row)
        if rng.random() < 0.02:
            bookings.append(list(row))   # duplicate export row

        if status == "requested":
            continue

        # payment
        pay_no += 1
        paid_ts = created_ts + timedelta(hours=rng.randint(1, 48))
        method = rng.choice(PAY_METHODS)
        if rng.random() < 0.04:
            payments.append([f"P{pay_no:06d}", bid, amount, method, "failed", messy_ts(rng, paid_ts), 0, ""])
            pay_no += 1
            paid_ts += timedelta(minutes=rng.randint(5, 120))

        refund = 0
        released = ""
        if status == "cancelled":
            # most cancellations get a full refund, late ones only half
            pstatus = "refunded"
            refund = amount if rng.random() < 0.6 else int(round(amount * 0.5, -1))
        else:
            pstatus = "captured"
            if status == "completed":
                released = messy_ts(rng, rand_ts(rng, event + timedelta(days=rng.randint(1, 5))))
        payments.append([f"P{pay_no:06d}", bid, amount, method, messy_status(rng, pstatus),
                         messy_ts(rng, paid_ts), refund, released])

    print(f"Writing raw files to {os.path.abspath(args.out)}")
    write_csv(os.path.join(args.out, "clients.csv"),
              ["client_id", "full_name", "city", "signed_up_at"], clients)
    write_csv(os.path.join(args.out, "talents.csv"),
              ["talent_id", "full_name", "category", "city", "base_price", "rating", "joined_at"], talents)
    write_csv(os.path.join(args.out, "bookings.csv"),
              ["booking_id", "client_id", "talent_id", "category", "city", "event_type",
               "event_date", "amount", "status", "created_at"], bookings)
    write_csv(os.path.join(args.out, "payments.csv"),
              ["payment_id", "booking_id", "amount", "method", "status", "paid_at",
               "refund_amount", "escrow_released_at"], payments)


if __name__ == "__main__":
    main()
