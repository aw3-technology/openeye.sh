"""Hosted API Pydantic models (detection, depth, description, etc.)."""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class BBox(BaseModel):
    x: float = Field(description="Left edge (0-1)")
    y: float = Field(description="Top edge (0-1)")
    w: float = Field(description="Width (0-1)")
    h: float = Field(description="Height (0-1)")


class DetectedObjectResponse(BaseModel):
    label: str = Field(description="Class label")
    confidence: float = Field(description="Detection confidence (0-1)")
    bbox: BBox = Field(description="Normalized bounding box")


class ImageInfoResponse(BaseModel):
    width: int = Field(description="Image width in pixels")
    height: int = Field(description="Image height in pixels")


class DetectResponse(BaseModel):
    model: str = "rfdetr-nano"
    objects: List[DetectedObjectResponse] = Field(default_factory=list)
    image: ImageInfoResponse
    inference_ms: float = Field(description="Inference time in milliseconds")
    credits_used: int = 1
    prompt: Optional[str] = Field(default=None, description="Grounded detection prompt")
    classes: Optional[List[str]] = Field(
        default=None, description="Classes parsed from the prompt"
    )


class DepthStats(BaseModel):
    min: float
    max: float
    mean: float
    median: float
    p5: float
    p95: float


class DepthResponse(BaseModel):
    model: str = "depth-anything-v2"
    depth_map: str = Field(
        description="Base64 8-bit grayscale PNG, brighter = closer; longest side <= 1024"
    )
    depth_map_format: str = "png"
    depth_map_width: Optional[int] = None
    depth_map_height: Optional[int] = None
    encoding: Optional[str] = None
    stats: Optional[DepthStats] = Field(
        default=None, description="Raw model output stats (relative units)"
    )
    image: ImageInfoResponse
    width: Optional[int] = None
    height: Optional[int] = None
    inference_ms: float = Field(description="Inference time in milliseconds")
    credits_used: int = 2


class MaskResponse(BaseModel):
    bbox: BBox
    area: float = Field(description="Fraction of the image covered (0-1)")
    score: Optional[float] = None
    mask: str = Field(description="Base64 PNG, 0/255 grayscale; longest side <= 1024")


class SegmentResponse(BaseModel):
    model: str = "sam2"
    masks: List[MaskResponse] = Field(default_factory=list)
    image: ImageInfoResponse
    inference_ms: float
    credits_used: int = 4


class OcrLine(BaseModel):
    text: str
    confidence: Optional[float] = None
    bbox: Optional[BBox] = None


class OcrResponse(BaseModel):
    model: str = "rapidocr"
    text: str = ""
    lines: List[OcrLine] = Field(default_factory=list)
    image: ImageInfoResponse
    inference_ms: float
    credits_used: int = 2


class Embedding(BaseModel):
    type: str = Field(description="image or text")
    index: int = Field(description="Position within its type")
    embedding: List[float]


class EmbedResponse(BaseModel):
    model: str = "clip-vit-b-32"
    dimensions: int = 512
    embeddings: List[Embedding] = Field(default_factory=list)
    image: Optional[ImageInfoResponse] = None
    inference_ms: float
    credits_used: int = 1


class DescribeResponse(BaseModel):
    model: str = "gpt-4o"
    description: str = Field(description="Natural language scene description")
    image: ImageInfoResponse
    inference_ms: float = Field(description="Inference time in milliseconds")
    credits_used: int = 3


class ModelInfo(BaseModel):
    id: str = Field(description="Model identifier")
    name: str = Field(description="Human-readable model name")
    task: str = Field(
        description="detection, grounded-detection, description, depth, "
        "segmentation, ocr or embedding"
    )
    endpoint: str = Field(default="", description="The /v1 endpoint that runs it")
    credits_per_call: int = Field(description="Credit cost per API call")
    description: str = Field(default="", description="Model description")
    available: bool = Field(default=True, description="Runnable on this server now")
    default: bool = Field(default=False, description="Default model for its endpoint")


class UsageResponse(BaseModel):
    balance: int = Field(description="Current credit balance")
    electrum_balance: Optional[float] = Field(
        default=None,
        description="Electrum, the credit shared by AW3 apps, shown apart from OpenEye credits (null when off)",
    )
    total_requests: int = Field(default=0, description="Total API requests in period")
    total_credits_used: int = Field(
        default=0, description="Total credits used in period"
    )
    by_endpoint: Dict[str, int] = Field(
        default_factory=dict, description="Request counts by endpoint"
    )
    daily_credits: Dict[str, int] = Field(
        default_factory=dict, description="Credits used per day"
    )
    truncated: bool = Field(
        default=False,
        description="True if usage data exceeds 1,000 rows and was truncated",
    )
    endpoints: Dict[str, Dict[str, int]] = Field(
        default_factory=dict,
        description="Per endpoint: requests (2xx), credits, errors (non-2xx)",
    )
    by_api_key: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Per API key: api_key_id, name, key_prefix, requests, credits, "
        "errors, by_endpoint {endpoint: {requests, credits}}",
    )
    current_api_key_id: Optional[str] = Field(
        default=None, description="The calling key's id"
    )


class ErrorResponse(BaseModel):
    error: str = Field(description="Error type")
    message: str = Field(description="Human-readable error message")
    status_code: int = Field(description="HTTP status code")
