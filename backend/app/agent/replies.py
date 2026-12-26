"""Replies written by code: what happened after a yes must be reported even if the model is unreachable."""

from typing import Any

from app.agent.understanding import Language

_PLACED: dict[Language, str] = {
    "English": "Order placed! {items} from {place}, ₹{total}, arriving in about {eta} minutes. I'll post updates here.",
    "Hinglish": "Order ho gaya! {place} se {items}, ₹{total}, lagbhag {eta} minute mein. Updates yahin milenge.",
    "Hindi": "ऑर्डर हो गया! {place} से {items}, ₹{total}, लगभग {eta} मिनट में। अपडेट यहीं मिलेंगे।",
}
_ASK_AGAIN: dict[Language, str] = {
    "English": "Just checking before I place it. {reasons}. Are you sure you want to go ahead?",
    "Hinglish": "Order karne se pehle ek baar aur. {reasons}. Pakka order kar doon?",
    "Hindi": "ऑर्डर करने से पहले एक बार और पूछ रहा हूँ। {reasons}. क्या पक्का ऑर्डर कर दूँ?",
}
_NOT_PLACED: dict[Language, str] = {
    "English": "I did not place the order. {why}",
    "Hinglish": "Order nahi hua. {why}",
    "Hindi": "ऑर्डर नहीं हुआ। {why}",
}


def list_items(items: list[dict[str, Any]]) -> str:
    return ", ".join(f"{item['quantity']} × {item['name']}" for item in items)


def order_placed(language: Language, order: dict[str, Any]) -> str:
    return _PLACED[language].format(
        items=list_items(order["items"]), place=order["restaurant_name"], total=order["total"], eta=order["eta_minutes"]
    )


def ask_again(language: Language, reasons: list[str]) -> str:
    return _ASK_AGAIN[language].format(reasons=". ".join(reasons))


def not_placed(language: Language, why: str) -> str:
    return _NOT_PLACED[language].format(why=why)


def preview(shown: dict[str, Any]) -> str:
    cart = shown["cart"]
    warning = "".join(f" {reason}." for reason in shown["second_confirmation_reasons"])
    return (
        f"Your order from {cart['restaurant']['name']}: {list_items(cart['items'])}. Total ₹{cart['total']}, about "
        f"{cart['eta_minutes']} minutes to {shown['delivery_address']}.{warning} Shall I place it?"
    )
