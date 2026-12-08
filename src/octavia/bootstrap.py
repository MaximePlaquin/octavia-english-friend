"""Builds the AppContext. Shared by the Telegram bot, the dev CLI and the bake-off tool."""

import structlog

from octavia.audio.types import PronunciationEngines, VoiceEngines
from octavia.config import Settings
from octavia.context import AppContext
from octavia.core.clock import RealClock
from octavia.core.llm_gateway import LLMGateway, build_providers
from octavia.llm.registry import load_registry
from octavia.memory import db as dbmod
from octavia.memory.migrate import migrate

log = structlog.get_logger()


async def build_context(settings: Settings) -> AppContext:
    registry = load_registry(settings.models_config_path)  # fails fast on a bad config file
    providers = build_providers(registry, settings)
    for role, alias in registry.roles.items():
        spec = registry.model(alias)
        if spec.provider not in providers:
            log.warning("llm.role_without_key", role=role, model=alias, provider=spec.provider)

    db = await dbmod.connect(settings.database_path)
    version = await migrate(db)
    clock = RealClock()
    gateway = LLMGateway(db, registry, providers, settings, clock)
    bg_db = await dbmod.connect(settings.database_path)
    voice = build_voice(settings)
    pronunciation = build_pronunciation(settings) if voice else None
    log.info(
        "context.ready",
        schema_version=version,
        providers=sorted(providers),
        voice=voice is not None,
        pronunciation=pronunciation is not None,
    )
    return AppContext(
        settings=settings,
        db=db,
        gateway=gateway,
        clock=clock,
        bg_db=bg_db,
        voice=voice,
        pronunciation=pronunciation,
    )


def build_pronunciation(settings: Settings) -> PronunciationEngines | None:
    """Drill engines, or None. The phoneme model is only loaded on the first /pronounce."""
    if not settings.pronounce_enabled:
        return None
    from octavia.audio.g2p import EspeakG2P
    from octavia.audio.models import missing_phoneme_model
    from octavia.audio.phonemes import Wav2Vec2Phonemes

    if missing := missing_phoneme_model(settings):
        log.warning("pronounce.model_missing", files=[str(p) for p in missing])
        return None
    return PronunciationEngines(recognizer=Wav2Vec2Phonemes(settings), g2p=EspeakG2P())


def build_voice(settings: Settings) -> VoiceEngines | None:
    """Voice engines, or None. Cheap: the models are only loaded on first use / warm-up."""
    if not settings.voice_enabled:
        return None
    from octavia.audio.models import missing_models
    from octavia.audio.stt import WhisperSTT
    from octavia.audio.tts import KokoroTTS

    if missing := missing_models(settings):
        log.warning("voice.models_missing", files=[str(p) for p in missing])
        return None
    return VoiceEngines(stt=WhisperSTT(settings), tts=KokoroTTS(settings))


async def close_context(ctx: AppContext) -> None:
    await ctx.gateway.aclose()
    if ctx.bg_db is not None:
        await ctx.bg_db.close()
    await ctx.db.close()
