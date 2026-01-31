"""
Policy validators for workflow outputs.

Validators enforce business rules and compliance requirements.
They are pure functions that return validation results.

Validation layers:
1. Schema validation — required fields, types
2. Content validation — forbidden words, patterns
3. Business rules — limits, thresholds
"""

import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from src.workflows.state import DigestOutput, Trade


@dataclass
class ValidationResult:
    """Result of a validation check."""
    
    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    
    def merge(self, other: "ValidationResult") -> "ValidationResult":
        """Combine two validation results."""
        return ValidationResult(
            valid=self.valid and other.valid,
            errors=self.errors + other.errors,
            warnings=self.warnings + other.warnings,
        )


# =============================================================================
# SCHEMA VALIDATORS
# =============================================================================

def validate_digest_schema(digest: Optional[DigestOutput]) -> ValidationResult:
    """
    Validate digest has all required fields with valid values.
    
    Checks:
    - Digest is not None
    - Subject is not empty
    - Body text is not empty
    - Trade count >= 0
    - Total notional >= 0
    """
    errors = []
    
    if digest is None:
        return ValidationResult(valid=False, errors=["Digest is required"])
    
    if not digest.subject or not digest.subject.strip():
        errors.append("Subject is required and cannot be empty")
    
    if not digest.body_text or not digest.body_text.strip():
        errors.append("Body text is required and cannot be empty")
    
    if not digest.body_html or not digest.body_html.strip():
        errors.append("Body HTML is required and cannot be empty")
    
    if digest.trade_count < 0:
        errors.append(f"Trade count cannot be negative: {digest.trade_count}")
    
    if digest.total_notional < 0:
        errors.append(f"Total notional cannot be negative: {digest.total_notional}")
    
    return ValidationResult(valid=len(errors) == 0, errors=errors)


def validate_trades_schema(trades: list[Trade]) -> ValidationResult:
    """
    Validate trade list structure.
    
    Checks each trade has valid values.
    """
    errors = []
    
    for i, trade in enumerate(trades):
        if not trade.trade_id:
            errors.append(f"Trade {i}: trade_id is required")
        if not trade.ticker:
            errors.append(f"Trade {i}: ticker is required")
        if trade.notional <= 0:
            errors.append(f"Trade {i}: notional must be positive, got {trade.notional}")
        if trade.side not in ("BUY", "SELL"):
            errors.append(f"Trade {i}: side must be BUY or SELL, got {trade.side}")
    
    return ValidationResult(valid=len(errors) == 0, errors=errors)


# =============================================================================
# CONTENT VALIDATORS
# =============================================================================

# Default forbidden words for financial documents
DEFAULT_FORBIDDEN_WORDS = [
    "confidential",
    "internal only",
    "do not distribute",
    "draft",
    "preliminary",
    "not for release",
]


def validate_forbidden_content(
    text: str,
    forbidden_words: Optional[list[str]] = None,
) -> ValidationResult:
    """
    Check text for forbidden words/phrases.
    
    Args:
        text: Text to check
        forbidden_words: List of forbidden words (uses defaults if None)
        
    Returns:
        ValidationResult with any violations
    """
    words = forbidden_words or DEFAULT_FORBIDDEN_WORDS
    errors = []
    text_lower = text.lower()
    
    for word in words:
        if word.lower() in text_lower:
            errors.append(f"Forbidden content found: '{word}'")
    
    return ValidationResult(valid=len(errors) == 0, errors=errors)


def validate_no_pii(text: str) -> ValidationResult:
    """
    Check text for potential PII patterns.
    
    Checks for:
    - Email addresses
    - Phone numbers
    - SSN patterns
    """
    errors = []
    warnings = []
    
    # Email pattern
    if re.search(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', text):
        warnings.append("Potential email address detected")
    
    # Phone pattern (various formats)
    if re.search(r'\b\d{3}[-.]?\d{3}[-.]?\d{4}\b', text):
        warnings.append("Potential phone number detected")
    
    # SSN pattern
    if re.search(r'\b\d{3}-\d{2}-\d{4}\b', text):
        errors.append("Potential SSN detected - must be removed")
    
    return ValidationResult(
        valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
    )


# =============================================================================
# BUSINESS RULE VALIDATORS
# =============================================================================

def validate_trade_count_matches(
    digest: DigestOutput,
    actual_trades: list[Trade],
) -> ValidationResult:
    """
    Verify digest trade count matches actual trades.
    
    This catches bugs where the digest is generated from stale data.
    """
    if digest.trade_count != len(actual_trades):
        return ValidationResult(
            valid=False,
            errors=[
                f"Trade count mismatch: digest says {digest.trade_count}, "
                f"but actual count is {len(actual_trades)}"
            ]
        )
    return ValidationResult(valid=True)


def validate_notional_matches(
    digest: DigestOutput,
    actual_trades: list[Trade],
    tolerance: Decimal = Decimal("0.01"),
) -> ValidationResult:
    """
    Verify digest total notional matches actual sum.
    
    Args:
        digest: The digest output
        actual_trades: The trades that should be summarized
        tolerance: Acceptable rounding difference
    """
    actual_total = sum(t.notional for t in actual_trades)
    difference = abs(digest.total_notional - actual_total)
    
    if difference > tolerance:
        return ValidationResult(
            valid=False,
            errors=[
                f"Notional mismatch: digest says {digest.total_notional}, "
                f"but actual sum is {actual_total} (diff: {difference})"
            ]
        )
    return ValidationResult(valid=True)


def validate_subject_format(
    digest: DigestOutput,
    required_prefix: Optional[str] = None,
    max_length: int = 200,
) -> ValidationResult:
    """
    Validate email subject line format.
    
    Args:
        digest: The digest output
        required_prefix: Subject must start with this (if provided)
        max_length: Maximum subject length
    """
    errors = []
    warnings = []
    
    if len(digest.subject) > max_length:
        errors.append(f"Subject too long: {len(digest.subject)} chars (max: {max_length})")
    
    if required_prefix and not digest.subject.startswith(required_prefix):
        errors.append(f"Subject must start with: '{required_prefix}'")
    
    # Check for common issues
    if digest.subject.endswith(" "):
        warnings.append("Subject has trailing whitespace")
    
    if "  " in digest.subject:
        warnings.append("Subject has double spaces")
    
    return ValidationResult(
        valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
    )


# =============================================================================
# COMPOSITE VALIDATOR
# =============================================================================

def validate_digest_full(
    digest: DigestOutput,
    trades: list[Trade],
    forbidden_words: Optional[list[str]] = None,
) -> ValidationResult:
    """
    Run all validations on a digest.
    
    This is the main entry point for digest validation.
    Runs schema, content, and business rule checks.
    
    Args:
        digest: The digest to validate
        trades: The trades the digest summarizes
        forbidden_words: Optional custom forbidden word list
        
    Returns:
        Combined ValidationResult from all checks
    """
    result = ValidationResult(valid=True)
    
    # Schema validation
    result = result.merge(validate_digest_schema(digest))
    
    # If schema fails, skip other checks
    if not result.valid:
        return result
    
    # Content validation
    result = result.merge(validate_forbidden_content(digest.body_text, forbidden_words))
    result = result.merge(validate_forbidden_content(digest.body_html, forbidden_words))
    result = result.merge(validate_no_pii(digest.body_text))
    
    # Business rules
    result = result.merge(validate_trade_count_matches(digest, trades))
    result = result.merge(validate_notional_matches(digest, trades))
    result = result.merge(validate_subject_format(digest))
    
    return result
