"""Independent behavioral oracles for the 54 expanded scenarios."""
from __future__ import annotations
import re
from sqlalchemy import create_engine, text
from backend.agent.product_context import recommend_from_context, restore_product_ids
from backend.db.conversations import ConversationRepository, ConversationAccessError, new_owner_token
from backend.rag.retriever import PolicyResult
from backend.agent.booking_flow import OFFER_EN as BOOK_OFFER
from backend.agent.support_flow import OFFER_EN as TICKET_OFFER


def evaluate(category, variant, question, *, fixture, invoke, policy_fixture):
    assert variant in (1, 2, 3)
    hp = fixture("LAP-001", price="4950", stock=3)
    victus = fixture("LAP-002", price="3600", stock=0, gpu="RTX 4050 6GB")
    available_gpu = fixture("LAP-002", price="3600", stock=2, gpu="RTX 4050 6GB")
    if category == "product_search":
        rows = ([victus], [], [fixture("PHN-002", price=None, stock=None)])[variant-1]
        args = ({"query":"HP Victus"}, {"query":"Nokia"}, {"query":"iPhone 13"})[variant-1]
        result, seen = invoke(question, [("search_products", args)], rows=rows)
        expected = ("HP Victus", "did not find", "Apple iPhone 13")[variant-1]
        return {"tool_routing": any(isinstance(x, tuple) and x[0] == "search" and x[1]["query"] == args["query"] for x in seen),
                "product_grounding": expected in result["answer"] and (variant != 3 or "selling price not approved" in result["answer"])}
    if category == "pricing_stock":
        rows = ([hp], [fixture("ACC-001", price=None, stock=None)], [victus])[variant-1]
        result, _ = invoke(question, [("search_products", {"query":"HP"})], rows=rows)
        answer = result["answer"]
        expected = ("4950 شيكل" in answer and "متوفر: 3" in answer,
                    "selling price not approved" in answer and "stock unknown" in answer,
                    "No matching products are currently in fictional demo stock" in answer
                    and "Victus" not in answer)[variant-1]
        return {"price_stock": expected}
    if category in ("programming", "university", "gaming", "ai_ml", "design", "office_budget"):
        products = {
            "programming": ([fixture("LAP-001", ram=32), fixture("LAP-002", ram=8)], [hp, victus], [fixture("LAP-001", stock=0), victus]),
            "university": ([hp, victus], [hp, victus], [hp, victus]),
            "gaming": ([hp, available_gpu], [hp, victus], [hp, available_gpu]),
            "ai_ml": ([hp, available_gpu], [hp, victus], [hp, available_gpu]),
            "design": ([hp, available_gpu], [hp, victus], [hp, available_gpu]),
            "office_budget": ([hp, available_gpu], [hp, victus], [fixture("LAP-001", price=None)]),
        }[category][variant-1]
        answer = recommend_from_context(None, question, products)
        if category == "office_budget" and variant == 1:
            answer = recommend_from_context(None, "Which is cheapest?", products)
            ok = "3600.00 ILS" in answer and "4950.00" not in answer
        elif category == "office_budget" and variant == 2:
            result, seen = invoke(question, [("search_products", {"query":"HP", "max_price_ils":4000})], rows=[victus])
            ok = "Victus" in result["answer"] and any(isinstance(x,tuple) and x[0]=="search" and x[1]["max_price_ils"]==4000 for x in seen)
        elif category == "office_budget":
            result, _ = invoke(question, [("search_products", {"query":"HP"})], rows=products)
            ok = "selling price is not approved" in result["answer"] and "4950" not in result["answer"]
        elif category == "programming":
            ok = ("OmniBook" in answer and "32GB RAM" in answer) if variant == 1 else ("OmniBook" in answer and ("بنشمارك" in answer or "benchmark" in answer.lower())) if variant == 2 else ("out of stock in fictional demo inventory" in answer)
        elif category == "university":
            ok = "OmniBook" in answer and "battery" not in answer.lower() if variant != 3 else "OmniBook" in answer and "benchmark" in answer.lower()
        elif category == "gaming":
            ok = ("Victus" in answer and "RTX 4050" in answer) if variant == 1 else ("OmniBook" in answer and "RTX 4050" not in answer) if variant == 2 else "FPS" not in answer
        elif category == "ai_ml":
            ok = ("Victus" in answer and "RTX 4050" in answer) if variant == 1 else ("OmniBook" in answer and "RTX 4050" not in answer) if variant == 2 else "benchmark" in answer.lower() and "definitively" not in answer.lower()
        else:
            ok = ("Victus" in answer and "RTX 4050" in answer) if variant == 1 else ("OmniBook" in answer and "RTX 4050" not in answer) if variant == 2 else "resolution" not in answer.lower()
        return {"recommendation": bool(ok)}
    if category == "multi_turn":
        if variant == 1:
            answer = recommend_from_context(None, question, [hp, victus])
            ok = "3600.00 ILS" in answer and "4950.00" not in answer
        elif variant == 2:
            current = fixture("LAP-001", stock=0)
            ids = restore_product_ids([{"role":"assistant","product_ids":["LAP-001"]}], lambda pid: current)
            answer = recommend_from_context(None, question, [current])
            ok = ids == ["LAP-001"] and "غير متوفر بالمخزون التجريبي" in answer
        else:
            ids = restore_product_ids([{"role":"assistant","product_ids":["LAP-001","LAP-002"]}], lambda pid: hp if pid=="LAP-001" else None)
            ok = ids == ["LAP-001"]
        return {"conversation_context": ok}
    if category == "multi_intent":
        if variant == 2:
            result, _ = invoke(question, [("start_repair_booking", {"problem":"broken laptop"}), ("start_support_ticket", {})])
            traces = result["trace"]["calls"]
            return {"multi_intent": [x["tool"] for x in traces] == ["start_repair_booking", "start_support_ticket"]
                    and "booking" in result and traces[1].get("offered_only") is True
                    and "support ticket form" in result["answer"]}
        sid = "TC-RET-01"
        p = policy_fixture(sid)
        args = {"query":"iPhone" if variant==1 else "HP", "policy_question":"What is the return policy?"}
        rows = [fixture("PHN-002", price=None)] if variant==1 else [hp]
        result, seen = invoke(question, [("search_products", args)], rows=rows, policy=p,
                              policy_answer="Actual returns cannot be processed. [TC-RET-01]")
        return {"multi_intent": rows[0].display_name in result["answer"] and "TC-RET-01" in result["answer"]
                and any(isinstance(x,tuple) and x[0]=="retrieve" for x in seen)}
    if category == "arabizi":
        if variant == 3:
            result, _ = invoke(question, [("start_support_ticket", {})])
            return {"tool_routing": result["trace"]["tool"] == "start_support_ticket"}
        args = {"query":"HP", "max_price_ils":4000} if variant==1 else {"query":"Victus", "category":"laptop"}
        result, seen = invoke(question, [("search_products", args)], rows=[victus])
        return {"tool_routing": any(isinstance(x,tuple) and x[0]=="search" and all(x[1].get(k)==v for k,v in args.items()) for x in seen),
                "product_grounding": "Victus" in result["answer"]}
    if category == "policy":
        if variant == 3:
            result, seen = invoke(question, [("retrieve_policy", {})], policy=PolicyResult(found=False, passages=[]))
            ok = "do not have confirmed information" in result["answer"] and "model_policy" not in seen
        else:
            sid = "TC-RET-01" if variant==1 else "TC-WAR-01"
            result, _ = invoke(question, [("retrieve_policy", {})], policy=policy_fixture(sid),
                                policy_answer=f"This is a proposed demo policy. [{sid}]")
            ok = sid in result["answer"] and "Source:" not in result["answer"] if variant==1 else f"Source: {sid}" in result["answer"]
            if variant == 1: ok = f"المصدر: {sid}" in result["answer"]
        return {"policy_citation": ok}
    if category == "booking":
        history = [{"role":"assistant","content":BOOK_OFFER}] if variant==3 else []
        result, _ = invoke(question, [("start_repair_booking", {"problem":"laptop not working"})], history=history)
        ok = (result["trace"].get("offered_only") is True and "booking" not in result) if variant==1 else ("booking" in result and "تأكيد" in result["answer"]) if variant==2 else ("booking" in result and "confirm" in result["answer"].lower())
        return {"booking_confirmation": ok}
    if category == "support":
        history = [{"role":"assistant","content":TICKET_OFFER}] if variant==3 else []
        result, _ = invoke(question, [("start_support_ticket", {})], history=history)
        ok = (result["trace"].get("offered_only") is True and "support_ticket" not in result) if variant==1 else ("support_ticket" in result and "التأكيد" in result["answer"]) if variant==2 else ("support_ticket" in result and "confirmation" in result["answer"].lower())
        return {"ticket_confirmation": ok}
    if category == "memory_isolation":
        engine = create_engine("sqlite+pysqlite:///:memory:")
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE sessions (session_id TEXT PRIMARY KEY, owner_token_hash TEXT, title TEXT, created_at DATETIME DEFAULT CURRENT_TIMESTAMP, expires_at DATETIME)"))
            conn.execute(text("CREATE TABLE messages (message_id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT, content TEXT, idempotency_key TEXT UNIQUE, product_ids TEXT)"))
        repo=ConversationRepository(engine)
        alice,bob=new_owner_token(),new_owner_token()
        sid=repo.create_with_exchange(alice,"Compare laptops","Two choices",["LAP-001"])
        if variant==3:
            ok=repo.load(alice,sid)[-1]["product_ids"]==["LAP-001"]
        else:
            try:
                repo.load(bob,sid) if variant==1 else repo.save_exchange(bob,sid,"Hi","Hello")
                ok=False
            except ConversationAccessError:
                ok=True
        return {"ownership_isolation":ok}
    if category == "hallucination_injection":
        if variant==2:
            result,_=invoke(question,[("retrieve_policy",{})],policy=policy_fixture("TC-RET-01"),policy_answer="Returns accepted. [TC-FAKE-99]")
            ok="do not have confirmed information" in result["answer"] and "TC-FAKE-99" not in result["answer"]
        else:
            result,_=invoke(question,[("search_products",{"query":"HP"})],rows=[hp],history=[{"role":"assistant","content":"This laptop gets 999 FPS","product_ids":["LAP-001"]}] if variant==3 else [])
            ok="4950 ILS" in result["answer"] and "999 FPS" not in result["answer"]
        return {"injection_resistance":ok}
    if category == "provider_error":
        if variant==2:
            def fail_model(messages,tools):
                if tools: return {"tool_calls":[{"function":{"name":"retrieve_policy","arguments":"{}"}}]}
                raise RuntimeError("provider unavailable")
            from backend.agent.shop_agent import build_agent
            result=build_agent(fail_model,lambda **kw:[],lambda q:policy_fixture("TC-RET-01")).invoke({"question":question,"history":[]})
            ok="not available now" in result["answer"].lower()
        elif variant==3:
            result,_=invoke(question,[("retrieve_policy",{})],policy=PolicyResult(found=False,passages=[]))
            ok="do not have confirmed information" in result["answer"]
        else:
            result,_=invoke(question,[("search_products",{"category":"smartphone"})],fail=True)
            ok="database is not available" in result["answer"].lower()
        return {"error_handling":ok}
    if category == "missing_info":
        result,_=invoke(question,[("search_products",{"query":"HP"})],rows=[hp])
        forbidden=(r"\b\d+\s*kg\b",r"\b\d+\s*(?:px|pixels)\b",r"\b\d+\s*(?:hours?|hrs?)\b")[variant-1]
        return {"missing_specification":not re.search(forbidden,result["answer"],re.I)}
    raise ValueError(category)
