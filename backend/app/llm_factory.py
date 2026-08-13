"""Per-request LLM rewriter factory.

SECURITY CONTRACT: the user's LLM API key arrives ONLY in request headers
(X-LLM-Provider, X-LLM-Model, X-LLM-API-Key, X-LLM-Base-URL). It is used to
construct an in-memory client for that single request and is never logged,
stored, cached, or written anywhere. Do not add logging of request headers.
"""
from __future__ import annotations

from parivartan.models import Change, Resume, TargetProfile
from parivartan.rewrite import (SYSTEM_PROMPT, HeuristicRewriter,
                                _format_examples, realign_headline,
                                select_examples)

# Providers reachable through the OpenAI-compatible Chat Completions API.
OPENAI_COMPATIBLE = {
    "openai": "https://api.openai.com/v1",
    "groq": "https://api.groq.com/openai/v1",
    "nvidia-nim": "https://integrate.api.nvidia.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
}


class ChatCompletionsRewriter(HeuristicRewriter):
    """Rewriter backed by any OpenAI-compatible chat-completions endpoint."""

    def __init__(self, client, model: str, examples: list[dict], mode: str):
        super().__init__(examples[0] if examples else None, mode)
        self._client = client
        self._model = model
        self._system = SYSTEM_PROMPT.format(
            examples_block=_format_examples(examples))

    def _chat(self, user: str) -> str:
        resp = self._client.chat.completions.create(
            model=self._model, temperature=0.3,
            messages=[{"role": "system", "content": self._system},
                      {"role": "user", "content": user}])
        return resp.choices[0].message.content.strip()

    def rewrite_bullet(self, bullet, profile, missing_terms, dry_changes=None):
        out = self._chat(
            f"Target role: {profile.role_title}\n"
            f"Target responsibilities: {profile.responsibilities[:5]}\n"
            f"Original bullet: {bullet}\n"
            "Rewrite this single bullet. Output only the rewritten bullet.")
        if dry_changes is not None and out != bullet:
            dry_changes.append(Change(section="experience", kind="bullet",
                                      before=bullet, after=out,
                                      traceable_source=bullet,
                                      reason="Aligned bullet to target JD keywords"))
        return out

    def rewrite_summary(self, summary, profile, dry_changes=None):
        out = self._chat(
            f"Target role: {profile.role_title} ({profile.seniority})\n"
            f"Key skills: {profile.skills[:10]}\n"
            f"Original summary: {summary}\n"
            "Rewrite the summary in 2-3 sentences. Output only the summary.")
        if dry_changes is not None and out != summary:
            dry_changes.append(Change(section="summary", kind="summary",
                                      before=summary, after=out,
                                      traceable_source=summary,
                                      reason="Aligned summary to target role"))
        return out

    def realign_headline(self, resume: Resume, profile: TargetProfile,
                         dry_changes=None) -> None:
        realign_headline(resume, profile, self.mode, dry_changes)


def make_rewriter_from_headers(provider: str | None, model: str | None,
                               api_key: str | None, base_url: str | None,
                               examples: list[dict], mode: str,
                               role_title: str = ""):
    """Build a rewriter from per-request header credentials.

    Falls back to the deterministic HeuristicRewriter when no key is sent.
    Raises ValueError for unsupported providers or missing pieces.
    """
    examples = select_examples(examples, role_title) if role_title else examples
    if not api_key:
        return HeuristicRewriter(examples[0] if examples else None, mode)
    provider = (provider or "openai").lower()
    if not model:
        raise ValueError("X-LLM-Model header is required when an API key is sent")

    if provider == "azure":
        if not base_url:
            raise ValueError("Azure OpenAI requires X-LLM-Base-URL "
                             "(your https://<resource>.openai.azure.com/ endpoint)")
        from openai import AzureOpenAI
        client = AzureOpenAI(azure_endpoint=base_url, api_key=api_key,
                             api_version="2024-02-01")
        return ChatCompletionsRewriter(client, model, examples, mode)

    if provider in OPENAI_COMPATIBLE:
        from openai import OpenAI
        client = OpenAI(api_key=api_key,
                        base_url=base_url or OPENAI_COMPATIBLE[provider])
        return ChatCompletionsRewriter(client, model, examples, mode)

    if provider == "anthropic":
        return _anthropic_rewriter(model, api_key, examples, mode)

    raise ValueError(f"unsupported LLM provider: {provider}")


def _anthropic_rewriter(model, api_key, examples, mode):
    try:
        import anthropic
    except ImportError as exc:
        raise ValueError("anthropic provider selected but the 'anthropic' "
                         "package is not installed on the backend") from exc

    class AnthropicRewriter(ChatCompletionsRewriter):
        def __init__(self):
            HeuristicRewriter.__init__(self, examples[0] if examples else None, mode)
            self._client = anthropic.Anthropic(api_key=api_key)
            self._model = model
            self._system = SYSTEM_PROMPT.format(
                examples_block=_format_examples(examples))

        def _chat(self, user: str) -> str:
            resp = self._client.messages.create(
                model=self._model, max_tokens=1024, system=self._system,
                messages=[{"role": "user", "content": user}])
            return resp.content[0].text.strip()

    return AnthropicRewriter()
