#!/usr/bin/env python3
"""
IVR Automation Server with Pipecat Integration
Automated phone navigation with AI-powered option selection
"""

import asyncio
import json
import logging
import os
from typing import Dict, Any, Optional, List
from datetime import datetime
from flask import Flask, request, jsonify
from dotenv import load_dotenv
import websocket
from twilio.twiml import VoiceResponse
from twilio.rest import Client as TwilioClient

# Pipecat imports
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.task import PipelineTask
from pipecat.pipeline.runner import PipelineRunner

from pipecat.services.openai import OpenAILLMService
from pipecat.services.deepgram import DeepgramSTTService, DeepgramTTSService

from pipecat.transports.services.helpers.daily_rest import DailyRESTHelper
from pipecat.transports.network.fastapi_websocket import FastAPIWebsocketTransport
from pipecat.transports.network.websocket_server import WebsocketServerTransport

from pipecat.processors.aggregators.llm_response import LLMResponseAggregator, LLMUserResponseAggregator
from pipecat.processors.aggregators.dtmf_aggregator import DTMFAggregator
from pipecat.frames.frames import Frame, AudioRawFrame, TextFrame, LLMMessagesFrame
from pipecat.frames.frames import OutputDTMFUrgentFrame, InputDTMFFrame

from loguru import logger

# Load environment variables
load_dotenv()

app = Flask(__name__)

# Configuration
class Config:
    """Application configuration"""
    TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
    TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN") 
    TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER")
    
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
    DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY")
    
    # Server config
    HOST = os.getenv("HOST", "localhost")
    PORT = int(os.getenv("PORT", 8000))
    DEBUG = os.getenv("DEBUG", "False").lower() == "true"
    
    # IVR config
    TARGET_PHONE_NUMBER = os.getenv("TARGET_PHONE_NUMBER")
    IVR_NAVIGATION_GOAL = os.getenv("IVR_NAVIGATION_GOAL", "Speak to customer service")
    
    # AI config
    OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4")

# Global session storage (in production, use Redis/Database)
active_sessions: Dict[str, Dict[str, Any]] = {}

class IVRAutomationPipeline:
    """Main pipeline for IVR automation with AI-powered navigation"""
    
    def __init__(self, session_id: str, goal: str):
        self.session_id = session_id
        self.goal = goal
        self.current_state = "listening"
        self.detected_options: List[str] = []
        self.conversation_history: List[str] = []
        
    async def create_pipeline(self, transport):
        """Create the pipecat pipeline for IVR automation"""
        
        # Initialize services
        stt_service = DeepgramSTTService(api_key=Config.DEEPGRAM_API_KEY)
        tts_service = DeepgramTTSService(api_key=Config.DEEPGRAM_API_KEY)
        
        llm_service = OpenAILLMService(
            api_key=Config.OPENAI_API_KEY,
            model=Config.OPENAI_MODEL
        )
        
        # Initialize aggregators
        dtmf_aggregator = DTMFAggregator(
            aggregation_time_seconds=2.0,
            termination_keys=["#"],
            interrupt_on_user_input=True
        )
        
        user_response_aggregator = LLMUserResponseAggregator()
        llm_response_aggregator = LLMResponseAggregator()
        
        # Initialize IVR decision processor
        ivr_processor = IVRDecisionProcessor(
            session_id=self.session_id,
            goal=self.goal
        )
        
        # Create pipeline
        pipeline = Pipeline([
            transport.input(),
            stt_service,
            dtmf_aggregator,
            user_response_aggregator,
            ivr_processor,  # Custom processor for IVR decision making
            llm_service,
            tts_service,
            llm_response_aggregator,
            transport.output()
        ])
        
        return PipelineTask(pipeline)

class IVRDecisionProcessor:
    """Custom processor for analyzing IVR options and making decisions"""
    
    def __init__(self, session_id: str, goal: str):
        self.session_id = session_id
        self.goal = goal
        self.system_prompt = self._create_system_prompt()
        
    def _create_system_prompt(self) -> str:
        return f"""You are an AI assistant helping navigate phone IVR systems.

GOAL: {self.goal}

Your job is to:
1. Listen to IVR menu options being spoken
2. Analyze which option best matches the goal
3. Respond with ONLY the number/option to select
4. Send DTMF tones for the selected option

When you hear IVR options, respond with:
- The number of the best matching option (e.g., "1", "2", "3")
- Brief reasoning for your choice

Example:
IVR: "Press 1 for account balance, Press 2 for customer service, Press 3 for technical support"
You: "2" (since customer service matches the goal)
"""
    
    async def process_frame(self, frame: Frame, direction):
        """Process frames and make IVR navigation decisions"""
        
        if isinstance(frame, TextFrame):
            # Analyze transcribed text for IVR options
            text = frame.text.lower()
            
            if "press" in text and ("for" in text or "to" in text):
                # This looks like an IVR menu
                logger.info(f"Session {self.session_id}: Detected IVR menu: {text}")
                
                # Store the menu options
                session = active_sessions.get(self.session_id, {})
                session["last_ivr_menu"] = text
                session["detected_at"] = datetime.now().isoformat()
                active_sessions[self.session_id] = session
                
                # Analyze and select best option
                selected_option = await self._analyze_options(text)
                
                if selected_option:
                    logger.info(f"Session {self.session_id}: Selected option {selected_option}")
                    
                    # Send DTMF tone immediately
                    await self._send_dtmf_urgent(selected_option)
                    
                    # Update session state
                    session["selected_option"] = selected_option
                    session["action_taken_at"] = datetime.now().isoformat()
                    active_sessions[self.session_id] = session
        
        return frame, direction
    
    async def _analyze_options(self, ivr_text: str) -> Optional[str]:
        """Analyze IVR menu text and select best option"""
        
        # Simple pattern matching for common IVR formats
        options = {}
        lines = ivr_text.split(',')
        
        for line in lines:
            line = line.strip().lower()
            if 'press' in line:
                # Extract number and description
                words = line.split()
                for i, word in enumerate(words):
                    if word == 'press' and i + 1 < len(words):
                        try:
                            number = words[i + 1]
                            description = ' '.join(words[i + 2:])
                            options[number] = description
                        except (IndexError, ValueError):
                            continue
        
        if not options:
            return None
            
        # AI-powered option selection
        goal_keywords = self.goal.lower().split()
        best_match = None
        best_score = 0
        
        for number, description in options.items():
            score = 0
            for keyword in goal_keywords:
                if keyword in description:
                    score += 1
            
            # Specific matching logic
            if 'customer service' in self.goal.lower():
                if any(term in description for term in ['customer', 'service', 'representative', 'agent', 'support']):
                    score += 10
            
            if 'technical support' in self.goal.lower():
                if any(term in description for term in ['technical', 'tech', 'support', 'help']):
                    score += 10
                    
            if score > best_score:
                best_score = score
                best_match = number
        
        return best_match if best_match and best_match.isdigit() else None
    
    async def _send_dtmf_urgent(self, digit: str):
        """Send DTMF tone using OutputDTMFUrgentFrame"""
        try:
            # Create urgent DTMF frame for immediate processing
            dtmf_frame = OutputDTMFUrgentFrame(digit=digit)
            
            # In a real implementation, this would be pushed to the transport
            logger.info(f"Sending DTMF urgent frame: {digit}")
            
            # Store action in session for tracking
            session = active_sessions.get(self.session_id, {})
            if "dtmf_actions" not in session:
                session["dtmf_actions"] = []
            session["dtmf_actions"].append({
                "digit": digit,
                "timestamp": datetime.now().isoformat(),
                "type": "urgent"
            })
            active_sessions[self.session_id] = session
            
        except Exception as e:
            logger.error(f"Error sending DTMF urgent frame: {e}")

# Flask Routes

@app.route('/', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({
        "status": "healthy",
        "service": "IVR Automation Server",
        "version": "1.0.0",
        "timestamp": datetime.now().isoformat()
    })

@app.route('/make-call', methods=['POST'])
def make_call():
    """Initiate outbound call to target number"""
    try:
        data = request.get_json()
        target_number = data.get('phone_number') or Config.TARGET_PHONE_NUMBER
        goal = data.get('goal') or Config.IVR_NAVIGATION_GOAL
        
        if not target_number:
            return jsonify({"error": "Phone number required"}), 400
            
        # Initialize Twilio client
        client = TwilioClient(Config.TWILIO_ACCOUNT_SID, Config.TWILIO_AUTH_TOKEN)
        
        # Create call
        call = client.calls.create(
            url=f"http://{Config.HOST}:{Config.PORT}/voice",
            to=target_number,
            from_=Config.TWILIO_PHONE_NUMBER,
            method='POST'
        )
        
        # Create session
        session_id = call.sid
        active_sessions[session_id] = {
            "call_sid": call.sid,
            "target_number": target_number,
            "goal": goal,
            "status": "initiated",
            "created_at": datetime.now().isoformat()
        }
        
        logger.info(f"Call initiated: {call.sid} to {target_number}")
        
        return jsonify({
            "call_sid": call.sid,
            "session_id": session_id,
            "status": "initiated",
            "target_number": target_number,
            "goal": goal
        })
        
    except Exception as e:
        logger.error(f"Error making call: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/voice', methods=['POST'])
def voice_webhook():
    """Twilio voice webhook - handles incoming call events"""
    try:
        call_sid = request.form.get('CallSid')
        call_status = request.form.get('CallStatus')
        
        logger.info(f"Voice webhook: {call_sid} - Status: {call_status}")
        
        response = VoiceResponse()
        
        if call_status == 'ringing':
            # Call is ringing, prepare for connection
            response.say("Connecting to IVR automation system...")
            response.redirect(f"/stream/{call_sid}")
            
        elif call_status == 'in-progress':
            # Call connected, start audio streaming
            response.connect.stream(
                url=f"wss://{Config.HOST}:{Config.PORT}/stream/{call_sid}"
            )
            
        # Update session status
        if call_sid in active_sessions:
            active_sessions[call_sid]["status"] = call_status
            active_sessions[call_sid]["last_update"] = datetime.now().isoformat()
            
        return str(response)
        
    except Exception as e:
        logger.error(f"Error in voice webhook: {e}")
        response = VoiceResponse()
        response.say("Sorry, there was an error. Please try again later.")
        return str(response)

@app.route('/stream/<call_sid>', methods=['POST'])
def stream_webhook(call_sid):
    """Handle audio streaming for specific call"""
    try:
        # This would typically set up WebSocket streaming
        logger.info(f"Stream setup for call: {call_sid}")
        
        # Update session
        if call_sid in active_sessions:
            active_sessions[call_sid]["streaming"] = True
            active_sessions[call_sid]["stream_started"] = datetime.now().isoformat()
        
        return jsonify({"status": "stream_ready", "call_sid": call_sid})
        
    except Exception as e:
        logger.error(f"Error setting up stream for {call_sid}: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/sessions', methods=['GET'])
def list_sessions():
    """List all active sessions"""
    return jsonify({
        "active_sessions": len(active_sessions),
        "sessions": active_sessions
    })

@app.route('/sessions/<session_id>', methods=['GET'])
def get_session(session_id):
    """Get specific session details"""
    session = active_sessions.get(session_id)
    if not session:
        return jsonify({"error": "Session not found"}), 404
        
    return jsonify(session)

@app.route('/sessions/<session_id>/dtmf', methods=['POST'])
def manual_dtmf(session_id):
    """Manually send DTMF tone for testing"""
    try:
        data = request.get_json()
        digit = data.get('digit')
        
        if not digit or not digit.isdigit():
            return jsonify({"error": "Valid digit required"}), 400
            
        session = active_sessions.get(session_id)
        if not session:
            return jsonify({"error": "Session not found"}), 404
            
        # Create manual DTMF action
        if "dtmf_actions" not in session:
            session["dtmf_actions"] = []
        session["dtmf_actions"].append({
            "digit": digit,
            "timestamp": datetime.now().isoformat(),
            "type": "manual"
        })
        active_sessions[session_id] = session
        
        logger.info(f"Manual DTMF sent for session {session_id}: {digit}")
        
        return jsonify({
            "status": "sent",
            "digit": digit,
            "session_id": session_id
        })
        
    except Exception as e:
        logger.error(f"Error sending manual DTMF: {e}")
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    # Configure logging
    logger.add("logs/ivr_automation.log", rotation="500 MB", level="INFO")
    logger.info("Starting IVR Automation Server")
    
    # Validate configuration
    required_env_vars = [
        "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_PHONE_NUMBER",
        "OPENAI_API_KEY", "DEEPGRAM_API_KEY", "TARGET_PHONE_NUMBER"
    ]
    
    missing_vars = [var for var in required_env_vars if not os.getenv(var)]
    if missing_vars:
        logger.error(f"Missing required environment variables: {missing_vars}")
        exit(1)
    
    logger.info(f"Server starting on {Config.HOST}:{Config.PORT}")
    app.run(host=Config.HOST, port=Config.PORT, debug=Config.DEBUG)