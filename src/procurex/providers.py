"""The two LLM providers behind agent.Provider. Model names come from Settings."""

import anthropic
import ollama

from procurex.agent import Provider, ProviderError, Reply, ToolCall
from procurex.config import Settings

# Ollama defaults to 4k tokens below 24 GB, too small for the schema and tool results.
OLLAMA_NUM_CTX = 8192
TIMEOUT_S = 300


class OllamaProvider:
    def __init__(self, model: str, host: str | None = None) -> None:
        self.model = model
        self.client = ollama.Client(host=host, timeout=TIMEOUT_S)

    def chat(self, system: str, messages: list[dict], tools: list[dict]) -> Reply:
        try:
            response = self.client.chat(
                model=self.model,
                messages=[{"role": "system", "content": system}, *messages],
                tools=[
                    {
                        "type": "function",
                        "function": {
                            "name": tool["name"],
                            "description": tool["description"],
                            "parameters": tool["input_schema"],
                        },
                    }
                    for tool in tools
                ],
                think=False,
                options={"temperature": 0, "num_ctx": OLLAMA_NUM_CTX},
            )
        # ConnectionError: server not running; ResponseError: e.g. model not pulled.
        except (ConnectionError, ollama.ResponseError, ollama.RequestError) as error:
            raise ProviderError(f"Ollama: {error}") from error
        message = response.message
        calls = [
            ToolCall(str(i), c.function.name, dict(c.function.arguments))
            for i, c in enumerate(message.tool_calls or [])
        ]
        return Reply(
            message.content or "", calls, message.model_dump(exclude_none=True)
        )

    def tool_results(self, results: list[tuple[ToolCall, str]]) -> list[dict]:
        return [
            {"role": "tool", "tool_name": call.name, "content": content}
            for call, content in results
        ]


class ClaudeProvider:
    """Untested against the real API (no API budget)."""

    def __init__(self, model: str, api_key: str | None = None) -> None:
        self.model = model
        # api_key=None lets the SDK resolve credentials from the environment.
        self.client = anthropic.Anthropic(api_key=api_key, timeout=TIMEOUT_S)

    def chat(self, system: str, messages: list[dict], tools: list[dict]) -> Reply:
        try:
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=system,
                messages=messages,
                tools=tools,
                output_config={"effort": "medium"},
                # On a safety refusal the API retries on a fallback model.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        # TypeError is what the SDK raises when it finds no credentials.
        except (anthropic.AnthropicError, TypeError) as error:
            raise ProviderError(f"Claude API: {error}") from error
        # Any other stop (max_tokens, refusal, ...) may hold calls that must not run.
        if response.stop_reason not in ("end_turn", "tool_use"):
            raise ProviderError(f"Claude API stopped early: {response.stop_reason}")
        calls = [
            ToolCall(b.id, b.name, b.input)
            for b in response.content
            if b.type == "tool_use"
        ]
        text = "".join(b.text for b in response.content if b.type == "text")
        # The content goes back unchanged: thinking blocks must not be edited.
        return Reply(text, calls, {"role": "assistant", "content": response.content})

    def tool_results(self, results: list[tuple[ToolCall, str]]) -> list[dict]:
        content = [
            {"type": "tool_result", "tool_use_id": call.id, "content": text}
            for call, text in results
        ]
        return [{"role": "user", "content": content}]


def get_provider() -> Provider:
    settings = Settings()
    if settings.llm_provider == "claude":
        return ClaudeProvider(settings.claude_model, settings.anthropic_api_key)
    return OllamaProvider(settings.ollama_model, settings.ollama_host)
