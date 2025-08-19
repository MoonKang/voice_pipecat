"""Configuration management for Twilio + Pipecat voice AI system."""

from pydantic import BaseSettings, Field
from typing import Optional
import os


class Settings(BaseSettings):
    """Application settings from environment variables."""
    
    # Twilio Configuration
    twilio_account_sid: str = Field(..., env="TWILIO_ACCOUNT_SID")
    twilio_auth_token: str = Field(..., env="TWILIO_AUTH_TOKEN")
    twilio_phone_number: str = Field(..., env="TWILIO_PHONE_NUMBER")
    
    # OpenAI Configuration
    openai_api_key: str = Field(..., env="OPENAI_API_KEY")
    
    # Deepgram Configuration
    deepgram_api_key: str = Field(..., env="DEEPGRAM_API_KEY")
    
    # TTS Configuration
    cartesia_api_key: Optional[str] = Field(None, env="CARTESIA_API_KEY")
    elevenlabs_api_key: Optional[str] = Field(None, env="ELEVENLABS_API_KEY")
    
    # Server Configuration
    host: str = Field("0.0.0.0", env="HOST")
    port: int = Field(8000, env="PORT")
    websocket_url: str = Field(..., env="WEBSOCKET_URL")
    
    # AI Configuration
    system_prompt: str = Field(
        "You are a helpful AI assistant speaking on the phone. "
        "Keep responses conversational, natural, and brief since this is a voice call.",
        env="SYSTEM_PROMPT"
    )
    voice_model: str = Field("sonic", env="VOICE_MODEL")
    tts_sample_rate: int = Field(24000, env="TTS_SAMPLE_RATE")
    
    # Call Configuration
    call_timeout_seconds: int = Field(300, env="CALL_TIMEOUT_SECONDS")
    vad_confidence_threshold: float = Field(0.8, env="VAD_CONFIDENCE_THRESHOLD")
    
    # Voice Activity Detection (VAD) Configuration - SileroVADAnalyzer with VADParams
    vad_confidence: float = Field(0.7, env="VAD_CONFIDENCE")
    vad_start_secs: float = Field(0.2, env="VAD_START_SECS") 
    vad_stop_secs: float = Field(1.5, env="VAD_STOP_SECS")  # Increased from default 0.8s
    vad_min_volume: float = Field(0.6, env="VAD_MIN_VOLUME")
    
    audio_format: str = Field("g711_ulaw", env="AUDIO_FORMAT")
    
    # Debug
    debug: bool = Field(False, env="DEBUG")
    log_level: str = Field("INFO", env="LOG_LEVEL")
    
    class Config:
        env_file = ".env"
        case_sensitive = False
    
    def validate_tts_config(self) -> bool:
        """Ensure at least one TTS service is configured."""
        return bool(self.cartesia_api_key or self.elevenlabs_api_key)
    
    def get_preferred_tts(self) -> str:
        """Get the preferred TTS service based on available keys."""
        if self.cartesia_api_key:
            return "cartesia"
        elif self.elevenlabs_api_key:
            return "elevenlabs"
        else:
            raise ValueError("No TTS service configured. Please set CARTESIA_API_KEY or ELEVENLABS_API_KEY")
    
    def validate_vad_config(self) -> bool:
        """Validate VAD configuration for reasonable values (VADParams)."""
        if self.vad_confidence < 0.1 or self.vad_confidence > 1.0:
            raise ValueError("VAD_CONFIDENCE must be between 0.1 and 1.0")
        if self.vad_start_secs < 0.0 or self.vad_start_secs > 2.0:
            raise ValueError("VAD_START_SECS must be between 0.0 and 2.0 seconds")
        if self.vad_stop_secs < 0.1:
            raise ValueError("VAD_STOP_SECS must be at least 0.1 seconds")
        if self.vad_stop_secs > 10.0:
            raise ValueError("VAD_STOP_SECS should not exceed 10.0 seconds (would feel unresponsive)")
        if self.vad_min_volume < 0.0 or self.vad_min_volume > 1.0:
            raise ValueError("VAD_MIN_VOLUME must be between 0.0 and 1.0")
        
        return True


# Global settings instance
settings = Settings()

# Validate TTS configuration on startup
if not settings.validate_tts_config():
    raise ValueError("At least one TTS service (Cartesia or ElevenLabs) must be configured")

# Validate VAD configuration on startup
if not settings.validate_vad_config():
    raise ValueError("VAD timing configuration is invalid")

# Set up logging level
import logging
logging.basicConfig(
    level=getattr(logging, settings.log_level),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)