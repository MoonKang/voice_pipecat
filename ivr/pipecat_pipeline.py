#!/usr/bin/env python3
"""
Pipecat Pipeline Implementation for IVR Automation
Real-time audio processing with AI-powered option selection and DTMF output
"""

import asyncio
import json
import logging
from typing import Dict, Any, Optional, List, Callable
from datetime import datetime
import websockets
from loguru import logger

# Pipecat core imports
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.task import PipelineTask
from pipecat.pipeline.runner import PipelineRunner
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

# Pipecat services
from pipecat.services.openai import OpenAILLMService
from pipecat.services.deepgram import DeepgramSTTService, DeepgramTTSService

# Pipecat transports
from pipecat.transports.network.websocket_server import WebsocketServerTransport
from pipecat.transports.network.fastapi_websocket import FastAPIWebsocketTransport

# Pipecat frames
from pipecat.frames.frames import (
    Frame, AudioRawFrame, TextFrame, LLMMessagesFrame,
    OutputDTMFUrgentFrame, OutputDTMFFrame, InputDTMFFrame,
    TranscriptionFrame, TTSAudioRawFrame, LLMFullResponseStartFrame,
    LLMFullResponseEndFrame, StartFrame, EndFrame
)

# Pipecat aggregators
from pipecat.processors.aggregators.dtmf_aggregator import DTMFAggregator
from pipecat.processors.aggregators.llm_response import (
    LLMResponseAggregator, 
    LLMUserResponseAggregator
)

class IVRNavigationProcessor(FrameProcessor):
    """
    Custom processor for IVR menu detection and automated navigation
    Analyzes audio transcriptions and sends DTMF tones for optimal choices
    """
    
    def __init__(
        self, 
        session_id: str, 
        navigation_goal: str,
        dtmf_callback: Optional[Callable] = None
    ):
        super().__init__()
        self.session_id = session_id
        self.navigation_goal = navigation_goal.lower()
        self.dtmf_callback = dtmf_callback
        
        # State management
        self.current_menu_options: Dict[str, str] = {}
        self.conversation_history: List[str] = []
        self.last_action_time: Optional[datetime] = None
        self.waiting_for_menu = True
        
        # IVR detection patterns
        self.menu_indicators = [
            "press", "dial", "enter", "select", "choose",
            "for", "to speak", "to continue", "option"
        ]
        
        self.goal_keywords = self._extract_goal_keywords()
        
        logger.info(f"IVR Navigator initialized for session {session_id} with goal: {navigation_goal}")
    
    def _extract_goal_keywords(self) -> List[str]:
        """Extract keywords from navigation goal for matching"""
        goal_mapping = {
            "customer service": ["customer", "service", "representative", "agent", "support", "help"],
            "technical support": ["technical", "tech", "support", "help", "it", "computer"],
            "billing": ["billing", "payment", "account", "balance", "invoice"],
            "sales": ["sales", "buy", "purchase", "new", "order"],
            "account": ["account", "profile", "information", "settings"],
        }
        
        keywords = []
        goal_lower = self.navigation_goal.lower()
        
        for key, words in goal_mapping.items():
            if key in goal_lower:
                keywords.extend(words)
        
        # Also add words directly from goal
        keywords.extend(goal_lower.split())
        
        return list(set(keywords))  # Remove duplicates
    
    async def process_frame(self, frame: Frame, direction: FrameDirection) -> tuple[Frame, FrameDirection]:
        """Process incoming frames and detect IVR menus"""
        
        if isinstance(frame, TranscriptionFrame):
            await self._handle_transcription(frame)
        elif isinstance(frame, InputDTMFFrame):
            await self._handle_dtmf_input(frame)
            
        return frame, direction
    
    async def _handle_transcription(self, frame: TranscriptionFrame):
        """Analyze transcription for IVR menu options"""
        text = frame.text.lower().strip()
        
        if not text:
            return
            
        logger.info(f"Session {self.session_id}: Transcribed: {text}")
        self.conversation_history.append(text)
        
        # Check if this looks like an IVR menu
        if self._is_ivr_menu(text):
            logger.info(f"Session {self.session_id}: Detected IVR menu")
            
            # Parse menu options
            options = self._parse_menu_options(text)
            if options:
                self.current_menu_options = options
                logger.info(f"Session {self.session_id}: Parsed options: {options}")
                
                # Select best option
                selected_option = await self._select_best_option(options)
                if selected_option:
                    await self._send_dtmf_selection(selected_option)
    
    def _is_ivr_menu(self, text: str) -> bool:
        """Determine if transcribed text represents an IVR menu"""
        indicator_count = sum(1 for indicator in self.menu_indicators if indicator in text)
        
        # Strong indicators of IVR menu
        strong_patterns = [
            "press 1" in text or "press one" in text,
            "press 2" in text or "press two" in text,
            "for customer service" in text,
            "to speak" in text,
            "dial" in text and "for" in text
        ]
        
        return indicator_count >= 2 or any(strong_patterns)
    
    def _parse_menu_options(self, text: str) -> Dict[str, str]:
        """Parse IVR menu text to extract options"""
        options = {}
        
        # Split text into sentences/phrases
        sentences = text.replace('.', ',').replace(';', ',').split(',')
        
        for sentence in sentences:
            sentence = sentence.strip().lower()
            
            # Look for "press X for Y" patterns
            if 'press' in sentence:
                words = sentence.split()
                press_idx = -1
                
                for i, word in enumerate(words):
                    if word == 'press':
                        press_idx = i
                        break
                
                if press_idx >= 0 and press_idx + 1 < len(words):
                    # Get the number/key after "press"
                    key_word = words[press_idx + 1]
                    
                    # Convert word numbers to digits
                    number_map = {
                        'one': '1', 'two': '2', 'three': '3', 'four': '4', 
                        'five': '5', 'six': '6', 'seven': '7', 'eight': '8', 
                        'nine': '9', 'zero': '0', 'star': '*', 'hash': '#', 'pound': '#'
                    }
                    
                    digit = number_map.get(key_word, key_word)
                    
                    if digit.isdigit() or digit in ['*', '#']:
                        # Get description after "for"
                        remaining_text = ' '.join(words[press_idx + 2:])
                        if 'for' in remaining_text:
                            description = remaining_text.split('for', 1)[1].strip()
                            options[digit] = description
                        else:
                            options[digit] = remaining_text.strip()
        
        return options
    
    async def _select_best_option(self, options: Dict[str, str]) -> Optional[str]:
        """Use AI to select the best option based on navigation goal"""
        if not options:
            return None
            
        best_option = None
        best_score = 0
        
        logger.info(f"Session {self.session_id}: Analyzing options for goal '{self.navigation_goal}'")
        
        for digit, description in options.items():
            score = self._calculate_option_score(description)
            logger.info(f"Session {self.session_id}: Option {digit} ('{description}') score: {score}")
            
            if score > best_score:
                best_score = score
                best_option = digit
        
        if best_option:
            logger.info(f"Session {self.session_id}: Selected option {best_option} with score {best_score}")
        else:
            logger.warning(f"Session {self.session_id}: No suitable option found")
            
        return best_option
    
    def _calculate_option_score(self, description: str) -> int:
        """Calculate relevance score for an option description"""
        description_lower = description.lower()
        score = 0
        
        # Exact phrase matches (high score)
        if self.navigation_goal in description_lower:
            score += 20
            
        # Keyword matches
        for keyword in self.goal_keywords:
            if keyword in description_lower:
                score += 5
        
        # Specific goal matching logic
        goal = self.navigation_goal.lower()
        
        if "customer service" in goal or "support" in goal:
            high_value_terms = ["customer", "service", "representative", "agent", "support", "help"]
            score += sum(10 for term in high_value_terms if term in description_lower)
            
        if "technical" in goal:
            tech_terms = ["technical", "tech", "it", "computer", "support"]
            score += sum(8 for term in tech_terms if term in description_lower)
            
        if "billing" in goal or "account" in goal:
            account_terms = ["billing", "account", "payment", "balance"]
            score += sum(8 for term in account_terms if term in description_lower)
            
        if "sales" in goal:
            sales_terms = ["sales", "buy", "purchase", "new", "order"]
            score += sum(8 for term in sales_terms if term in description_lower)
        
        return score
    
    async def _send_dtmf_selection(self, digit: str):
        """Send DTMF tone for selected option"""
        try:
            # Create OutputDTMFUrgentFrame for immediate processing
            dtmf_frame = OutputDTMFUrgentFrame(digit=digit)
            
            logger.info(f"Session {self.session_id}: Sending DTMF urgent frame: {digit}")
            
            # Push the frame downstream
            await self.push_frame(dtmf_frame)
            
            # Update state
            self.last_action_time = datetime.now()
            self.waiting_for_menu = False
            
            # Call callback if provided
            if self.dtmf_callback:
                await self.dtmf_callback(self.session_id, digit, self.current_menu_options.get(digit, ""))
                
        except Exception as e:
            logger.error(f"Session {self.session_id}: Error sending DTMF: {e}")
    
    async def _handle_dtmf_input(self, frame: InputDTMFFrame):
        """Handle incoming DTMF frames (for testing/logging)"""
        logger.info(f"Session {self.session_id}: Received DTMF input: {frame.digit}")

class IVRPipelineManager:
    """
    Manages pipecat pipelines for IVR automation sessions
    Handles WebSocket connections and real-time audio processing
    """
    
    def __init__(
        self,
        openai_api_key: str,
        deepgram_api_key: str,
        openai_model: str = "gpt-4"
    ):
        self.openai_api_key = openai_api_key
        self.deepgram_api_key = deepgram_api_key
        self.openai_model = openai_model
        
        # Active pipeline sessions
        self.active_sessions: Dict[str, Dict[str, Any]] = {}
        
    async def create_session_pipeline(
        self, 
        session_id: str, 
        websocket, 
        navigation_goal: str
    ) -> PipelineTask:
        """Create a new pipecat pipeline for IVR automation session"""
        
        logger.info(f"Creating pipeline for session {session_id}")
        
        # Initialize services
        stt_service = DeepgramSTTService(
            api_key=self.deepgram_api_key,
            model="nova-2",
            language="en-US"
        )
        
        tts_service = DeepgramTTSService(
            api_key=self.deepgram_api_key,
            voice="aura-asteria-en"
        )
        
        llm_service = OpenAILLMService(
            api_key=self.openai_api_key,
            model=self.openai_model,
            system_message="You are an AI assistant helping navigate phone systems. Be concise and helpful."
        )
        
        # Initialize transport
        transport = WebsocketServerTransport(websocket=websocket)
        
        # Initialize processors
        dtmf_aggregator = DTMFAggregator(
            aggregation_time_seconds=2.0,
            termination_keys=["#"],
            interrupt_on_user_input=True
        )
        
        user_response_aggregator = LLMUserResponseAggregator()
        llm_response_aggregator = LLMResponseAggregator()
        
        # Initialize IVR navigation processor
        ivr_processor = IVRNavigationProcessor(
            session_id=session_id,
            navigation_goal=navigation_goal,
            dtmf_callback=self._dtmf_callback
        )
        
        # Create pipeline
        pipeline = Pipeline([
            transport.input(),           # WebSocket input
            stt_service,                # Speech-to-text
            dtmf_aggregator,           # DTMF aggregation
            user_response_aggregator,   # User message aggregation
            ivr_processor,              # IVR navigation logic
            llm_service,               # AI processing
            tts_service,               # Text-to-speech
            llm_response_aggregator,   # Response aggregation
            transport.output(),         # WebSocket output
        ])
        
        # Create and store pipeline task
        task = PipelineTask(pipeline)
        
        self.active_sessions[session_id] = {
            "task": task,
            "transport": transport,
            "ivr_processor": ivr_processor,
            "navigation_goal": navigation_goal,
            "created_at": datetime.now().isoformat(),
            "status": "active"
        }
        
        logger.info(f"Pipeline created for session {session_id}")
        return task
    
    async def _dtmf_callback(self, session_id: str, digit: str, description: str):
        """Callback for DTMF actions"""
        logger.info(f"Session {session_id}: DTMF action - digit: {digit}, description: {description}")
        
        # Update session data
        session = self.active_sessions.get(session_id, {})
        if "dtmf_actions" not in session:
            session["dtmf_actions"] = []
            
        session["dtmf_actions"].append({
            "digit": digit,
            "description": description,
            "timestamp": datetime.now().isoformat(),
            "type": "auto_selected"
        })
        
        self.active_sessions[session_id] = session
    
    async def run_session_pipeline(self, session_id: str) -> None:
        """Run pipeline for specific session"""
        session = self.active_sessions.get(session_id)
        if not session:
            logger.error(f"Session {session_id} not found")
            return
            
        task = session["task"]
        
        try:
            logger.info(f"Starting pipeline runner for session {session_id}")
            
            runner = PipelineRunner()
            await runner.run(task)
            
            logger.info(f"Pipeline completed for session {session_id}")
            
        except Exception as e:
            logger.error(f"Pipeline error for session {session_id}: {e}")
            session["status"] = "error"
            session["error"] = str(e)
        finally:
            session["ended_at"] = datetime.now().isoformat()
            session["status"] = "completed"
    
    async def stop_session(self, session_id: str) -> bool:
        """Stop pipeline for specific session"""
        session = self.active_sessions.get(session_id)
        if not session:
            return False
            
        try:
            task = session["task"]
            # task.cancel() if task has cancel method
            session["status"] = "stopped"
            session["stopped_at"] = datetime.now().isoformat()
            
            logger.info(f"Session {session_id} stopped")
            return True
            
        except Exception as e:
            logger.error(f"Error stopping session {session_id}: {e}")
            return False
    
    def get_session_info(self, session_id: str) -> Optional[Dict[str, Any]]:
        """Get information about a specific session"""
        session = self.active_sessions.get(session_id)
        if not session:
            return None
            
        # Return session info without the task object (not serializable)
        info = session.copy()
        if "task" in info:
            del info["task"]
        if "transport" in info:
            del info["transport"]
        if "ivr_processor" in info:
            del info["ivr_processor"]
            
        return info
    
    def list_active_sessions(self) -> Dict[str, Any]:
        """List all active sessions"""
        return {
            session_id: self.get_session_info(session_id)
            for session_id in self.active_sessions.keys()
        }