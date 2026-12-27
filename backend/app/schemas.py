"""Typed views shared by the REST API and the MCP tools."""

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class OrderStatus(StrEnum):
    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    PREPARING = "PREPARING"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class DishView(BaseModel):
    dish_id: str
    name: str
    price: int = Field(description="Rupees")
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int = Field(description="0 (none) to 5 (very hot)")
    allergens: list[str]
    rating: float
    prep_minutes: int
    eta_minutes: int = Field(description="Preparation plus travel to the user's address")


class MenuDish(DishView):
    orderable: bool = Field(description="False when it breaks the user's diet or allergens, or is unavailable")
    blocked_because: list[str]


class RestaurantView(BaseModel):
    restaurant_id: str
    name: str
    city: str
    cuisine: str
    rating: float
    price_band: int = Field(description="1 (cheap) to 4 (expensive)")
    is_open: bool
    open_hours: str
    distance_km: float
    travel_minutes: int


class RestaurantMatch(RestaurantView):
    matching_dish_count: int
    dishes: list[DishView] = Field(description="Best matching dishes that are safe for this user")


class Excluded(BaseModel):
    """How many otherwise-matching dishes were left out, and why."""

    diet: int = 0
    allergens: int = 0
    restaurant_closed: int = 0
    examples: list[str] = Field(default_factory=list, description="For example: Prawn Curry contains shellfish")


class SearchResult(BaseModel):
    city: str
    applied_diet: str
    applied_avoid_allergens: list[str]
    total_matching_dishes: int
    restaurants: list[RestaurantMatch]
    excluded: Excluded
    alternatives: list[RestaurantMatch] = Field(
        description="Only when nothing matched the query: safe dishes meeting the other filters. "
        "These are NOT what the user asked for, so say so."
    )
    note: str


class MenuResult(BaseModel):
    restaurant: RestaurantView
    dishes: list[MenuDish]


class CartLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int
    spice_level: int
    veg_type: str
    allergens: list[str]


class CartView(BaseModel):
    restaurant: RestaurantView | None
    items: list[CartLine]
    total: int = Field(description="Rupees. Twiggy adds no fees or taxes on top")
    eta_minutes: int | None
    avoid_allergens: list[str] = Field(description="Profile allergens plus any added for this order")
    budget: int | None
    warnings: list[str]


class PreviewResult(BaseModel):
    confirmation_id: str = Field(description="Pass to place_order after the user agrees to this exact preview")
    expires_at: datetime
    cart: CartView
    delivery_address: str
    needs_second_confirmation: bool
    second_confirmation_reasons: list[str]
    next_step: str


class OrderLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int


class StatusEvent(BaseModel):
    status: OrderStatus
    at: datetime


class OrderView(BaseModel):
    order_id: str
    status: OrderStatus
    restaurant_id: str
    restaurant_name: str
    items: list[OrderLine]
    total: int
    delivery_address: str
    eta_minutes: int
    placed_at: datetime
    timeline: list[StatusEvent] = Field(description="Stages reached so far, oldest first")
    can_cancel: bool


class AssistantView(BaseModel):
    name: str
    seconds_ago: int = Field(description="Since its last request. Counted here, as browser clocks can be wrong")


class ProfileView(BaseModel):
    user_id: str
    name: str
    email: str | None
    city: str
    locality: str
    address_line: str
    diet: str
    allergens: list[str]
    budget: int | None
