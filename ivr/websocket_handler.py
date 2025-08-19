#!/usr/bin/env python3
"""
WebSocket Handler for Real-time IVR Communication
Handles WebSocket connections between Twilio and pipecat pipeline
"""

import asyncio
import json
import base64
from typing import Dict, Any, Optional
from datetime import datetime
import websockets
from loguru import logger

from pipecat_pipeline import IVRPipelineManager
from ai_decision_engine import IVRDecisionEngine

class IVRWebSocketHandler:
    """
    WebSocket handler for real-time IVR communication
    Manages connections between telephony provider and pipecat pipeline
    """
    
    def __init__(
        self,
        openai_api_key: str,
        deepgram_api_key: str,
        openai_model: str = "gpt-4"
    ):
        self.pipeline_manager = IVRPipelineManager(
            openai_api_key=openai_api_key,
            deepgram_api_key=deepgram_api_key,
            openai_model=openai_model
        )
        
        self.decision_engine = IVRDecisionEngine(
            openai_api_key=openai_api_key,
            model=openai_model
        )
        
        # Active WebSocket connections
        self.connections: Dict[str, websockets.WebSocketServerProtocol] = {}
        
        # Session data
        self.sessions: Dict[str, Dict[str, Any]] = {}
        
    async def handle_connection(self, websocket, path: str):
        """Handle incoming WebSocket connection"""
        
        # Extract session ID from path (e.g., /stream/call_sid)
        path_parts = path.strip('/').split('/')
        if len(path_parts) < 2 or path_parts[0] != 'stream':
            logger.error(f"Invalid WebSocket path: {path}")
            await websocket.close(code=4000, reason="Invalid path")
            return
            
        session_id = path_parts[1]
        
        try:
            logger.info(f"WebSocket connection established for session: {session_id}")
            
            # Store connection
            self.connections[session_id] = websocket
            
            # Initialize session if not exists
            if session_id not in self.sessions:
                self.sessions[session_id] = {
                    "session_id": session_id,
                    "status": "connected",
                    "connected_at": datetime.now().isoformat(),
                    "navigation_goal": "Speak to customer service",  # Default goal
                    "messages_received": 0,
                    "dtmf_sent": 0
                }
            
            # Update session status
            self.sessions[session_id]["status"] = "connected"
            self.sessions[session_id]["websocket_connected_at"] = datetime.now().isoformat()
            
            # Create and start pipecat pipeline
            await self._start_pipeline(session_id, websocket)
            
            # Handle messages
            await self._handle_messages(session_id, websocket)
            
        except websockets.exceptions.ConnectionClosed:
            logger.info(f"WebSocket connection closed for session: {session_id}")
        except Exception as e:
            logger.error(f"Error handling WebSocket connection for session {session_id}: {e}")
        finally:
            # Cleanup
            await self._cleanup_session(session_id)
    
    async def _start_pipeline(self, session_id: str, websocket):
        """Start pipecat pipeline for session"""
        try:
            session = self.sessions[session_id]
            navigation_goal = session.get("navigation_goal", "Speak to customer service")
            
            # Create pipeline
            pipeline_task = await self.pipeline_manager.create_session_pipeline(
                session_id=session_id,
                websocket=websocket,
                navigation_goal=navigation_goal
            )
            
            # Start pipeline in background
            asyncio.create_task(
                self.pipeline_manager.run_session_pipeline(session_id)
            )
            
            logger.info(f"Pipeline started for session: {session_id}")
            
        except Exception as e:
            logger.error(f"Error starting pipeline for session {session_id}: {e}")
            raise
    
    async def _handle_messages(self, session_id: str, websocket):
        """Handle incoming WebSocket messages"""
        
        try:
            async for message in websocket:
                await self._process_message(session_id, message)
                
        except websockets.exceptions.ConnectionClosed:
            logger.info(f"Connection closed during message handling for session: {session_id}")
        except Exception as e:
            logger.error(f"Error handling messages for session {session_id}: {e}")
    
    async def _process_message(self, session_id: str, message):
        """Process individual WebSocket message"""
        
        try:
            # Update message counter
            self.sessions[session_id]["messages_received"] += 1
            
            # Handle different message types
            if isinstance(message, str):
                # JSON message
                try:
                    data = json.loads(message)
                    await self._handle_json_message(session_id, data)
                except json.JSONDecodeError:
                    # Plain text message
                    await self._handle_text_message(session_id, message)
            else:
                # Binary message (audio data)
                await self._handle_audio_message(session_id, message)
                
        except Exception as e:
            logger.error(f"Error processing message for session {session_id}: {e}")
    
    async def _handle_json_message(self, session_id: str, data: Dict[str, Any]):
        """Handle JSON WebSocket messages"""
        
        message_type = data.get("type", "unknown")
        
        if message_type == "start":
            # Stream start
            logger.info(f"Stream started for session: {session_id}")
            self.sessions[session_id]["stream_started"] = True
            
        elif message_type == "media":
            # Audio data
            payload = data.get("media", {}).get("payload", "")
            if payload:
                # Decode base64 audio data
                audio_data = base64.b64decode(payload)
                await self._handle_audio_data(session_id, audio_data)
                
        elif message_type == "stop":
            # Stream stop
            logger.info(f"Stream stopped for session: {session_id}")
            self.sessions[session_id]["stream_stopped"] = True
            
        elif message_type == "dtmf":
            # DTMF input
            digit = data.get("digit", "")
            if digit:
                await self._handle_dtmf_input(session_id, digit)
                
        else:
            logger.debug(f"Unknown message type '{message_type}' for session {session_id}")
    
    async def _handle_text_message(self, session_id: str, text: str):
        """Handle plain text WebSocket messages"""
        logger.debug(f"Text message for session {session_id}: {text}")
        
        # Could be used for control messages or debugging
        if text.startswith("GOAL:"):
            # Update navigation goal
            new_goal = text[5:].strip()
            self.sessions[session_id]["navigation_goal"] = new_goal
            logger.info(f"Updated goal for session {session_id}: {new_goal}")
    
    async def _handle_audio_message(self, session_id: str, audio_data: bytes):
        """Handle binary audio WebSocket messages"""
        # Forward audio data to pipecat pipeline
        # This would integrate with the pipeline's audio input
        logger.debug(f"Audio data received for session {session_id}: {len(audio_data)} bytes")
    
    async def _handle_audio_data(self, session_id: str, audio_data: bytes):
        """Process decoded audio data"""
        # Forward to pipecat pipeline for STT processing
        logger.debug(f"Processing audio data for session {session_id}: {len(audio_data)} bytes")
        
        # In a complete implementation, this would:
        # 1. Convert audio format if needed
        # 2. Send to STT service via pipeline
        # 3. Handle transcription results
    
    async def _handle_dtmf_input(self, session_id: str, digit: str):
        """Handle DTMF input from user"""
        logger.info(f"DTMF input received for session {session_id}: {digit}")
        
        session = self.sessions[session_id]
        if "dtmf_received" not in session:
            session["dtmf_received"] = []
        
        session["dtmf_received"].append({
            "digit": digit,
            "timestamp": datetime.now().isoformat(),
            "type": "user_input"
        })
    
    async def send_dtmf_urgent(self, session_id: str, digit: str) -> bool:
        """Send urgent DTMF tone to session"""
        
        if session_id not in self.connections:
            logger.error(f"No WebSocket connection for session: {session_id}")
            return False
            
        websocket = self.connections[session_id]
        
        try:
            # Create DTMF message
            dtmf_message = {
                "type": "dtmf",
                "digit": digit,
                "urgent": True,
                "timestamp": datetime.now().isoformat()
            }
            
            # Send to WebSocket
            await websocket.send(json.dumps(dtmf_message))
            
            # Update session tracking
            session = self.sessions[session_id]
            session["dtmf_sent"] += 1
            
            if "dtmf_actions" not in session:
                session["dtmf_actions"] = []
            
            session["dtmf_actions"].append({
                "digit": digit,
                "timestamp": datetime.now().isoformat(),
                "type": "urgent_output",
                "success": True
            })
            
            logger.info(f"Sent urgent DTMF {digit} to session {session_id}")
            return True
            
        except Exception as e:
            logger.error(f"Error sending DTMF to session {session_id}: {e}")
            
            # Log failed attempt
            session = self.sessions[session_id]
            if "dtmf_actions" not in session:
                session["dtmf_actions"] = []
            
            session["dtmf_actions"].append({
                "digit": digit,
                "timestamp": datetime.now().isoformat(),
                "type": "urgent_output",
                "success": False,
                "error": str(e)
            })
            
            return False
    
    async def _cleanup_session(self, session_id: str):
        """Clean up session resources"""
        
        # Remove connection
        if session_id in self.connections:
            del self.connections[session_id]
            
        # Update session status
        if session_id in self.sessions:
            self.sessions[session_id]["status"] = "disconnected"
            self.sessions[session_id]["disconnected_at"] = datetime.now().isoformat()
            
        # Stop pipeline
        await self.pipeline_manager.stop_session(session_id)
        
        logger.info(f"Cleaned up session: {session_id}")
    
    def get_session_info(self, session_id: str) -> Optional[Dict[str, Any]]:
        """Get session information"""
        
        # Combine WebSocket session info with pipeline info
        ws_info = self.sessions.get(session_id)
        pipeline_info = self.pipeline_manager.get_session_info(session_id)
        
        if not ws_info and not pipeline_info:
            return None
            
        combined_info = {}
        
        if ws_info:
            combined_info.update(ws_info)
            
        if pipeline_info:
            combined_info["pipeline"] = pipeline_info
            
        return combined_info
    
    def list_active_connections(self) -> Dict[str, Any]:
        """List all active WebSocket connections"""
        
        return {
            "total_connections": len(self.connections),
            "active_sessions": len(self.sessions),
            "connections": {
                session_id: {
                    "connected": session_id in self.connections,
                    "session_info": self.get_session_info(session_id)
                }
                for session_id in self.sessions.keys()
            }
        }