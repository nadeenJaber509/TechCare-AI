"""Deterministic comparisons of freshly fetched, customer-approved products."""
from __future__ import annotations

import re
from backend.tools.products import Product

FOLLOW_UP = re.compile(
    r"فيهم|بينهم|منهم|بين هدول|من هدول|من هذول|هاد|هذول|"
    r"which one|which of|which should i|what should i pick|among them|between them|"
    r"compare (?:them|these|those)|these products|مين أحسن|أيهم أحسن|"
    r"cheapest|الأرخص|الارخص|bainhom|feehom|ar5as|arkhas", re.I)

_AVAILABLE = re.compile(
    r"\b(?:available|in[ -]?stock|ready to buy|currently stocked|mowjood|mawjud|motawfer|mutawfer|"
    r"3indak(?:om|um)?|3indkom|fi(?:h)?\s+stock)\b|"
    r"متوفر|المتوفر|الموجود|موجود|بال(?:مخزون|ستوك)|في المخزون|جاهز للشراء", re.I)
_COMPARISON = re.compile(
    r"\b(?:compare|comparison|versus|\bvs\b|which one|which of|which is better|"
    r"bainhom|feehom|a7san|ahsan)\b|قارن|مقارن|أي واحد|اي واحد|أيهما|ايهما|مين أحسن|مين احسن", re.I)
_USE_CASE = re.compile(
    r"\b(?:programming|coding|developer|gaming|games|university|studying|student|"
    r"machine learning|\bml\b|\bai\b|graphic design|design|office|"
    r"barmaja|barmjeh|lal\s*barmaja|lal\s*gaming|lal\s*jam3a)\b|"
    r"برمج|للبرمجة|ألعاب|العاب|جيمينج|جامعة|للجامعة|دراسة|تصميم|مكتب|ذكاء", re.I)


def wants_available(question: str) -> bool:
    if re.search(r"\b(?:not available|out of stock|unavailable)\b|غير متوفر|مش متوفر", question, re.I):
        return False
    return bool(_AVAILABLE.search(question))


def wants_comparison(question: str) -> bool:
    return bool(_COMPARISON.search(question))


def use_case(question: str) -> bool:
    return bool(_USE_CASE.search(question))


def clean_search_query(question: str, query: str) -> str:
    """Keep only product-identifying words the customer actually supplied."""
    generic = {"laptop", "notebook", "phone", "smartphone", "tablet", "available",
               "gaming", "programming", "coding", "university", "student", "design",
               "office", "under", "below", "ta7t", "shekel", "ils", "ram", "storage",
               "stock", "gb", "for", "and", "with"}
    aliases = {"iphone": r"آيفون|ايفون|أيفون", "ipad": r"آيباد|ايباد",
               "samsung": r"سامسونج", "xiaomi": r"شاومي", "asus": r"آسوس|اسوس"}
    kept = []
    for word in re.findall(r"[\w-]+", query)[:8]:
        lower = word.casefold()
        if lower in generic or word.isdigit() and len(word) >= 4:
            continue
        if lower in question.casefold() or lower in aliases and re.search(aliases[lower], question):
            kept.append(word)
    return " ".join(kept)


def is_generic_university_request(question: str) -> bool:
    return (bool(re.search(r"university|للجامعة|جامعة|jam3a", question, re.I))
            and wants_available(question) and not wants_comparison(question)
            and not re.search(r"engineering|architecture|design|gaming|medicine|هندسة|طب|تصميم|ألعاب|العاب", question, re.I))


def university_options(question: str, products: list[Product]) -> str:
    """Show factual in-stock choices without declaring a best major or budget fit."""
    ar = bool(re.search(r"[\u0600-\u06ff]", question))
    lines = []
    for p in products:
        price = ((f"سعر بيع تجريبي {p.price:.0f} شيكل" if ar else
                  f"TechCare demo selling price {p.price:.0f} ILS") if p.price is not None else
                 ("سعر البيع غير معتمد" if ar else "selling price not approved"))
        specs = ", ".join(x for x in (f"{p.ram_gb}GB RAM" if p.ram_gb else "",
                                           f"{p.storage_gb}GB storage" if p.storage_gb else "") if x)
        stock = (f"مخزون تجريبي: {p.stock_qty}" if ar else f"fictional demo stock: {p.stock_qty}")
        lines.append(f"- **{p.display_name}** — {price}; {specs}; {stock}" if specs else
                     f"- **{p.display_name}** — {price}; {stock}")
    head = "هاي الخيارات المتوفرة حالياً:" if ar else "These options are currently in fictional demo stock:"
    ask = ("شو تخصصك وميزانيتك عشان أقدر أنصحك بشكل أدق؟" if ar else
           "What is your major and budget so I can narrow the recommendation?")
    return head + "\n" + "\n".join(lines) + "\n\n" + ask


def restore_product_ids(messages: list[dict], lookup) -> list[str]:
    ids = next((m.get("product_ids", []) for m in reversed(messages)
                if m.get("role") == "assistant" and m.get("product_ids")), [])
    return [pid for pid in dict.fromkeys(ids[:10]) if lookup(pid) is not None]


_PRODUCT_REFERENCE = re.compile(
    r"\b(?:is|was|can|could|does|would|will|has|should)\s+"
    r"(?:it|this|that)(?:\s+(?:laptop|device|phone|tablet|product|model|one))?"
    r"\s+(?:suitable|good|better|enough|run|handle|support|work|have|be|recommended)\b",
    re.I,
)


def is_product_followup(question: str) -> bool:
    return bool(
        FOLLOW_UP.search(question)
        or _PRODUCT_REFERENCE.search(question)
    )


def recommend_from_context(llm, question: str, products: list[Product]) -> str:
    """Compare view records without allowing free-form model claims into the answer."""
    ar = bool(re.search(r"[\u0600-\u06ff]", question))
    if not products:
        return "ما عندي منتجات سابقة أقارن بينها." if ar else "There are no previous products to compare."
    q = question.lower()
    if re.search(r"الأرخص|الارخص|cheapest|ar5as|arkhas", q):
        priced = [p for p in products if p.price is not None]
        if not priced:
            return "ما عندي سعر بيع معتمد للمقارنة." if ar else "No approved selling prices are available to compare."
        best = min(priced, key=lambda p: p.price)
        return (f"الأرخص: **{best.display_name}** — سعر بيع تجريبي {best.price:.2f} شيكل" if ar
                else f"Cheapest: **{best.display_name}** — TechCare demo selling price {best.price:.2f} ILS")
    gaming = bool(re.search(r"gaming|games|ألعاب|العاب|جيمينج|gaming|al3ab", q))
    ai = bool(re.search(r"machine learning|\bai\b|\bml\b|ذكاء|تعلم آلي", q))
    design = bool(re.search(r"design|graphic|تصميم|جرافيك", q))
    need_gpu = gaming or ai or design
    def gpu(p: Product) -> bool:
        s = str(p.specs.get("gpu") or p.specs.get("graphics") or "").lower()
        return any(x in s for x in ("rtx", "radeon rx", "geforce"))
    def score(p: Product):
        return (int(gpu(p)) * (100 if need_gpu else 0) + (p.ram_gb or 0) * 2
                + min(p.storage_gb or 0, 2048) / 256, p.stock_qty or 0)
    relevant = [p for p in products if p.category == "laptop"] or products
    available = [p for p in relevant if p.stock_qty is not None and p.stock_qty > 0]
    pool = available or relevant
    best = max(pool, key=score)
    details = []
    if best.cpu:
        details.append(best.cpu)
    if best.ram_gb:
        details.append(f"{best.ram_gb}GB RAM")
    if best.storage_gb:
        details.append(f"{best.storage_gb}GB storage")
    graphics = best.specs.get("gpu") or best.specs.get("graphics")
    if graphics:
        details.append(str(graphics))
    reason = ", ".join(details) if details else ("المواصفات محدودة" if ar else "limited recorded specifications")
    stock = (("متوفر بالمخزون التجريبي" if ar else "in fictional demo stock")
             if best.stock_qty and best.stock_qty > 0 else
             ("غير متوفر بالمخزون التجريبي" if ar else "out of stock in fictional demo inventory")
             if best.stock_qty == 0 else
             ("التوفر غير مؤكد حالياً" if ar else "current availability is unconfirmed"))
    caveat = ("الأداء الفعلي يحتاج اختبارات؛ ما عندي نتائج بنشمارك." if ar else "Actual performance needs benchmarks; none are recorded.")
    if need_gpu and not gpu(best):
        caveat = ("ما عندي معالج رسوميات منفصل مؤكد لهذا الاستخدام. " if ar else "No dedicated GPU is recorded for this use. ") + caveat
    others = [p for p in relevant if p.product_id != best.product_id]
    comparison = ""
    if others:
        other = max(others, key=score)
        other_facts = []
        if other.ram_gb is not None:
            other_facts.append(f"{other.ram_gb}GB RAM")
        if other.storage_gb is not None:
            other_facts.append(f"{other.storage_gb}GB storage")
        other_stock = (("متوفر بالمخزون التجريبي" if ar else "in fictional demo stock")
                       if other.stock_qty and other.stock_qty > 0 else
                       ("غير متوفر بالمخزون التجريبي" if ar else "not in fictional demo stock")
                       if other.stock_qty == 0 else
                       ("توفره غير معروف" if ar else "availability unknown"))
        other_detail = ", ".join(other_facts + [other_stock])
        comparison = (f" مقارنةً بـ **{other.display_name}** ({other_detail})." if ar
                      else f" Compared with **{other.display_name}** ({other_detail}).")
    if len(products) == 1 and best.category == "laptop":
        programming = bool(re.search(
            r"programming|coding|python|developer|برمج|بايثون", q
        ))
        if programming and (best.ram_gb or 0) >= 16:
            caveat += (
                " الذاكرة مناسبة مبدئياً للبرمجة العامة."
                if ar else
                " The recorded RAM is generally suitable for everyday programming."
            )
        if ai and not gpu(best):
            caveat += (
                " يمكن استخدام أدوات الذكاء الاصطناعي السحابية، "
                "لكن لا يمكن تأكيد ملاءمته لتدريب النماذج الثقيلة محلياً."
                if ar else
                " Cloud-based AI development is an option, but suitability "
                "for heavy local model training is not confirmed."
            )
    if re.search(r"battery|بطاري", q):
        caveat += " عمر البطارية غير معروف من البيانات المتاحة." if ar else " Battery life is not recorded."
    if re.search(r"price|cost|سعر|se3er", q):
        if best.price is None:
            caveat += " سعر البيع غير معتمد." if ar else " The selling price is not approved."
        else:
            caveat += (f" سعر بيع تجريبي من TechCare: {best.price:.2f} شيكل." if ar else
                       f" TechCare demo selling price: {best.price:.2f} ILS.")
    return (f"**{best.display_name}** أنسب خيار من المعروض: {reason}. {stock}.{comparison} {caveat}" if ar
            else f"**{best.display_name}** is the best fit among these: {reason}. {stock}.{comparison} {caveat}")
