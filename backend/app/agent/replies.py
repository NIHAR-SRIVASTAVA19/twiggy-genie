"""Replies written by code: what happened after a yes must be reported even if the model is unreachable."""

import re
from typing import Any

_HINGLISH = re.compile(r"\b(haan|haanji|han|ji|kar|karo|do|theek|thik|bilkul|hai)\b")

_PLACED = {
    "en": "Order placed! {items} from {place}, ₹{total}, arriving in about {eta} minutes. I'll post updates here.",
    "hinglish": "Order ho gaya! {place} se {items}, ₹{total}, lagbhag {eta} minute mein. Updates yahin milenge.",
    "hi": "ऑर्डर हो गया! {place} से {items}, ₹{total}, लगभग {eta} मिनट में। अपडेट यहीं मिलेंगे।",
}
_ASK_AGAIN = {
    "en": "Just checking before I place it. {reasons}. Are you sure you want to go ahead?",
    "hinglish": "Order karne se pehle ek baar aur. {reasons}. Pakka order kar doon?",
    "hi": "ऑर्डर करने से पहले एक बार और पूछ रहा हूँ। {reasons}. क्या पक्का ऑर्डर कर दूँ?",
}
_NOT_PLACED = {
    "en": "I did not place the order. {why}",
    "hinglish": "Order nahi hua. {why}",
    "hi": "ऑर्डर नहीं हुआ। {why}",
}


def _language(message: str) -> str:
    if re.search(r"[\u0900-\u097F]", message):
        return "hi"
    return "hinglish" if _HINGLISH.search(message.lower().replace("do it", "")) else "en"


def list_items(items: list[dict[str, Any]]) -> str:
    return ", ".join(f"{item['quantity']} × {item['name']}" for item in items)


def order_placed(message: str, order: dict[str, Any]) -> str:
    return _PLACED[_language(message)].format(
        items=list_items(order["items"]), place=order["restaurant_name"], total=order["total"], eta=order["eta_minutes"]
    )


def ask_again(message: str, reasons: list[str]) -> str:
    return _ASK_AGAIN[_language(message)].format(reasons=". ".join(reasons))


def not_placed(message: str, why: str) -> str:
    return _NOT_PLACED[_language(message)].format(why=why)


def preview(shown: dict[str, Any]) -> str:
    cart = shown["cart"]
    warning = "".join(f" {reason}." for reason in shown["second_confirmation_reasons"])
    return (
        f"Your order from {cart['restaurant']['name']}: {list_items(cart['items'])}. Total ₹{cart['total']}, about "
        f"{cart['eta_minutes']} minutes to {shown['delivery_address']}.{warning} Shall I place it?"
    )
