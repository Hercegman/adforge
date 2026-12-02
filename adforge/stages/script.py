"""Stage 1: brief -> script (4 to 6 scenes, each with image prompt and voiceover)."""

from adforge.config import Config
from adforge.models import Brief, Script
from adforge.providers.base import ProviderError, ScriptProvider


def render_prompt(cfg: Config, brief: Brief) -> tuple[str, str]:
    """Prompt file layout: system part, a line with `---`, then the user part."""
    text = (cfg.root / cfg.script.prompt).read_text()
    system, _, user = text.partition("\n---\n")
    values = {
        "product_name": brief.product_name,
        "facts": "\n".join(f"- {f}" for f in brief.facts),
        "platform": brief.platform,
        "tone": brief.tone,
        "language": brief.language,
        "min_scenes": cfg.script.min_scenes,
        "max_scenes": cfg.script.max_scenes,
    }
    return system.strip().format(**values), user.strip().format(**values)


async def write_script(cfg: Config, provider: ScriptProvider, brief: Brief) -> Script:
    system, user = render_prompt(cfg, brief)
    script = await provider.write_script(brief, system, user)
    n = len(script.scenes)
    if not cfg.script.min_scenes <= n <= cfg.script.max_scenes:
        raise ProviderError(
            f"script has {n} scenes, expected {cfg.script.min_scenes} to {cfg.script.max_scenes}"
        )
    return script
