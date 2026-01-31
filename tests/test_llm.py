"""Tests for LLM adapter."""

import pytest
import json
from decimal import Decimal
from datetime import date

from src.adapters.llm import (
    MockLLMAdapter,
    OpenAIAdapter,
    get_llm_adapter,
    LLMResponse,
)
from src.workflows.state import Trade


@pytest.fixture
def sample_trades():
    """Sample trades for testing."""
    return [
        Trade(
            trade_id="T001",
            ticker="AAPL 4.5 2025",
            issuer="Apple Inc",
            side="BUY",
            notional=Decimal("1000000"),
            currency="USD",
            trade_date=date(2024, 1, 15),
            settlement_date=date(2024, 1, 17),
        ),
        Trade(
            trade_id="T002",
            ticker="MSFT 3.0 2026",
            issuer="Microsoft Corp",
            side="SELL",
            notional=Decimal("500000"),
            currency="USD",
            trade_date=date(2024, 1, 16),
            settlement_date=date(2024, 1, 18),
        ),
    ]


class TestMockLLMAdapter:
    """Tests for MockLLMAdapter."""

    def test_mock_is_available(self):
        adapter = MockLLMAdapter()
        assert adapter.is_available() is True

    def test_mock_generates_response(self, sample_trades):
        adapter = MockLLMAdapter()
        
        response = adapter.generate_digest(
            trades=sample_trades,
            total_notional=Decimal("1500000"),
            net_notional=Decimal("500000"),
            start_date="2024-01-15",
            end_date="2024-01-20",
        )
        
        assert isinstance(response, LLMResponse)
        assert response.model == "mock-llm-v1"
        assert response.total_tokens > 0

    def test_mock_returns_valid_json(self, sample_trades):
        adapter = MockLLMAdapter()
        
        response = adapter.generate_digest(
            trades=sample_trades,
            total_notional=Decimal("1500000"),
            net_notional=Decimal("500000"),
            start_date="2024-01-15",
            end_date="2024-01-20",
        )
        
        content = json.loads(response.content)
        assert "subject" in content
        assert "body_text" in content
        assert "body_html" in content

    def test_mock_includes_trade_info(self, sample_trades):
        adapter = MockLLMAdapter()
        
        response = adapter.generate_digest(
            trades=sample_trades,
            total_notional=Decimal("1500000"),
            net_notional=Decimal("500000"),
            start_date="2024-01-15",
            end_date="2024-01-20",
        )
        
        content = json.loads(response.content)
        body = content["body_text"]
        
        assert "2" in body  # trade count
        assert "1,500,000" in body  # total notional

    def test_mock_tracks_calls(self, sample_trades):
        adapter = MockLLMAdapter()
        
        assert adapter.call_count == 0
        
        adapter.generate_digest(
            trades=sample_trades,
            total_notional=Decimal("1500000"),
            net_notional=Decimal("500000"),
            start_date="2024-01-15",
            end_date="2024-01-20",
        )
        
        assert adapter.call_count == 1
        assert adapter.last_request is not None
        assert adapter.last_request["trade_count"] == 2

    def test_mock_handles_net_long(self, sample_trades):
        adapter = MockLLMAdapter()
        
        response = adapter.generate_digest(
            trades=sample_trades,
            total_notional=Decimal("1500000"),
            net_notional=Decimal("500000"),  # Positive = long
            start_date="2024-01-15",
            end_date="2024-01-20",
        )
        
        content = json.loads(response.content)
        assert "long" in content["body_text"].lower()

    def test_mock_handles_net_short(self, sample_trades):
        adapter = MockLLMAdapter()
        
        response = adapter.generate_digest(
            trades=sample_trades,
            total_notional=Decimal("1500000"),
            net_notional=Decimal("-500000"),  # Negative = short
            start_date="2024-01-15",
            end_date="2024-01-20",
        )
        
        content = json.loads(response.content)
        assert "short" in content["body_text"].lower()


class TestOpenAIAdapter:
    """Tests for OpenAIAdapter."""

    def test_openai_not_available_without_key(self, monkeypatch):
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        adapter = OpenAIAdapter(api_key=None)
        assert adapter.is_available() is False

    def test_openai_available_with_key(self):
        adapter = OpenAIAdapter(api_key="sk-test-key")
        assert adapter.is_available() is True

    def test_openai_build_trade_summary(self, sample_trades):
        adapter = OpenAIAdapter(api_key="sk-test")
        summary = adapter._build_trade_summary(sample_trades)
        
        assert "AAPL" in summary
        assert "MSFT" in summary
        assert "BUY" in summary
        assert "SELL" in summary

    def test_openai_truncates_large_trade_list(self, sample_trades):
        # Create many trades
        many_trades = sample_trades * 15  # 30 trades
        
        adapter = OpenAIAdapter(api_key="sk-test")
        summary = adapter._build_trade_summary(many_trades, max_trades=5)
        
        assert "... and 25 more trades" in summary


class TestGetLLMAdapter:
    """Tests for get_llm_adapter factory."""

    def test_get_mock_adapter(self):
        adapter = get_llm_adapter("mock")
        assert isinstance(adapter, MockLLMAdapter)

    def test_get_auto_without_key(self, monkeypatch):
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        adapter = get_llm_adapter("auto")
        assert isinstance(adapter, MockLLMAdapter)

    def test_get_openai_fails_without_key(self, monkeypatch):
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        with pytest.raises(ValueError, match="API key not set"):
            get_llm_adapter("openai")

    def test_get_unknown_provider_fails(self):
        with pytest.raises(ValueError, match="Unknown LLM provider"):
            get_llm_adapter("unknown")


class TestLLMInWorkflow:
    """Integration tests for LLM in workflow."""

    def test_workflow_uses_mock_llm(self, monkeypatch):
        """Verify workflow uses mock LLM when no API key is set."""
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        
        from src.workflows.state import DigestRequest
        from src.workflows.digest_workflow import run_digest_workflow
        
        request = DigestRequest(
            start_date=date(2024, 1, 15),
            end_date=date(2024, 1, 20),
        )
        
        state, events = run_digest_workflow(request)
        
        assert state.status == "completed"
        assert state.output is not None
        assert "Bond Trades Digest" in state.output.subject

    def test_workflow_digest_has_content(self, monkeypatch):
        """Verify workflow generates meaningful content."""
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        
        from src.workflows.state import DigestRequest
        from src.workflows.digest_workflow import run_digest_workflow
        
        request = DigestRequest(
            start_date=date(2024, 1, 15),
            end_date=date(2024, 1, 20),
            currencies=["USD"],
        )
        
        state, events = run_digest_workflow(request)
        
        assert len(state.output.body_text) > 50  # Non-trivial content
        assert "<html>" in state.output.body_html

    def test_draft_digest_event_includes_llm_info(self, monkeypatch):
        """Verify draft_digest event includes LLM metadata."""
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        
        from src.workflows.state import DigestRequest
        from src.workflows.digest_workflow import run_digest_workflow
        
        request = DigestRequest(
            start_date=date(2024, 1, 15),
            end_date=date(2024, 1, 20),
        )
        
        state, events = run_digest_workflow(request)
        
        # Find the draft_digest completed event
        draft_events = [
            e for e in events 
            if e.node_name == "draft_digest" and e.event_type == "node_completed"
        ]
        assert len(draft_events) == 1
        
        payload = draft_events[0].payload
        assert "llm_model" in payload
        assert payload["llm_model"] == "mock-llm-v1"
