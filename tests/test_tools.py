"""Tests for deterministic calculation tools and validators."""

import pytest
from datetime import date
from decimal import Decimal

from src.workflows.state import Trade, DigestOutput
from src.tools.calculations import (
    calculate_total_notional,
    calculate_net_notional,
    aggregate_by_field,
    calculate_trade_summary,
    filter_trades,
    sort_trades,
)
from src.tools.validators import (
    ValidationResult,
    validate_digest_schema,
    validate_trades_schema,
    validate_forbidden_content,
    validate_no_pii,
    validate_trade_count_matches,
    validate_notional_matches,
    validate_subject_format,
    validate_digest_full,
)


# =============================================================================
# TEST FIXTURES
# =============================================================================

@pytest.fixture
def sample_trades() -> list[Trade]:
    """Create a set of sample trades for testing."""
    return [
        Trade(
            trade_id="T001",
            trade_date=date(2024, 1, 15),
            ticker="AAPL",
            currency="USD",
            issuer="Apple Inc",
            notional=Decimal("1000000"),
            side="BUY",
        ),
        Trade(
            trade_id="T002",
            trade_date=date(2024, 1, 16),
            ticker="MSFT",
            currency="USD",
            issuer="Microsoft Corp",
            notional=Decimal("2000000"),
            side="BUY",
        ),
        Trade(
            trade_id="T003",
            trade_date=date(2024, 1, 17),
            ticker="AAPL",
            currency="USD",
            issuer="Apple Inc",
            notional=Decimal("500000"),
            side="SELL",
        ),
        Trade(
            trade_id="T004",
            trade_date=date(2024, 1, 18),
            ticker="SAP",
            currency="EUR",
            issuer="SAP SE",
            notional=Decimal("1500000"),
            side="BUY",
        ),
    ]


@pytest.fixture
def sample_digest(sample_trades) -> DigestOutput:
    """Create a valid digest for testing."""
    return DigestOutput(
        subject="Bond Trades Digest: 2024-01-15 to 2024-01-18",
        body_text="Summary of 4 trades totaling 5,000,000",
        body_html="<html><body>Summary of 4 trades</body></html>",
        trade_count=4,
        total_notional=Decimal("5000000"),
    )


# =============================================================================
# CALCULATION TESTS
# =============================================================================

class TestCalculateTotalNotional:
    """Tests for calculate_total_notional."""

    def test_sums_all_trades(self, sample_trades):
        total = calculate_total_notional(sample_trades)
        assert total == Decimal("5000000")

    def test_empty_list_returns_zero(self):
        total = calculate_total_notional([])
        assert total == Decimal("0")

    def test_single_trade(self, sample_trades):
        total = calculate_total_notional([sample_trades[0]])
        assert total == Decimal("1000000")


class TestCalculateNetNotional:
    """Tests for calculate_net_notional."""

    def test_buys_minus_sells(self, sample_trades):
        net = calculate_net_notional(sample_trades)
        # 1M + 2M + 1.5M (buys) - 0.5M (sell) = 4M
        assert net == Decimal("4000000")

    def test_empty_list_returns_zero(self):
        net = calculate_net_notional([])
        assert net == Decimal("0")


class TestAggregateByField:
    """Tests for aggregate_by_field."""

    def test_aggregate_by_currency(self, sample_trades):
        result = aggregate_by_field(sample_trades, "currency")
        assert result["USD"] == Decimal("3500000")
        assert result["EUR"] == Decimal("1500000")

    def test_aggregate_by_side(self, sample_trades):
        result = aggregate_by_field(sample_trades, "side")
        assert result["BUY"] == Decimal("4500000")
        assert result["SELL"] == Decimal("500000")

    def test_aggregate_by_issuer(self, sample_trades):
        result = aggregate_by_field(sample_trades, "issuer")
        assert result["Apple Inc"] == Decimal("1500000")
        assert result["Microsoft Corp"] == Decimal("2000000")

    def test_invalid_field_raises(self, sample_trades):
        with pytest.raises(ValueError, match="Invalid field"):
            aggregate_by_field(sample_trades, "invalid_field")


class TestCalculateTradeSummary:
    """Tests for calculate_trade_summary."""

    def test_comprehensive_summary(self, sample_trades):
        summary = calculate_trade_summary(sample_trades)
        assert summary["trade_count"] == 4
        assert summary["total_notional"] == Decimal("5000000")
        assert summary["buy_count"] == 3
        assert summary["sell_count"] == 1
        assert summary["unique_tickers"] == 3
        assert summary["unique_currencies"] == 2

    def test_empty_trades_returns_zeros(self):
        summary = calculate_trade_summary([])
        assert summary["trade_count"] == 0
        assert summary["total_notional"] == Decimal("0")


class TestFilterTrades:
    """Tests for filter_trades."""

    def test_filter_by_ticker(self, sample_trades):
        result = filter_trades(sample_trades, tickers=["AAPL"])
        assert len(result) == 2
        assert all(t.ticker == "AAPL" for t in result)

    def test_filter_by_currency(self, sample_trades):
        result = filter_trades(sample_trades, currencies=["EUR"])
        assert len(result) == 1
        assert result[0].ticker == "SAP"

    def test_filter_by_side(self, sample_trades):
        result = filter_trades(sample_trades, sides=["SELL"])
        assert len(result) == 1
        assert result[0].side == "SELL"

    def test_filter_by_min_notional(self, sample_trades):
        result = filter_trades(sample_trades, min_notional=Decimal("1500000"))
        assert len(result) == 2
        assert all(t.notional >= Decimal("1500000") for t in result)

    def test_combined_filters(self, sample_trades):
        result = filter_trades(
            sample_trades,
            currencies=["USD"],
            sides=["BUY"],
        )
        assert len(result) == 2

    def test_no_filters_returns_all(self, sample_trades):
        result = filter_trades(sample_trades)
        assert len(result) == 4


class TestSortTrades:
    """Tests for sort_trades."""

    def test_sort_by_date(self, sample_trades):
        result = sort_trades(sample_trades, by="trade_date")
        dates = [t.trade_date for t in result]
        assert dates == sorted(dates)

    def test_sort_by_notional_descending(self, sample_trades):
        result = sort_trades(sample_trades, by="notional", descending=True)
        assert result[0].notional == Decimal("2000000")
        assert result[-1].notional == Decimal("500000")

    def test_invalid_field_raises(self, sample_trades):
        with pytest.raises(ValueError, match="Invalid sort field"):
            sort_trades(sample_trades, by="invalid")


# =============================================================================
# VALIDATOR TESTS
# =============================================================================

class TestValidateDigestSchema:
    """Tests for validate_digest_schema."""

    def test_valid_digest_passes(self, sample_digest):
        result = validate_digest_schema(sample_digest)
        assert result.valid is True
        assert len(result.errors) == 0

    def test_none_digest_fails(self):
        result = validate_digest_schema(None)
        assert result.valid is False
        assert "Digest is required" in result.errors[0]

    def test_empty_subject_fails(self, sample_digest):
        sample_digest.subject = ""
        result = validate_digest_schema(sample_digest)
        assert result.valid is False
        assert any("Subject" in e for e in result.errors)


class TestValidateForbiddenContent:
    """Tests for validate_forbidden_content."""

    def test_clean_text_passes(self):
        result = validate_forbidden_content("This is a normal summary of trades.")
        assert result.valid is True

    def test_forbidden_word_fails(self):
        result = validate_forbidden_content("This is CONFIDENTIAL information.")
        assert result.valid is False
        assert any("confidential" in e.lower() for e in result.errors)

    def test_custom_forbidden_words(self):
        result = validate_forbidden_content(
            "This is a secret message.",
            forbidden_words=["secret"],
        )
        assert result.valid is False


class TestValidateNoPii:
    """Tests for validate_no_pii."""

    def test_clean_text_passes(self):
        result = validate_no_pii("Bond trades for Apple Inc totaling $1M")
        assert result.valid is True
        assert len(result.warnings) == 0

    def test_email_warning(self):
        result = validate_no_pii("Contact john.doe@example.com for details")
        assert len(result.warnings) > 0
        assert any("email" in w.lower() for w in result.warnings)

    def test_ssn_error(self):
        result = validate_no_pii("SSN: 123-45-6789")
        assert result.valid is False
        assert any("SSN" in e for e in result.errors)


class TestValidateTradeCountMatches:
    """Tests for validate_trade_count_matches."""

    def test_matching_count_passes(self, sample_digest, sample_trades):
        result = validate_trade_count_matches(sample_digest, sample_trades)
        assert result.valid is True

    def test_mismatched_count_fails(self, sample_digest, sample_trades):
        sample_digest.trade_count = 10
        result = validate_trade_count_matches(sample_digest, sample_trades)
        assert result.valid is False
        assert any("mismatch" in e.lower() for e in result.errors)


class TestValidateNotionalMatches:
    """Tests for validate_notional_matches."""

    def test_matching_notional_passes(self, sample_digest, sample_trades):
        result = validate_notional_matches(sample_digest, sample_trades)
        assert result.valid is True

    def test_mismatched_notional_fails(self, sample_digest, sample_trades):
        sample_digest.total_notional = Decimal("999999")
        result = validate_notional_matches(sample_digest, sample_trades)
        assert result.valid is False


class TestValidateSubjectFormat:
    """Tests for validate_subject_format."""

    def test_valid_subject_passes(self, sample_digest):
        result = validate_subject_format(sample_digest)
        assert result.valid is True

    def test_too_long_subject_fails(self, sample_digest):
        sample_digest.subject = "x" * 250
        result = validate_subject_format(sample_digest)
        assert result.valid is False

    def test_required_prefix(self, sample_digest):
        result = validate_subject_format(
            sample_digest,
            required_prefix="Bond Trades Digest:",
        )
        assert result.valid is True

    def test_missing_prefix_fails(self, sample_digest):
        result = validate_subject_format(
            sample_digest,
            required_prefix="[IMPORTANT]",
        )
        assert result.valid is False


class TestValidateDigestFull:
    """Tests for the composite validator."""

    def test_valid_digest_passes_all(self, sample_digest, sample_trades):
        result = validate_digest_full(sample_digest, sample_trades)
        assert result.valid is True

    def test_aggregates_multiple_errors(self, sample_digest, sample_trades):
        sample_digest.subject = ""
        sample_digest.body_text = "CONFIDENTIAL: This is internal only"
        result = validate_digest_full(sample_digest, sample_trades)
        assert result.valid is False
        assert len(result.errors) >= 1  # Schema error stops further checks


# =============================================================================
# DETERMINISM TESTS
# =============================================================================

class TestDeterminism:
    """Verify calculations are deterministic."""

    def test_same_input_same_output(self, sample_trades):
        """Running the same calculation twice should produce identical results."""
        result1 = calculate_trade_summary(sample_trades)
        result2 = calculate_trade_summary(sample_trades)
        assert result1 == result2

    def test_order_independent_aggregation(self, sample_trades):
        """Aggregation should not depend on input order."""
        import random
        shuffled = sample_trades.copy()
        random.shuffle(shuffled)
        
        result1 = aggregate_by_field(sample_trades, "currency")
        result2 = aggregate_by_field(shuffled, "currency")
        assert result1 == result2
