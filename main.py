"""
Twilio + Pipecat Voice AI Integration
Main FastAPI application for initiating calls and handling voice streams.
"""

import asyncio
import logging
from typing import Dict, Optional, Any
from datetime import datetime

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import Response
from pydantic import BaseModel
from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse

from config import settings
from voice_pipeline import VoicePipeline
from call_manager import CallManager, CallStatus, ErrorType

# Configure logging
logging.basicConfig(level=getattr(logging, settings.log_level))
logger = logging.getLogger(__name__)

# Initialize FastAPI app
app = FastAPI(title="Twilio + Pipecat Voice AI", version="1.0.0")

# Initialize Twilio client
twilio_client = Client(settings.twilio_account_sid, settings.twilio_auth_token)

# Initialize call manager
call_manager = CallManager(settings)


class CallRequest(BaseModel):
    """Request model for initiating a call."""
    phone_number: str
    message: Optional[str] = None  # Optional initial message


class CallResponse(BaseModel):
    """Response model for call initiation."""
    call_sid: str
    status: str
    message: str


@app.get("/")
async def root():
    """Health check endpoint."""
    stats = call_manager.get_call_stats()
    return {
        "service": "Twilio + Pipecat Voice AI",
        "status": "running",
        "timestamp": datetime.now().isoformat(),
        "stats": stats
    }


@app.post("/make_call", response_model=CallResponse)
async def make_call(request: CallRequest):
    """
    Initiate an outbound call to the specified phone number.
    
    Args:
        request: CallRequest with phone number and optional message
        
    Returns:
        CallResponse with call details
    """
    try:
        logger.info(f"Initiating call to {request.phone_number}")
        
        # Create TwiML URL for this call
        twiml_url = f"http://{settings.host}:{settings.port}/twiml"
        status_callback_url = f"http://{settings.host}:{settings.port}/webhook/status"
        
        # Initiate the call via Twilio
        call = twilio_client.calls.create(
            to=request.phone_number,
            from_=settings.twilio_phone_number,
            url=twiml_url,
            status_callback=status_callback_url,
            status_callback_event=["initiated", "ringing", "answered", "completed"],
            timeout=30,  # Ring for 30 seconds
            record=False  # Don't record calls by default
        )
        
        # Create call record in call manager
        call_manager.create_call_record(
            call_sid=call.sid,
            phone_number=request.phone_number,
            metadata={"initial_message": request.message}
        )
        
        logger.info(f"Call initiated with SID: {call.sid}")
        
        return CallResponse(
            call_sid=call.sid,
            status="initiated",
            message=f"Call initiated to {request.phone_number}"
        )
        
    except Exception as e:
        logger.error(f"Error initiating call: {str(e)}")
        
        # Log error if we have a call SID
        error_msg = f"Failed to initiate call: {str(e)}"
        call_manager.log_error("unknown", ErrorType.TWILIO_API, error_msg)
        
        raise HTTPException(status_code=500, detail=error_msg)


@app.post("/twiml")
async def handle_twiml():
    """
    Handle TwiML request from Twilio when call is answered.
    Returns TwiML that establishes WebSocket connection for Media Streams.
    """
    try:
        logger.info("Generating TwiML for incoming call")
        
        # Create TwiML response
        response = VoiceResponse()
        
        # Add a greeting
        response.say("Hello! I'm an AI assistant. Let me connect you to our voice system.")
        
        # Start media stream to our WebSocket endpoint
        response.start().stream(
            url=settings.websocket_url,
            track="both_tracks"  # Stream both inbound and outbound audio
        )
        
        # Keep the call alive while streaming
        response.say("I'm listening...")
        
        logger.info("TwiML generated successfully")
        
        return Response(content=str(response), media_type="application/xml")
        
    except Exception as e:
        logger.error(f"Error generating TwiML: {str(e)}")
        
        # Fallback TwiML
        response = VoiceResponse()
        response.say("I'm sorry, there was an error connecting to the voice system. Goodbye.")
        response.hangup()
        
        return Response(content=str(response), media_type="application/xml")


@app.websocket("/media-stream")
async def handle_media_stream(websocket: WebSocket):
    """
    Handle Twilio Media Streams WebSocket connection.
    Integrates with Pipecat for AI voice processing.
    """
    await websocket.accept()
    
    call_sid = None
    stream_sid = None
    voice_pipeline = None
    
    try:
        logger.info("WebSocket connection established")
        
        # Initialize voice pipeline
        voice_pipeline = VoicePipeline(websocket, settings)
        
        # Start the pipeline
        await voice_pipeline.start()
        
        # Handle WebSocket messages
        async for message in websocket.iter_text():
            try:
                # Process message through pipeline
                await voice_pipeline.handle_message(message)
                
                # Extract call/stream SIDs from first message
                if not call_sid:
                    import json
                    try:
                        data = json.loads(message)
                        if data.get("event") == "start":
                            call_sid = data.get("start", {}).get("callSid")
                            stream_sid = data.get("start", {}).get("streamSid")
                            
                            if call_sid:
                                call_manager.update_call_status(call_sid, CallStatus.STREAMING)
                                call_manager.set_stream_sid(call_sid, stream_sid)
                                logger.info(f"Media streaming started for call {call_sid}")
                                
                    except (json.JSONDecodeError, KeyError):
                        pass
                        
            except Exception as e:
                error_msg = f"Error processing WebSocket message: {str(e)}"
                logger.error(error_msg)
                
                if call_sid:
                    call_manager.log_error(call_sid, ErrorType.WEBSOCKET, error_msg)
                continue
                
    except WebSocketDisconnect:
        logger.info("WebSocket disconnected")
        if call_sid:
            call_manager.update_call_status(call_sid, CallStatus.COMPLETED)
        
    except Exception as e:
        error_msg = f"Error in WebSocket handler: {str(e)}"
        logger.error(error_msg)
        
        if call_sid:
            call_manager.log_error(call_sid, ErrorType.WEBSOCKET, error_msg)
            call_manager.update_call_status(call_sid, CallStatus.FAILED)
        
    finally:
        # Clean up pipeline
        if voice_pipeline:
            try:
                await voice_pipeline.cleanup()
            except Exception as e:
                error_msg = f"Error cleaning up pipeline: {str(e)}"
                logger.error(error_msg)
                if call_sid:
                    call_manager.log_error(call_sid, ErrorType.PIPELINE, error_msg)
            
        # Update call status if not already set
        if call_sid:
            call_record = call_manager.get_call_record(call_sid)
            if call_record and call_record.status not in [CallStatus.COMPLETED, CallStatus.FAILED]:
                call_manager.update_call_status(call_sid, CallStatus.COMPLETED)


@app.get("/calls")
async def list_calls(status: Optional[str] = None, limit: int = 100):
    """List all active and recent calls."""
    call_status = None
    if status:
        try:
            call_status = CallStatus(status.lower().replace("-", "_"))
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid status: {status}")
    
    calls = call_manager.list_calls(status=call_status, limit=limit)
    return {
        "calls": [call.to_dict() for call in calls],
        "total": len(calls)
    }


@app.get("/calls/{call_sid}")
async def get_call(call_sid: str):
    """Get details for a specific call."""
    call_record = call_manager.get_call_record(call_sid)
    if not call_record:
        raise HTTPException(status_code=404, detail="Call not found")
    
    return call_record.to_dict()


@app.delete("/calls/{call_sid}")
async def end_call(call_sid: str):
    """End an active call."""
    try:
        call_record = call_manager.get_call_record(call_sid)
        if not call_record:
            raise HTTPException(status_code=404, detail="Call not found")
            
        # End the call via Twilio
        call = twilio_client.calls(call_sid).update(status="completed")
        
        # Update call manager
        call_manager.update_call_status(call_sid, CallStatus.COMPLETED)
        
        return {"message": f"Call {call_sid} ended successfully"}
        
    except Exception as e:
        error_msg = f"Failed to end call: {str(e)}"
        logger.error(f"Error ending call {call_sid}: {str(e)}")
        call_manager.log_error(call_sid, ErrorType.TWILIO_API, error_msg)
        raise HTTPException(status_code=500, detail=error_msg)


@app.post("/webhook/status")
async def handle_status_webhook(request: Request):
    """Handle Twilio status webhooks."""
    try:
        form_data = await request.form()
        webhook_data = dict(form_data)
        call_sid = webhook_data.get("CallSid")
        
        if call_sid:
            await call_manager.handle_twilio_webhook(call_sid, webhook_data)
            
        return {"status": "ok"}
        
    except Exception as e:
        logger.error(f"Error handling status webhook: {str(e)}")
        return {"status": "error", "message": str(e)}


@app.get("/errors")
async def list_errors(call_sid: Optional[str] = None, limit: int = 100):
    """List recent errors."""
    errors = call_manager.list_errors(call_sid=call_sid, limit=limit)
    return {
        "errors": [error.to_dict() for error in errors],
        "total": len(errors)
    }


@app.post("/calls/{call_sid}/recover")
async def recover_call(call_sid: str):
    """Attempt to recover a failed call."""
    try:
        success = await call_manager.recover_call(call_sid)
        return {
            "call_sid": call_sid,
            "recovery_attempted": success,
            "message": "Recovery attempted" if success else "Recovery not possible"
        }
        
    except Exception as e:
        error_msg = f"Error during call recovery: {str(e)}"
        logger.error(error_msg)
        call_manager.log_error(call_sid, ErrorType.NETWORK, error_msg)
        raise HTTPException(status_code=500, detail=error_msg)


@app.on_event("startup")
async def startup_event():
    """Initialize services on startup."""
    logger.info("Starting up Twilio + Pipecat Voice AI service")
    await call_manager.start_cleanup_task()


@app.on_event("shutdown")
async def shutdown_event():
    """Clean up resources on shutdown."""
    logger.info("Shutting down Twilio + Pipecat Voice AI service")
    await call_manager.shutdown()


if __name__ == "__main__":
    import uvicorn
    
    logger.info(f"Starting Twilio + Pipecat Voice AI server on {settings.host}:{settings.port}")
    
    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
        log_level=settings.log_level.lower()
    )