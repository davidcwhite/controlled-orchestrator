"""
LLM adapter for generating digest content.

Provides a unified interface for different LLM providers:
- OpenAI (GPT-4o, GPT-4, GPT-3.5)
- Anthropic (Claude) - can be added
- Mock (for testing without API keys)

The adapter pattern allows swapping providers without changing workflow code.
"""

import os
import json
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional
from decimal import Decimal

from src.workflows.state import Trade, DigestOutput

logger = logging.getLogger("orchestrator.llm")


@dataclass
class LLMResponse:
    """Response from an LLM generation request."""
    content: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    raw_response: Optional[dict] = None


class LLMAdapter(ABC):
    """Abstract base class for LLM adapters."""
    
    @abstractmethod
    def generate_digest(
        self,
        trades: list[Trade],
        total_notional: Decimal,
        net_notional: Decimal,
        start_date: str,
        end_date: str,
        additional_context: Optional[str] = None,
    ) -> LLMResponse:
        """
        Generate a digest email from trade data.
        
        Args:
            trades: List of trades to summarize
            total_notional: Total notional across all trades
            net_notional: Net notional (buys - sells)
            start_date: Start of date range
            end_date: End of date range
            additional_context: Optional extra instructions
            
        Returns:
            LLMResponse with generated content
        """
        pass
    
    @abstractmethod
    def is_available(self) -> bool:
        """Check if the adapter is configured and available."""
        pass


class MockLLMAdapter(LLMAdapter):
    """
    Mock LLM adapter for testing.
    
    Returns deterministic responses without making API calls.
    """
    
    def __init__(self, delay_ms: int = 0):
        self.delay_ms = delay_ms
        self.call_count = 0
        self.last_request: Optional[dict] = None
    
    def generate_digest(
        self,
        trades: list[Trade],
        total_notional: Decimal,
        net_notional: Decimal,
        start_date: str,
        end_date: str,
        additional_context: Optional[str] = None,
    ) -> LLMResponse:
        import time
        
        logger.info(
            f"[MockLLM] Generating digest for {len(trades)} trades, "
            f"total=${total_notional:,.2f}, range={start_date} to {end_date}"
        )
        
        if self.delay_ms > 0:
            time.sleep(self.delay_ms / 1000)
        
        self.call_count += 1
        self.last_request = {
            "trade_count": len(trades),
            "total_notional": str(total_notional),
            "start_date": start_date,
            "end_date": end_date,
        }
        
        # Generate deterministic content
        trade_count = len(trades)
        tickers = list(set(t.ticker for t in trades))[:5]
        ticker_list = ", ".join(tickers)
        
        subject = f"Bond Trades Digest: {start_date} to {end_date}"
        
        body = f"""Dear Team,

Please find below the summary of bond trading activity for the period {start_date} to {end_date}.

**Summary**
- Total Trades: {trade_count}
- Total Notional: ${total_notional:,.2f}
- Net Position: ${net_notional:,.2f}
- Key Tickers: {ticker_list}

**Notable Activity**
The trading desk executed {trade_count} trades across various issuers. """
        
        if net_notional > 0:
            body += f"The desk is net long with a position of ${net_notional:,.2f}."
        elif net_notional < 0:
            body += f"The desk is net short with a position of ${abs(net_notional):,.2f}."
        else:
            body += "The desk has a neutral net position."
        
        body += """

Please reach out if you have any questions.

Best regards,
Trading Operations"""
        
        content = json.dumps({
            "subject": subject,
            "body_text": body,
            "body_html": f"<html><body>{body.replace(chr(10), '<br>')}</body></html>",
        })
        
        return LLMResponse(
            content=content,
            model="mock-llm-v1",
            prompt_tokens=100,
            completion_tokens=150,
            total_tokens=250,
        )
    
    def is_available(self) -> bool:
        return True


class OpenAIAdapter(LLMAdapter):
    """
    OpenAI adapter for GPT models.
    
    Requires OPENAI_API_KEY environment variable.
    """
    
    def __init__(
        self,
        model: str = "gpt-4o",
        api_key: Optional[str] = None,
        temperature: float = 0.3,
        max_tokens: int = 1000,
    ):
        self.model = model
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.temperature = temperature
        self.max_tokens = max_tokens
        self._client = None
    
    def _get_client(self):
        """Lazy initialization of OpenAI client."""
        if self._client is None:
            try:
                from openai import OpenAI
                self._client = OpenAI(api_key=self.api_key)
            except ImportError:
                raise ImportError("openai package not installed. Run: pip install openai")
        return self._client
    
    def generate_digest(
        self,
        trades: list[Trade],
        total_notional: Decimal,
        net_notional: Decimal,
        start_date: str,
        end_date: str,
        additional_context: Optional[str] = None,
    ) -> LLMResponse:
        logger.info(
            f"[OpenAI] Calling {self.model} for {len(trades)} trades, "
            f"total=${total_notional:,.2f}, range={start_date} to {end_date}"
        )
        
        client = self._get_client()
        
        # Build trade summary for context
        trade_summary = self._build_trade_summary(trades)
        
        system_prompt = """You are a financial analyst assistant helping create professional email digests for front-office trading teams.

Your output must be valid JSON with this exact structure:
{
    "subject": "email subject line",
    "body_text": "plain text email body",
    "body_html": "HTML formatted email body"
}

Guidelines:
- Professional, concise tone suitable for senior traders
- Highlight key metrics: total notional, net position, trade count
- Mention notable trades or unusual activity
- Keep the email to 2-3 paragraphs
- No speculation or market predictions
- Include a brief sign-off"""

        user_prompt = f"""Generate an email digest for the following bond trades:

**Date Range:** {start_date} to {end_date}

**Summary Metrics:**
- Total Trades: {len(trades)}
- Total Notional: ${total_notional:,.2f}
- Net Position: ${net_notional:,.2f} ({'long' if net_notional > 0 else 'short' if net_notional < 0 else 'neutral'})

**Trade Details:**
{trade_summary}
"""
        
        if additional_context:
            user_prompt += f"\n**Additional Context:**\n{additional_context}"
        
        response = client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            response_format={"type": "json_object"},
        )
        
        logger.info(
            f"[OpenAI] Response received: model={response.model}, "
            f"tokens={response.usage.total_tokens} "
            f"(prompt={response.usage.prompt_tokens}, completion={response.usage.completion_tokens})"
        )
        
        return LLMResponse(
            content=response.choices[0].message.content,
            model=response.model,
            prompt_tokens=response.usage.prompt_tokens,
            completion_tokens=response.usage.completion_tokens,
            total_tokens=response.usage.total_tokens,
            raw_response=response.model_dump(),
        )
    
    def _build_trade_summary(self, trades: list[Trade], max_trades: int = 20) -> str:
        """Build a text summary of trades for the prompt."""
        lines = []
        for trade in trades[:max_trades]:
            lines.append(
                f"- {trade.side.upper()} {trade.ticker} | "
                f"${trade.notional:,.2f} | {trade.currency} | "
                f"{trade.issuer} | {trade.trade_date}"
            )
        
        if len(trades) > max_trades:
            lines.append(f"... and {len(trades) - max_trades} more trades")
        
        return "\n".join(lines)
    
    def is_available(self) -> bool:
        return self.api_key is not None and len(self.api_key) > 0


def get_llm_adapter(provider: str = "auto") -> LLMAdapter:
    """
    Factory function to get an LLM adapter.
    
    Args:
        provider: One of "openai", "mock", or "auto"
                  "auto" uses OpenAI if API key is set, otherwise mock
    
    Returns:
        Configured LLM adapter
    """
    if provider == "mock":
        return MockLLMAdapter()
    
    if provider == "openai":
        adapter = OpenAIAdapter()
        if not adapter.is_available():
            raise ValueError("OpenAI API key not set. Set OPENAI_API_KEY environment variable.")
        return adapter
    
    if provider == "auto":
        openai_adapter = OpenAIAdapter()
        if openai_adapter.is_available():
            return openai_adapter
        return MockLLMAdapter()
    
    raise ValueError(f"Unknown LLM provider: {provider}")
