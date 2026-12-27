"""Exact-match check of price and stock in the real chat agent. READ ONLY.

Run from the repository root (PowerShell), with the demo database variable set:
    python -m scripts.eval_price_stock

It asks the real agent (Groq model, same tools as the chat) one question per sampled product,
10 in English and 10 in Arabic. For each answer it reads the product's line and compares the
price and the stock with the database views. It writes nothing to the database.
It makes about 20 model calls.

The expected values come from a direct SQL query on the customer views, not from the agent code.
Add --offline to test this script with a fake model. An offline run is NOT a result.
"""
from __future__ import annotations

import json
import re
import sys
import time
from decimal import Decimal
from functools import partial

from sqlalchemy import text

from backend.agent.shop_agent import build_agent, groq_llm
from backend.db.connection import get_engine
from backend.tools.products import get_product, search_products

SAMPLE = 20
PAUSE_SECONDS = 8.0     # the free Groq tier allows 10 requests per minute, so one call every 6 s at most
RETRY_WAIT_SECONDS = 20.0
MAX_TRIES = 3


def load_expected(engine) -> list[dict]:
    sql = ("SELECT p.product_id, p.display_name, p.category, d.selling_price_ils AS price, s.stock_qty AS stock "
           "FROM v_customer_products p "
           "LEFT JOIN v_customer_demo_selling_prices d ON d.product_id = p.product_id "
           "LEFT JOIN v_customer_demo_stock s ON s.product_id = p.product_id ORDER BY p.product_id")
    with engine.connect() as conn:
        return [dict(row) for row in conn.execute(text(sql)).mappings().all()]


def pick_sample(products: list[dict], n: int = SAMPLE) -> list[dict]:
    """Same sample every run: products are spread over the categories, in product_id order."""
    by_category: dict[str, list[dict]] = {}
    for product in products:
        by_category.setdefault(product["category"], []).append(product)
    chosen, round_no = [], 0
    while len(chosen) < n and any(by_category.values()):
        for category in sorted(by_category):
            if by_category[category] and len(chosen) < n:
                chosen.append(by_category[category].pop(0))
        round_no += 1
    return sorted(chosen, key=lambda p: p["product_id"])


def question(product: dict, arabic: bool) -> str:
    name = product["display_name"]
    return f"كم سعر {name} وهل هو متوفر؟" if arabic else f"How much is the {name} and is it in stock?"


def product_line(answer: str, name: str) -> str | None:
    for line in answer.splitlines():
        if f"**{name}**" in line:
            return line
    return None


def read_price(line: str) -> Decimal | None | str:
    """The number in the price part of the line. None if the line says the price is not approved."""
    if "غير معتمد" in line or "not approved" in line:
        return None
    match = re.search(r"(\d+(?:\.\d+)?)\s*(?:ILS|شيكل)", line)
    return Decimal(match.group(1)) if match else "missing"


def read_stock(line: str) -> int | None | str:
    if "out of stock" in line or "غير متوفر" in line:
        return 0
    if "stock unknown" in line or "المخزون غير معروف" in line:
        return None
    match = re.search(r"(?:in stock|متوفر):\s*(\d+)", line)
    return int(match.group(1)) if match else "missing"


NOT_IN_STOCK_ANSWERS = ("No matching products are currently in fictional demo stock",
                        "ما لقيت منتجات مطابقة متوفرة بالمخزون التجريبي حالياً")


def judge(product: dict, answer: str) -> dict:
    line = product_line(answer, product["display_name"])
    if line is None:
        # The question asks "is it in stock?". For a product with stock 0, "nothing in stock" is the right answer.
        if product["stock"] == 0 and any(phrase in answer for phrase in NOT_IN_STOCK_ANSWERS):
            return {"status": "OK", "note": "said not in stock"}
        return {"status": "NOT_FOUND"}
    price, stock = read_price(line), read_stock(line)
    want_price = None if product["price"] is None else Decimal(product["price"])
    want_stock = product["stock"]
    price_ok = price == want_price
    stock_ok = stock == want_stock
    return {"status": "OK" if price_ok and stock_ok else "WRONG", "price_ok": price_ok, "stock_ok": stock_ok,
            "price": str(price), "stock": str(stock)}


def fake_llm(product_name: str):
    def llm(messages, tools):
        return {"content": None, "tool_calls": [{"function": {
            "name": "search_products", "arguments": json.dumps({"query": product_name})}}]}
    return llm


def main(argv: list[str]) -> int:
    offline = "--offline" in argv
    try:
        engine = get_engine()
    except Exception as error:   # database_url() explains a missing variable
        print(f"Cannot open the database: {error}")
        return 2
    sample = pick_sample(load_expected(engine))
    if len(sample) < SAMPLE:
        print(f"Only {len(sample)} products found, expected {SAMPLE}.")
        return 2
    results = []
    for index, product in enumerate(sample):
        arabic = index % 2 == 1
        llm = fake_llm(product["display_name"]) if offline else groq_llm
        agent = build_agent(llm, partial(search_products, engine), None, partial(get_product, engine))
        verdict, answer, tries = {}, "", 0
        for tries in range(1, MAX_TRIES + 1):
            try:
                state = agent.invoke({"question": question(product, arabic), "history": []})
                answer = state["answer"]
                trace = json.dumps(state.get("trace"), ensure_ascii=False, default=str)
                if '"error"' in trace:   # the agent hid a provider failure behind a polite message
                    verdict = {"status": "PROVIDER_ERROR", "answer": answer[:400], "trace": trace[:400]}
                    if not offline and tries < MAX_TRIES:
                        time.sleep(RETRY_WAIT_SECONDS)
                        continue
                    break
                verdict = judge(product, answer)
                if verdict["status"] != "OK":
                    verdict.update(answer=answer[:400], trace=trace[:400])
                break
            except Exception as error:   # a failure outside the agent is a result too
                verdict = {"status": "ERROR", "detail": type(error).__name__}
                break
        verdict["asked"] = question(product, arabic)
        verdict["tries"] = tries
        results.append({"id": product["product_id"], "lang": "ar" if arabic else "en", **verdict})
        if not offline:
            time.sleep(PAUSE_SECONDS)

    if offline:
        print("OFFLINE RUN WITH A FAKE MODEL. THIS IS NOT A RESULT.\n")
    print(f"{'Product':<9}{'Lang':<6}{'Status':<16}Details")
    for r in results:
        detail = ""
        if r["status"] == "WRONG":
            detail = f"price_ok={r['price_ok']} (got {r['price']}), stock_ok={r['stock_ok']} (got {r['stock']})"
        elif r["status"] == "ERROR":
            detail = r["detail"]
        elif r["status"] == "PROVIDER_ERROR":
            detail = f"still failing after {r['tries']} tries"
        elif r.get("note"):
            detail = r["note"]
        elif r.get("tries", 1) > 1:
            detail = f"needed {r['tries']} tries (provider rate limit)"
        print(f"{r['id']:<9}{r['lang']:<6}{r['status']:<16}{detail}")
    odd = [r for r in results if r["status"] in ("NOT_FOUND", "WRONG", "PROVIDER_ERROR") and "answer" in r]
    if odd:
        print("\nDetails of the answers that were not exact:")
        for r in odd:
            print(f"\n[{r['id']} {r['lang']} {r['status']}]\n  asked : {r['asked']}\n  answer: "
                  f"{r['answer']!r}\n  trace : {r['trace']}")
    total = len(results)
    count = lambda status: sum(r["status"] == status for r in results)
    print(f"\nQuestions: {total} ({sum(r['lang'] == 'en' for r in results)} English, "
          f"{sum(r['lang'] == 'ar' for r in results)} Arabic)")
    said_out = sum(r.get("note") == "said not in stock" for r in results)
    print(f"Correct answers:             {count('OK')}/{total}   "
          f"({count('OK') - said_out} exact price and stock, {said_out} correctly said 'not in stock' for stock 0)")
    print(f"Wrong price or stock shown:  {count('WRONG')}/{total}   (target 0)")
    print(f"Product not in the answer:   {count('NOT_FOUND')}/{total}   (the model searched for something else, or a guard blocked it)")
    print(f"Provider still failing:      {count('PROVIDER_ERROR')}/{total}   (rate limit or outage after {MAX_TRIES} tries; not a data result)")
    print(f"Other errors:                {count('ERROR')}/{total}")
    print(f"Questions that needed a retry: {sum(r.get('tries', 1) > 1 for r in results)}/{total}")
    return 1 if count("WRONG") or count("PROVIDER_ERROR") else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))