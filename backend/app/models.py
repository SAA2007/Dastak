from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class OrderStatus(str, Enum):
    AUTO_REPLIED = "AUTO_REPLIED"
    OP_MESSAGE = "OP_MESSAGE"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    NEEDS_INFO = "NEEDS_INFO"
    APPROVED = "APPROVED"
    BATCHED = "BATCHED"
    DISPATCHED = "DISPATCHED"
    DELIVERED = "DELIVERED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"


class VehicleType(str, Enum):
    ON_FOOT = "ON_FOOT"
    E_BIKE = "E_BIKE"
    MOTORBIKE = "MOTORBIKE"
    LOADER_VAN = "LOADER_VAN"


class OperatorProfile(BaseModel):
    operator_id: str
    username: str = ""
    name: str
    role: str = "Operator"
    assigned_vendor_id: Optional[str] = None
    assigned_vendor_name: Optional[str] = None
    last_active_at: str
    created_at: str


class OperatorAuthRequest(BaseModel):
    username: Optional[str] = None
    password: Optional[str] = None
    name: Optional[str] = None
    role: str = "Operator"


class CreateOperatorRequest(BaseModel):
    username: str
    name: str
    password: str
    role: Literal["Operator", "Admin", "Lala"] = "Operator"
    assigned_vendor_id: Optional[str] = None
    admin_operator_id: str


class CreateVendorRequest(BaseModel):
    name: str
    location_type: Literal["INSIDE_GIKI", "OUTSIDE_GIKI"] = "INSIDE_GIKI"
    zone_id: str = "TUC_SHOP"
    category: str = "General"
    service_type: str = "Food & Drinks"
    solo_fee_pkr: int = 60
    open_hour_pkt: int = 0
    close_hour_pkt: int = 24
    cutoff_note: str = ""


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class PolishDeclineRequest(BaseModel):
    raw_note: str
    reason: str = ""


class FeedbackItem(BaseModel):
    feedback_id: str
    customer_key: str = "CUST-SYN"
    customer_alias: str = "Student"
    customer_phone_masked: str = ""
    vendor_name: str = "General"
    rating: Optional[int] = None
    category: str = "General"
    message: str
    status: Literal["NEW", "REVIEWED"] = "NEW"
    created_at: str
    is_synthetic: bool = True


class CreateFeedbackRequest(BaseModel):
    customer_key: str = "CUST-SYN"
    customer_alias: str = "Operator Entry"
    customer_phone_masked: str = ""
    vendor_name: str = "General"
    rating: Optional[int] = None
    category: str = "General"
    message: str


class Zone(BaseModel):
    zone_id: str
    name: str
    cluster: str
    region_group: Literal["INSIDE_GIKI", "OUTSIDE_GIKI"] = "INSIDE_GIKI"
    zone_type: Literal["DESTINATION", "VENDOR_HUB"] = "DESTINATION"
    lat: float
    lng: float
    minutes_from_hub: int
    solo_delivery_pkr: int
    notes: str = ""


class Vendor(BaseModel):
    vendor_id: str
    name: str
    location_type: Literal["INSIDE_GIKI", "OUTSIDE_GIKI"]
    zone_id: str
    category: str
    service_type: str = "Food & Drinks"
    base_batch_fee_pkr: int
    solo_fee_pkr: int
    min_order_pkr: int = 0
    cutoff_note: str = ""
    open_hour_pkt: int = 0
    close_hour_pkt: int = 24
    is_synthetic: bool = True


class InventoryItem(BaseModel):
    item_id: str
    vendor_id: str
    vendor_name: str
    name: str
    aliases: list[str] = Field(default_factory=list)
    category: str
    unit: str = "pcs"
    price_pkr: int
    weight_kg: float = 0.5
    stock_available: int
    stock_reserved: int = 0
    stock_confirmed: int = 0
    fragile: bool = False
    is_synthetic: bool = True


class PolicyChunk(BaseModel):
    policy_id: str
    vendor_id: str = "ALL"
    visibility: Literal["PUBLIC", "INTERNAL"] = "PUBLIC"
    title: str
    content: str
    tags: list[str] = Field(default_factory=list)
    updated_at: str


class OrderLineItem(BaseModel):
    item_id: str
    item_name: str
    vendor_id: str
    quantity: int
    unit_price_pkr: int
    weight_kg: float
    line_total_pkr: int


class OrderPublic(BaseModel):
    order_id: str
    customer_key: str = "CUST-SYN"
    customer_alias: str
    customer_phone_masked: str
    raw_message: str
    channel: Literal["whatsapp", "simulator"] = "whatsapp"
    intent: Literal["ORDER", "INQUIRY", "AMBIGUOUS"] = "ORDER"
    items: list[OrderLineItem] = Field(default_factory=list)
    vendor_id: str = "N/A"
    vendor_name: str = "N/A"
    drop_zone_id: str = "N/A"
    drop_zone_name: str = "N/A"
    room_or_landmark: str = ""
    requested_slot: str = "N/A"
    recommended_vehicle: VehicleType = VehicleType.E_BIKE
    subtotal_pkr: int = 0
    est_solo_delivery_pkr: int = 0
    total_weight_kg: float = 0.0
    ai_reply_draft: str
    ai_provider_used: str = "bedrock"
    rag_sources_used: list[str] = Field(default_factory=list)
    status: OrderStatus = OrderStatus.PENDING_APPROVAL
    auto_replied: bool = False
    assigned_operator_id: Optional[str] = None
    assigned_operator_name: Optional[str] = None
    hold_expires_at: Optional[str] = None
    operator_note: str = ""
    rejection_reason: str = ""
    batch_id: Optional[str] = None
    created_at: str
    updated_at: str
    is_synthetic: bool = True


class BatchStop(BaseModel):
    stop_number: int
    order_id: str
    customer_key: str
    customer_alias: str
    customer_phone_masked: str
    drop_zone_id: str
    drop_zone_name: str
    room_or_landmark: str
    items_summary: str
    subtotal_pkr: int
    split_delivery_pkr: int
    weight_kg: float
    lat: float
    lng: float
    delivered: bool = False


class DeliveryBatch(BaseModel):
    batch_id: str
    vendor_id: str
    vendor_name: str
    vendor_location_type: Literal["INSIDE_GIKI", "OUTSIDE_GIKI"]
    time_slot: str
    zone_cluster: str
    vehicle_type: VehicleType
    vehicle_label: str
    assigned_rider: str = "Rider 1 — Ali (Campus E-Bike)"
    order_ids: list[str]
    stops: list[BatchStop]
    total_weight_kg: float
    total_distance_km: float = 0.0
    est_travel_mins: int = 10
    route_coords: list[list[float]] = Field(default_factory=list)
    routing_source: str = "osrm-roads"
    solo_cost_total_pkr: int
    batched_cost_pkr: int
    platform_fee_pkr: int = 0
    rider_payout_pkr: int = 0
    savings_pkr: int
    savings_pct: float
    per_order_delivery_pkr: int
    rider_whatsapp_text: str
    recommended_reason: str = ""
    s3_manifest_key: Optional[str] = None
    s3_manifest_url: Optional[str] = None
    status: Literal["PROPOSED", "DISPATCHED", "COMPLETED"] = "PROPOSED"
    created_at: str
    is_synthetic: bool = True


class IncomingMessageRequest(BaseModel):
    sender_id: str
    sender_name: Optional[str] = None
    phone_number: Optional[str] = None
    message: str
    channel: Literal["whatsapp", "simulator"] = "whatsapp"


class ApproveOrderRequest(BaseModel):
    edited_reply: Optional[str] = None
    requested_slot: Optional[str] = None
    drop_zone_id: Optional[str] = None
    override_subtotal_pkr: Optional[int] = None
    operator_id: Optional[str] = None
    operator_name: Optional[str] = None
    operator_note: str = ""
    send_whatsapp: bool = True


class RejectOrderRequest(BaseModel):
    reason: str = "Out of stock / slot unavailable"
    edited_reply: Optional[str] = None
    operator_id: Optional[str] = None
    operator_name: Optional[str] = None
    send_whatsapp: bool = True


class ClaimOrderRequest(BaseModel):
    operator_id: str
    operator_name: str


class NotifyCustomerRequest(BaseModel):
    message: str
    operator_name: Optional[str] = None


class CreateItemRequest(BaseModel):
    vendor_id: str
    name: str
    aliases: list[str] = Field(default_factory=list)
    category: str = "General"
    unit: str = "pcs"
    price_pkr: int
    weight_kg: float = 0.5
    stock_available: int = 10
    fragile: bool = False


class RestockItemRequest(BaseModel):
    delta_available: Optional[int] = None
    set_available: Optional[int] = None
    new_price_pkr: Optional[int] = None
    price_pkr: Optional[int] = None


class CreatePolicyRequest(BaseModel):
    vendor_id: str = "ALL"
    visibility: Literal["PUBLIC", "INTERNAL"] = "PUBLIC"
    title: str
    content: str
    tags: list[str] = Field(default_factory=list)


class DispatchBatchRequest(BaseModel):
    vehicle_override: Optional[VehicleType] = None
    time_slot_override: Optional[str] = None
    assigned_rider: Optional[str] = None
    rider_phone: Optional[str] = None
    send_rider_whatsapp: bool = False


class AuditEvent(BaseModel):
    event_id: str
    timestamp: str
    actor: str
    action: str
    target_id: str
    details: dict[str, Any] = Field(default_factory=dict)
