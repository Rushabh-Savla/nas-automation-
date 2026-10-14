"""
Validation layer for X-AnyLabeling JSON annotations and dispositions.
"""
from __future__ import annotations

import json
import math
from typing import Any


class AnnotationValidationError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


class ValidationResult:
    def __init__(
        self,
        is_valid: bool,
        errors: list[str],
        shapes_count: int,
        is_background_negative: bool,
        image_width: int | None = None,
        image_height: int | None = None,
    ):
        self.is_valid = is_valid
        self.errors = errors
        self.shapes_count = shapes_count
        self.is_background_negative = is_background_negative
        self.image_width = image_width
        self.image_height = image_height


def validate_annotation_payload(
    json_str: str | None,
    disposition: str,
    expected_filename: str | None = None,
    expected_width: int | None = None,
    expected_height: int | None = None,
) -> ValidationResult:
    """
    Validate annotation payload according to X-AnyLabeling format and disposition rules.

    Rules:
    1. If disposition is BACKGROUND_NEGATIVE:
       - Payload can be empty or have an empty shapes list.
       - Must not have any annotated shapes.
    2. If disposition is ANNOTATED:
       - Payload MUST be valid JSON conforming to X-AnyLabeling schema.
       - 'shapes' must have at least 1 valid shape.
       - Shapes must have valid labels and finite numeric coordinates.
    3. If disposition is unspecified and JSON is empty, it is an invalid submission
       (never assume missing JSON means background negative!).
    """
    errors: list[str] = []

    if disposition == "BACKGROUND_NEGATIVE":
        if json_str and json_str.strip():
            try:
                data = json.loads(json_str)
                shapes = data.get("shapes", [])
                if len(shapes) > 0:
                    errors.append(
                        f"Disposition declared as BACKGROUND_NEGATIVE, but {len(shapes)} shapes were found in JSON"
                    )
            except json.JSONDecodeError as err:
                errors.append(f"Invalid JSON syntax in background declaration: {err}")
        return ValidationResult(
            is_valid=len(errors) == 0,
            errors=errors,
            shapes_count=0,
            is_background_negative=True,
            image_width=expected_width,
            image_height=expected_height,
        )

    if not json_str or not json_str.strip():
        errors.append(
            "Annotation JSON is missing or empty. A missing JSON file cannot be treated as a background negative without explicit declaration."
        )
        return ValidationResult(
            is_valid=False,
            errors=errors,
            shapes_count=0,
            is_background_negative=False,
        )

    try:
        data = json.loads(json_str)
    except json.JSONDecodeError as err:
        errors.append(f"Invalid JSON syntax: {err}")
        return ValidationResult(
            is_valid=False,
            errors=errors,
            shapes_count=0,
            is_background_negative=False,
        )

    if not isinstance(data, dict):
        errors.append("Annotation root must be a JSON object")
        return ValidationResult(
            is_valid=False,
            errors=errors,
            shapes_count=0,
            is_background_negative=False,
        )

    # Validate shapes
    shapes = data.get("shapes")
    if shapes is None or not isinstance(shapes, list):
        errors.append("Missing or invalid 'shapes' array in annotation JSON")
        shapes = []

    shapes_count = len(shapes)
    if shapes_count == 0:
        errors.append(
            "Empty 'shapes' array in ANNOTATED submission. If this image has no objects, declare disposition as BACKGROUND_NEGATIVE."
        )

    img_width = data.get("imageWidth", expected_width)
    img_height = data.get("imageHeight", expected_height)

    for idx, shape in enumerate(shapes):
        if not isinstance(shape, dict):
            errors.append(f"Shape #{idx} is not an object")
            continue

        label = shape.get("label")
        if not label or not isinstance(label, str) or not label.strip():
            errors.append(f"Shape #{idx} is missing a non-empty label")

        points = shape.get("points")
        if not isinstance(points, list) or len(points) < 2:
            errors.append(f"Shape #{idx} points must be a list of at least 2 coordinate pairs")
            continue

        for pt_idx, pt in enumerate(points):
            if not isinstance(pt, (list, tuple)) or len(pt) < 2:
                errors.append(f"Shape #{idx} point #{pt_idx} must be [x, y]")
                continue
            x, y = pt[0], pt[1]
            if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
                errors.append(f"Shape #{idx} point #{pt_idx} has non-numeric coordinates: ({x}, {y})")
                continue
            if math.isnan(x) or math.isinf(x) or math.isnan(y) or math.isinf(y):
                errors.append(f"Shape #{idx} point #{pt_idx} contains NaN or infinite coordinate: ({x}, {y})")
                continue
            if x < 0 or y < 0:
                errors.append(f"Shape #{idx} point #{pt_idx} has negative coordinate: ({x}, {y})")
                continue
            if img_width and x > img_width * 1.5:
                errors.append(f"Shape #{idx} x-coordinate {x} is far beyond image width {img_width}")
            if img_height and y > img_height * 1.5:
                errors.append(f"Shape #{idx} y-coordinate {y} is far beyond image height {img_height}")

    # Check imagePath association if specified
    img_path = data.get("imagePath")
    if expected_filename and img_path:
        # Match basename
        base_expected = expected_filename.replace("\\", "/").split("/")[-1]
        base_actual = str(img_path).replace("\\", "/").split("/")[-1]
        if base_expected.lower() != base_actual.lower():
            errors.append(
                f"Annotation imagePath '{img_path}' does not match expected image filename '{expected_filename}'"
            )

    return ValidationResult(
        is_valid=len(errors) == 0,
        errors=errors,
        shapes_count=shapes_count,
        is_background_negative=False,
        image_width=img_width,
        image_height=img_height,
    )
