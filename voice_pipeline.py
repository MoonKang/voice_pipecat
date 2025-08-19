"""
Pipecat Voice Pipeline Integration
Handles real-time voice processing with AI services (STT, LLM, TTS).
"""

import asyncio
import json
import logging
from typing import Any, Dict, Optional

from fastapi import WebSocket
import pipecat
from pipecat.frames.frames import Frame, AudioRawFrame, TextFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.processors.aggregators.openai_llm_context import OpenAILLMContext
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.services.deepgram import DeepgramSTTService
from pipecat.services.openai import OpenAILLMService
from pipecat.services.cartesia import CartesiaTTSService
from pipecat.services.elevenlabs import ElevenLabsTTSService
from pipecat.transports.network.fastapi_websocket import FastAPIWebsocketTransport, FastAPIWebsocketParams
from pipecat.serializers.twilio import TwilioFrameSerializer

from config import Settings

logger = logging.getLogger(__name__)


class VoicePipeline:
    """
    Pipecat-based voice processing pipeline for Twilio integration.
    Handles STT -> LLM -> TTS processing for real-time voice conversations.
    """
    
    def __init__(self, websocket: WebSocket, config: Settings):
        """
        Initialize the voice pipeline.
        
        Args:
            websocket: FastAPI WebSocket connection
            config: Application settings
        """
        self.websocket = websocket
        self.config = config
        self.pipeline_runner: Optional[PipelineRunner] = None
        self.transport: Optional[FastAPIWebsocketTransport] = None
        
        # Initialize services
        self._init_services()
        
    def _init_services(self):
        """Initialize AI services (STT, LLM, TTS)."""
        try:
            # Speech-to-Text (Deepgram)
            self.stt_service = DeepgramSTTService(
                api_key=self.config.deepgram_api_key,
                model="nova-2",
                language="en-US",
                sample_rate=24000,
                channels=1,
                encoding="linear16"
            )
            
            # Large Language Model (OpenAI)
            self.llm_service = OpenAILLMService(
                api_key=self.config.openai_api_key,
                model="gpt-3.5-turbo",
                max_tokens=150,  # Keep responses brief for phone calls
                temperature=0.7
            )
            
            # Text-to-Speech (choose based on config)
            preferred_tts = self.config.get_preferred_tts()
            if preferred_tts == "cartesia":
                self.tts_service = CartesiaTTSService(
                    api_key=self.config.cartesia_api_key,
                    voice_id=self.config.voice_model,
                    sample_rate=self.config.tts_sample_rate,
                    encoding="g711_ulaw"  # Twilio-compatible format
                )
            else:  # elevenlabs
                self.tts_service = ElevenLabsTTSService(
                    api_key=self.config.elevenlabs_api_key,
                    voice_id="21m00Tcm4TlvDq8ikWAM",  # Default voice
                    sample_rate=self.config.tts_sample_rate,
                    encoding="g711_ulaw"
                )
                
            logger.info(f"Services initialized with TTS: {preferred_tts}")
            
        except Exception as e:
            logger.error(f"Error initializing services: {str(e)}")
            raise
    
    async def start(self):
        """Start the voice processing pipeline."""
        try:
            logger.info("Starting voice pipeline")
            
            # Create Voice Activity Detection analyzer with configurable timing
            logger.info(f"Configuring SileroVADAnalyzer with VADParams: "
                       f"confidence={self.config.vad_confidence}, "
                       f"start_secs={self.config.vad_start_secs}s, "
                       f"stop_secs={self.config.vad_stop_secs}s, "
                       f"min_volume={self.config.vad_min_volume}")
            
            vad_params = VADParams(
                confidence=self.config.vad_confidence,
                start_secs=self.config.vad_start_secs,
                stop_secs=self.config.vad_stop_secs,
                min_volume=self.config.vad_min_volume
            )
            
            vad_analyzer = SileroVADAnalyzer(params=vad_params)
            
            # Create Twilio WebSocket transport with VAD analyzer
            
            transport_params = FastAPIWebsocketParams(
                audio_in_enabled=True,
                audio_out_enabled=True,
                vad_analyzer=vad_analyzer,
                serializer=TwilioFrameSerializer(
                    stream_sid="",  # Will be set from first message
                    call_sid=""     # Will be set from first message
                )
            )
            
            self.transport = FastAPIWebsocketTransport(
                websocket=self.websocket,
                params=transport_params
            )
            
            # Create LLM context with system prompt
            llm_context = OpenAILLMContext(
                messages=[{
                    "role": "system",
                    "content": self.config.system_prompt
                }]
            )
            
            # Build processing pipeline
            pipeline = Pipeline([
                self.transport.input(),           # Receive audio from Twilio
                self.stt_service,                 # Convert speech to text  
                llm_context,                      # Maintain conversation context
                self.llm_service,                 # Generate AI response
                self.tts_service,                 # Convert response to speech
                self.transport.output(),          # Send audio back to Twilio
            ])
            
            # Create and start pipeline runner
            self.pipeline_runner = PipelineRunner()
            
            # Create pipeline task
            task = PipelineTask(
                pipeline,
                params=PipelineParams(
                    allow_interruptions=True,
                    enable_metrics=True,
                    enable_usage_metrics=True,
                )
            )
            
            # Start the pipeline task
            await self.pipeline_runner.run(task)
            
            logger.info("Voice pipeline started successfully")
            
        except Exception as e:
            logger.error(f"Error starting voice pipeline: {str(e)}")
            raise
    
    async def handle_message(self, message: str):
        """
        Handle incoming WebSocket message from Twilio.
        
        Args:
            message: JSON message from Twilio Media Streams
        """
        try:
            # Parse Twilio message
            data = json.loads(message)
            message_type = data.get("event")
            
            if message_type == "connected":
                logger.info("Twilio Media Stream connected")
                
            elif message_type == "start":
                # Extract stream and call SIDs
                stream_sid = data.get("start", {}).get("streamSid")
                call_sid = data.get("start", {}).get("callSid")
                
                logger.info(f"Media stream started - Stream SID: {stream_sid}, Call SID: {call_sid}")
                
                # Update serializer with SIDs
                if self.transport and self.transport.serializer:
                    self.transport.serializer.stream_sid = stream_sid
                    self.transport.serializer.call_sid = call_sid
                    
            elif message_type == "media":
                # Audio data from caller
                payload = data.get("media", {}).get("payload")
                if payload and self.transport:
                    # Process audio through pipeline
                    audio_frame = AudioRawFrame(
                        audio=payload,
                        sample_rate=8000,  # Twilio uses 8kHz
                        num_channels=1
                    )
                    await self.transport.process_frame(audio_frame)
                    
            elif message_type == "stop":
                logger.info("Media stream stopped")
                await self.cleanup()
                
        except json.JSONDecodeError:
            logger.error(f"Invalid JSON in WebSocket message: {message}")
            
        except Exception as e:
            logger.error(f"Error handling WebSocket message: {str(e)}")
    
    async def send_text_message(self, text: str):
        """
        Send a text message through the pipeline (useful for testing).
        
        Args:
            text: Text to convert to speech and send
        """
        try:
            if self.transport:
                text_frame = TextFrame(text=text)
                await self.transport.process_frame(text_frame)
                
        except Exception as e:
            logger.error(f"Error sending text message: {str(e)}")
    
    async def cleanup(self):
        """Clean up pipeline resources."""
        try:
            logger.info("Cleaning up voice pipeline")
            
            if self.pipeline_runner:
                await self.pipeline_runner.cleanup()
                self.pipeline_runner = None
                
            if self.transport:
                await self.transport.cleanup()
                self.transport = None
                
            logger.info("Voice pipeline cleanup completed")
            
        except Exception as e:
            logger.error(f"Error during cleanup: {str(e)}")
    
    async def get_metrics(self) -> Dict[str, Any]:
        """Get pipeline performance metrics."""
        try:
            if self.pipeline_runner:
                return await self.pipeline_runner.get_metrics()
            return {}
            
        except Exception as e:
            logger.error(f"Error getting metrics: {str(e)}")
            return {}
    
    def is_active(self) -> bool:
        """Check if pipeline is active."""
        return self.pipeline_runner is not None and self.transport is not None


# Helper function for pipeline factory
def create_voice_pipeline(websocket: WebSocket, config: Settings) -> VoicePipeline:
    """
    Factory function to create a voice pipeline instance.
    
    Args:
        websocket: FastAPI WebSocket connection
        config: Application settings
        
    Returns:
        VoicePipeline instance
    """
    return VoicePipeline(websocket, config)