#!/usr/bin/env python3
"""Create and load the Acme Analytics dataset into Postgres.

Acme Analytics is a fictional B2B SaaS company with two years of synthetic data
(January 2024 to December 2025) in six tables of the public schema: customers,
subscriptions, plan_changes, invoices, usage_metrics and support_tickets. The
generator is ported from Agno's dash (scripts/generate_data.py) and keeps its
random sequence, so a seed always produces the same rows.

The script builds one SQL script that creates the tables when they are missing,
empties them with TRUNCATE and inserts the rows, in a single transaction.
Running it again reloads the same data. It never drops a table, so the views the
Engineer built in the dash schema and the grants of the dash logins survive a
reload.

    python3 scripts/generate_data.py --sql out.sql.out      # write the SQL, connect to nothing
    python3 scripts/generate_data.py --sql - | psql ...     # pipe it anywhere
    python3 scripts/generate_data.py --host localhost --dbname acme --user postgres

Without --sql the script runs psql, so psql must be on PATH. Each connection flag
overrides the matching PG* variable (PGHOST, PGPORT, PGDATABASE, PGUSER), and
psql reads the password from PGPASSWORD or ~/.pgpass. The script needs only the
Python standard library.
"""

from __future__ import annotations

import argparse
import os
import random
import subprocess
import sys
from datetime import date, datetime, timedelta
from typing import NamedTuple


class PlanInfo(NamedTuple):
    base_mrr: int
    seats: tuple[int, int]


PLANS: dict[str, PlanInfo] = {
    "starter": PlanInfo(base_mrr=29, seats=(1, 3)),
    "professional": PlanInfo(base_mrr=79, seats=(3, 10)),
    "business": PlanInfo(base_mrr=199, seats=(10, 50)),
    "enterprise": PlanInfo(base_mrr=499, seats=(50, 200)),
}

INDUSTRIES = ["technology", "healthcare", "finance", "retail", "education"]
COMPANY_SIZES = ["startup", "smb", "mid_market", "enterprise"]
COUNTRIES = ["US", "US", "US", "UK", "UK", "DE", "CA", "AU", "FR", "IN"]  # weighted to US
SOURCES = ["organic", "referral", "paid", "partner"]
TICKET_CATEGORIES = ["billing", "technical", "feature_request", "onboarding"]
TICKET_PRIORITIES = ["low", "medium", "medium", "high", "critical"]  # weighted to medium
CANCELLATION_REASONS = [
    "too_expensive",
    "switched_competitor",
    "no_longer_needed",
    "missing_features",
    "poor_support",
    "budget_cuts",
]
PREFIXES = [
    "Apex", "Bright", "Cloud", "Data", "Edge", "Flow", "Grid", "Hub", "Iris", "Jet",
    "Kite", "Loom", "Meta", "Nova", "Orbit", "Pulse", "Quark", "Rise", "Sync", "Trace",
    "Unity", "Vibe", "Wave", "Xenon", "Yield", "Zen", "Atlas", "Beacon", "Craft", "Drift",
]
SUFFIXES = [
    "Labs", "AI", "Tech", "Systems", "IO", "HQ", "Works", "Co", "Analytics", "Cloud",
    "Digital", "Solutions", "Group", "Inc", "Software", "Dynamics",
]
# New customers per month, January 2024 to December 2025.
MONTHLY_NEW = [15, 18, 20, 22, 25, 28, 22, 30, 35, 32, 28, 40,
               38, 42, 45, 40, 48, 50, 45, 52, 55, 50, 48, 60]

# Table definitions, in load order (a table comes after the tables it references).
TABLES: dict[str, str] = {
    "customers": """
        id SERIAL PRIMARY KEY,
        company_name TEXT NOT NULL,
        industry TEXT NOT NULL,
        company_size TEXT NOT NULL,
        country TEXT NOT NULL,
        signup_date DATE NOT NULL,
        source TEXT NOT NULL,
        status TEXT NOT NULL""",
    "subscriptions": """
        id SERIAL PRIMARY KEY,
        customer_id INTEGER NOT NULL REFERENCES public.customers (id),
        plan TEXT NOT NULL,
        mrr NUMERIC(10,2) NOT NULL,
        seats INTEGER NOT NULL,
        billing_cycle TEXT NOT NULL,
        started_at TIMESTAMP NOT NULL,
        ended_at TIMESTAMP,
        status TEXT NOT NULL,
        cancellation_reason TEXT""",
    "plan_changes": """
        id SERIAL PRIMARY KEY,
        customer_id INTEGER NOT NULL REFERENCES public.customers (id),
        previous_plan TEXT NOT NULL,
        new_plan TEXT,
        previous_mrr NUMERIC(10,2) NOT NULL,
        new_mrr NUMERIC(10,2) NOT NULL,
        change_type TEXT NOT NULL,
        changed_at TIMESTAMP NOT NULL""",
    "invoices": """
        id SERIAL PRIMARY KEY,
        customer_id INTEGER NOT NULL REFERENCES public.customers (id),
        subscription_id INTEGER NOT NULL REFERENCES public.subscriptions (id),
        amount NUMERIC(10,2) NOT NULL,
        currency TEXT NOT NULL,
        status TEXT NOT NULL,
        issued_at TIMESTAMP NOT NULL,
        paid_at TIMESTAMP,
        period_start DATE NOT NULL,
        period_end DATE NOT NULL""",
    "usage_metrics": """
        id SERIAL PRIMARY KEY,
        customer_id INTEGER NOT NULL REFERENCES public.customers (id),
        metric_date DATE NOT NULL,
        api_calls INTEGER NOT NULL,
        active_users INTEGER NOT NULL,
        storage_mb NUMERIC(10,2) NOT NULL,
        reports_generated INTEGER NOT NULL,
        integrations_active INTEGER NOT NULL""",
    "support_tickets": """
        id SERIAL PRIMARY KEY,
        customer_id INTEGER NOT NULL REFERENCES public.customers (id),
        priority TEXT NOT NULL,
        category TEXT NOT NULL,
        status TEXT NOT NULL,
        created_at TIMESTAMP NOT NULL,
        resolved_at TIMESTAMP,
        satisfaction_score INTEGER""",
}


def _company_name(rng: random.Random, used: set[str]) -> str:
    for _ in range(100):
        name = f"{rng.choice(PREFIXES)}{rng.choice(SUFFIXES)}"
        if name not in used:
            used.add(name)
            return name
    return f"Company{len(used)}"


def _plan_for_size(rng: random.Random, size: str) -> str:
    weights = {
        "startup": [0.6, 0.3, 0.08, 0.02],
        "smb": [0.2, 0.5, 0.25, 0.05],
        "mid_market": [0.05, 0.2, 0.5, 0.25],
        "enterprise": [0.02, 0.05, 0.25, 0.68],
    }
    return rng.choices(list(PLANS), weights=weights[size])[0]


def _churn_probability(plan: str, usage_ratio: float) -> float:
    """Monthly churn probability: lower for enterprise, higher for low usage."""
    base = {"starter": 0.08, "professional": 0.05, "business": 0.03, "enterprise": 0.015}
    p = base[plan]
    if usage_ratio < 0.3:
        p *= 2.0
    elif usage_ratio < 0.5:
        p *= 1.3
    return min(p, 0.25)


def _random_date_in_month(rng: random.Random, year: int, month: int) -> date:
    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start + timedelta(days=rng.randint(0, (end - start).days - 1))


def _midnight(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time())


def generate(seed: int) -> dict[str, list[dict]]:
    """Generate the six tables as lists of rows. The random sequence matches upstream dash."""
    rng = random.Random(seed)
    customers: list[dict] = []
    subscriptions: list[dict] = []
    plan_changes: list[dict] = []
    invoices: list[dict] = []
    usage_metrics: list[dict] = []
    support_tickets: list[dict] = []

    used_names: set[str] = set()
    cust_id = sub_id = invoice_id = ticket_id = 0
    active_subs: dict[int, dict] = {}  # customer id -> its active subscription

    for month_offset, new_count in enumerate(MONTHLY_NEW):
        year = 2024 + month_offset // 12
        month = month_offset % 12 + 1
        month_start = date(year, month, 1)
        next_month = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
        month_end = next_month - timedelta(days=1)

        for _ in range(new_count):
            cust_id += 1
            size = rng.choices(COMPANY_SIZES, weights=[0.35, 0.30, 0.20, 0.15])[0]
            plan = _plan_for_size(rng, size)
            signup = _random_date_in_month(rng, year, month)
            is_trial = rng.random() < 0.10
            customers.append({
                "id": cust_id,
                "company_name": _company_name(rng, used_names),
                "industry": rng.choice(INDUSTRIES),
                "company_size": size,
                "country": rng.choice(COUNTRIES),
                "signup_date": signup,
                "source": rng.choice(SOURCES),
                "status": "trial" if is_trial else "active",
            })
            plan_info = PLANS[plan]
            seats = rng.randint(*plan_info.seats)
            base_mrr = plan_info.base_mrr * max(1, seats // plan_info.seats[0])
            mrr = round(base_mrr * rng.uniform(0.9, 1.1), 2)
            sub_id += 1
            billing = rng.choices(["monthly", "annual"], weights=[0.65, 0.35])[0]
            subscriptions.append({
                "id": sub_id, "customer_id": cust_id, "plan": plan, "mrr": mrr,
                "seats": seats, "billing_cycle": billing, "started_at": _midnight(signup),
                "ended_at": None, "status": "active", "cancellation_reason": None,
            })
            active_subs[cust_id] = {"sub_id": sub_id, "plan": plan, "mrr": mrr, "seats": seats,
                                    "billing_cycle": billing, "signup": signup}

        churned_this_month = []
        for cid, info in list(active_subs.items()):
            if info["signup"] >= month_start:  # no activity in the signup month
                continue

            base_calls = {"starter": 500, "professional": 2000, "business": 8000, "enterprise": 25000}
            usage_ratio = rng.uniform(0.1, 1.0)
            if info["plan"] == "enterprise":
                usage_ratio = rng.uniform(0.4, 1.0)
            api_calls = int(base_calls[info["plan"]] * usage_ratio * rng.uniform(0.8, 1.2))
            active_users = max(1, int(info["seats"] * usage_ratio * rng.uniform(0.5, 1.0)))
            storage = round(info["seats"] * rng.uniform(50, 500), 2)
            reports = int(active_users * rng.uniform(1, 10))

            # Usage is sampled on 3 to 5 days per month.
            for _ in range(rng.randint(3, 5)):
                usage_metrics.append({
                    "customer_id": cid,
                    "metric_date": _random_date_in_month(rng, year, month),
                    "api_calls": int(api_calls * rng.uniform(0.7, 1.3) / 5),
                    "active_users": max(1, active_users + rng.randint(-2, 2)),
                    "storage_mb": round(storage * rng.uniform(0.95, 1.05), 2),
                    "reports_generated": max(0, reports + rng.randint(-3, 3)),
                    "integrations_active": rng.randint(1, min(8, info["seats"])),
                })

            # One invoice a month, or one a year in the signup month for annual billing.
            billing = info["billing_cycle"]
            if billing == "monthly" or month == info["signup"].month:
                invoice_id += 1
                amount = info["mrr"] if billing == "monthly" else info["mrr"] * 12 * 0.9
                issued = _random_date_in_month(rng, year, month)
                roll = rng.random()
                if roll < 0.03:
                    inv_status = "failed"
                elif roll < 0.05:
                    inv_status = "pending"
                elif roll < 0.06:
                    inv_status = "refunded"
                else:
                    inv_status = "paid"
                invoices.append({
                    "id": invoice_id, "customer_id": cid, "subscription_id": info["sub_id"],
                    "amount": round(amount, 2), "currency": "USD", "status": inv_status,
                    "issued_at": _midnight(issued),
                    "paid_at": _midnight(issued + timedelta(days=rng.randint(0, 5)))
                    if inv_status == "paid" else None,
                    "period_start": month_start, "period_end": month_end,
                })

            ticket_prob = {"starter": 0.15, "professional": 0.10, "business": 0.08, "enterprise": 0.12}
            if rng.random() < ticket_prob[info["plan"]]:
                ticket_id += 1
                created = _random_date_in_month(rng, year, month)
                resolved = rng.random() > 0.15
                resolve_days = rng.randint(0, 7) if resolved else None
                if resolved:
                    ticket_status = "closed" if rng.random() < 0.7 else "resolved"
                else:
                    ticket_status = rng.choice(["open", "in_progress"])
                support_tickets.append({
                    "id": ticket_id, "customer_id": cid,
                    "priority": rng.choice(TICKET_PRIORITIES),
                    "category": rng.choice(TICKET_CATEGORIES),
                    "status": ticket_status, "created_at": _midnight(created),
                    "resolved_at": _midnight(created + timedelta(days=resolve_days))
                    if resolve_days is not None else None,
                    "satisfaction_score": rng.randint(1, 5) if resolved and rng.random() > 0.3 else None,
                })

            churn_p = _churn_probability(info["plan"], usage_ratio)
            if month == 1:  # January churn spike
                churn_p *= 1.5
            if rng.random() < churn_p:
                churn_date = _random_date_in_month(rng, year, month)
                for s in subscriptions:
                    if s["id"] == info["sub_id"]:
                        s["ended_at"] = _midnight(churn_date)
                        s["status"] = "cancelled"
                        s["cancellation_reason"] = rng.choice(CANCELLATION_REASONS)
                        break
                for c in customers:
                    if c["id"] == cid:
                        c["status"] = "churned"
                        break
                plan_changes.append({
                    "customer_id": cid, "previous_plan": info["plan"], "new_plan": None,
                    "previous_mrr": info["mrr"], "new_mrr": 0, "change_type": "cancellation",
                    "changed_at": _midnight(churn_date),
                })
                churned_this_month.append(cid)
                continue

            # Upgrade or downgrade, 2% a month; upgrades are likelier.
            if rng.random() < 0.02:
                plans_list = list(PLANS)
                current_idx = plans_list.index(info["plan"])
                if rng.random() < 0.7 and current_idx < len(plans_list) - 1:
                    new_plan, change_type = plans_list[current_idx + 1], "upgrade"
                elif current_idx > 0:
                    new_plan, change_type = plans_list[current_idx - 1], "downgrade"
                else:
                    continue
                new_info = PLANS[new_plan]
                new_seats = rng.randint(*new_info.seats)
                new_mrr = round(new_info.base_mrr * max(1, new_seats // new_info.seats[0]) * rng.uniform(0.9, 1.1), 2)
                change_date = _random_date_in_month(rng, year, month)
                for s in subscriptions:
                    if s["id"] == info["sub_id"]:
                        s["ended_at"] = _midnight(change_date)
                        s["status"] = change_type + "d"  # upgraded or downgraded
                        break
                sub_id += 1
                subscriptions.append({
                    "id": sub_id, "customer_id": cid, "plan": new_plan, "mrr": new_mrr,
                    "seats": new_seats, "billing_cycle": info["billing_cycle"],
                    "started_at": _midnight(change_date), "ended_at": None,
                    "status": "active", "cancellation_reason": None,
                })
                plan_changes.append({
                    "customer_id": cid, "previous_plan": info["plan"], "new_plan": new_plan,
                    "previous_mrr": info["mrr"], "new_mrr": new_mrr, "change_type": change_type,
                    "changed_at": _midnight(change_date),
                })
                active_subs[cid] = {"sub_id": sub_id, "plan": new_plan, "mrr": new_mrr,
                                    "seats": new_seats, "billing_cycle": info["billing_cycle"],
                                    "signup": info["signup"]}

        for cid in churned_this_month:
            del active_subs[cid]

    for i, row in enumerate(plan_changes, 1):
        row["id"] = i
    for i, row in enumerate(usage_metrics, 1):
        row["id"] = i

    return {
        "customers": customers,
        "subscriptions": subscriptions,
        "plan_changes": plan_changes,
        "invoices": invoices,
        "usage_metrics": usage_metrics,
        "support_tickets": support_tickets,
    }


def _literal(value: object) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, (date, datetime)):
        return f"'{value.isoformat(sep=' ') if isinstance(value, datetime) else value.isoformat()}'"
    return "'" + str(value).replace("'", "''") + "'"


def build_sql(tables: dict[str, list[dict]], seed: int, batch: int = 500) -> str:
    """One transaction: create missing tables, empty all six, insert the rows, reset the id sequences."""
    out = [f"-- Acme Analytics dataset, seed {seed}. Generated by scripts/generate_data.py.",
           "BEGIN;"]
    for name, columns in TABLES.items():
        out.append(f"CREATE TABLE IF NOT EXISTS public.{name} ({columns}\n);")
    out.append("TRUNCATE " + ", ".join(f"public.{name}" for name in TABLES) + ";")
    for name in TABLES:
        rows = tables[name]
        cols = [line.split()[0] for line in TABLES[name].strip().splitlines()]
        for start in range(0, len(rows), batch):
            values = ",\n".join(
                "(" + ", ".join(_literal(row[c]) for c in cols) + ")" for row in rows[start:start + batch]
            )
            out.append(f"INSERT INTO public.{name} ({', '.join(cols)}) VALUES\n{values};")
        out.append(f"SELECT setval(pg_get_serial_sequence('public.{name}', 'id'), "
                   f"COALESCE((SELECT max(id) FROM public.{name}), 0) + 1, false);")
    out.append("COMMIT;")
    return "\n".join(out) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=42, help="random seed (default 42)")
    parser.add_argument("--sql", metavar="FILE", help="write the SQL to FILE ('-' for stdout) instead of running psql")
    parser.add_argument("--host", help="overrides PGHOST")
    parser.add_argument("--port", help="overrides PGPORT")
    parser.add_argument("--dbname", help="overrides PGDATABASE")
    parser.add_argument("--user", help="overrides PGUSER")
    args = parser.parse_args()

    tables = generate(args.seed)
    sql = build_sql(tables, args.seed)
    for name, rows in tables.items():
        print(f"{name}: {len(rows):,} rows", file=sys.stderr)

    if args.sql:
        if args.sql == "-":
            sys.stdout.write(sql)
        else:
            with open(args.sql, "w", encoding="utf-8") as fh:
                fh.write(sql)
            print(f"Wrote {args.sql}", file=sys.stderr)
        return 0

    env = dict(os.environ)
    for flag, var in (("host", "PGHOST"), ("port", "PGPORT"), ("dbname", "PGDATABASE"), ("user", "PGUSER")):
        if getattr(args, flag):
            env[var] = getattr(args, flag)
    result = subprocess.run(["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-f", "-"],
                            input=sql, text=True, env=env, stdout=subprocess.DEVNULL)
    if result.returncode == 0:
        print("Loaded.", file=sys.stderr)
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
