"""
Call State Management and Error Handling
Enhanced call tracking, error recovery, and state management.
"""

import asyncio
import logging
from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, Optional, Any, List
from dataclasses import dataclass, asdict
import json

from twilio.rest import Client
from twilio.base.exceptions import TwilioException

from config import Settings

logger = logging.getLogger(__name__)


class CallStatus(Enum):
    """Call status enumeration."""
    INITIATED = "initiated"
    RINGING = "ringing"
    CONNECTED = "connected"
    STREAMING = "streaming"
    COMPLETED = "completed"
    FAILED = "failed"
    BUSY = "busy"
    NO_ANSWER = "no-answer"
    CANCELED = "canceled"


class ErrorType(Enum):
    """Error type enumeration."""
    TWILIO_API = "twilio_api"
    WEBSOCKET = "websocket"
    PIPELINE = "pipeline"
    AI_SERVICE = "ai_service"
    NETWORK = "network"
    TIMEOUT = "timeout"
    CONFIGURATION = "configuration"


@dataclass
class CallRecord:
    """Call record data structure."""
    call_sid: str
    phone_number: str
    status: CallStatus
    created_at: datetime
    updated_at: datetime
    stream_sid: Optional[str] = None
    ended_at: Optional[datetime] = None
    duration_seconds: Optional[int] = None
    error_count: int = 0
    last_error: Optional[str] = None
    metadata: Dict[str, Any] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        data = asdict(self)
        # Convert datetime objects to ISO strings
        data["created_at"] = self.created_at.isoformat()
        data["updated_at"] = self.updated_at.isoformat()
        if self.ended_at:
            data["ended_at"] = self.ended_at.isoformat()
        # Convert enum to string
        data["status"] = self.status.value
        return data


@dataclass
class ErrorRecord:
    """Error record data structure."""
    error_id: str
    call_sid: str
    error_type: ErrorType
    message: str
    timestamp: datetime
    stack_trace: Optional[str] = None
    metadata: Dict[str, Any] = None
    resolved: bool = False
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        data = asdict(self)
        data["timestamp"] = self.timestamp.isoformat()
        data["error_type"] = self.error_type.value
        return data


class CallManager:
    """
    Manages call state, error handling, and recovery operations.
    """
    
    def __init__(self, config: Settings):
        """
        Initialize the call manager.
        
        Args:
            config: Application settings
        """
        self.config = config
        self.twilio_client = Client(config.twilio_account_sid, config.twilio_auth_token)
        
        # In-memory storage (in production, use Redis or database)
        self.active_calls: Dict[str, CallRecord] = {}
        self.error_log: Dict[str, ErrorRecord] = {}
        
        # Cleanup task
        self._cleanup_task: Optional[asyncio.Task] = None
        
    async def start_cleanup_task(self):
        """Start background cleanup task."""
        if not self._cleanup_task:
            self._cleanup_task = asyncio.create_task(self._cleanup_loop())
            logger.info("Call manager cleanup task started")
    
    async def stop_cleanup_task(self):
        """Stop background cleanup task."""
        if self._cleanup_task:
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass
            self._cleanup_task = None
            logger.info("Call manager cleanup task stopped")
    
    def create_call_record(self, call_sid: str, phone_number: str, metadata: Optional[Dict] = None) -> CallRecord:
        """
        Create a new call record.
        
        Args:
            call_sid: Twilio call SID
            phone_number: Phone number being called
            metadata: Optional metadata
            
        Returns:
            CallRecord instance
        """
        now = datetime.now()
        record = CallRecord(
            call_sid=call_sid,
            phone_number=phone_number,
            status=CallStatus.INITIATED,
            created_at=now,
            updated_at=now,
            metadata=metadata or {}
        )
        
        self.active_calls[call_sid] = record
        logger.info(f"Created call record for {call_sid}")
        
        return record
    
    def update_call_status(self, call_sid: str, status: CallStatus, metadata: Optional[Dict] = None):
        """
        Update call status.
        
        Args:
            call_sid: Twilio call SID
            status: New status
            metadata: Optional metadata to merge
        """
        if call_sid not in self.active_calls:
            logger.warning(f"Call {call_sid} not found in active calls")
            return
            
        record = self.active_calls[call_sid]
        record.status = status
        record.updated_at = datetime.now()
        
        if metadata:
            record.metadata.update(metadata)
            
        if status in [CallStatus.COMPLETED, CallStatus.FAILED, CallStatus.CANCELED]:
            record.ended_at = datetime.now()
            if record.created_at:
                duration = record.ended_at - record.created_at
                record.duration_seconds = int(duration.total_seconds())
                
        logger.info(f"Updated call {call_sid} status to {status.value}")
    
    def set_stream_sid(self, call_sid: str, stream_sid: str):
        """
        Set stream SID for a call.
        
        Args:
            call_sid: Twilio call SID
            stream_sid: Twilio stream SID
        """
        if call_sid in self.active_calls:
            self.active_calls[call_sid].stream_sid = stream_sid
            logger.info(f"Set stream SID {stream_sid} for call {call_sid}")
    
    def log_error(self, call_sid: str, error_type: ErrorType, message: str, 
                  stack_trace: Optional[str] = None, metadata: Optional[Dict] = None) -> str:
        """
        Log an error for a call.
        
        Args:
            call_sid: Twilio call SID
            error_type: Type of error
            message: Error message
            stack_trace: Optional stack trace
            metadata: Optional metadata
            
        Returns:
            Error ID
        """
        error_id = f"err_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{len(self.error_log)}"
        
        error_record = ErrorRecord(
            error_id=error_id,
            call_sid=call_sid,
            error_type=error_type,
            message=message,
            timestamp=datetime.now(),
            stack_trace=stack_trace,
            metadata=metadata or {}
        )
        
        self.error_log[error_id] = error_record
        
        # Update call record error count
        if call_sid in self.active_calls:
            call_record = self.active_calls[call_sid]
            call_record.error_count += 1
            call_record.last_error = message
            call_record.updated_at = datetime.now()
            
        logger.error(f"Logged error {error_id} for call {call_sid}: {message}")
        
        return error_id
    
    async def handle_twilio_webhook(self, call_sid: str, webhook_data: Dict[str, Any]):
        """
        Handle Twilio status webhooks.
        
        Args:
            call_sid: Twilio call SID
            webhook_data: Webhook payload data
        """
        try:
            twilio_status = webhook_data.get("CallStatus", "").lower()
            
            # Map Twilio status to our enum
            status_mapping = {
                "queued": CallStatus.INITIATED,
                "ringing": CallStatus.RINGING,
                "in-progress": CallStatus.CONNECTED,
                "completed": CallStatus.COMPLETED,
                "busy": CallStatus.BUSY,
                "no-answer": CallStatus.NO_ANSWER,
                "canceled": CallStatus.CANCELED,
                "failed": CallStatus.FAILED
            }
            
            if twilio_status in status_mapping:
                self.update_call_status(
                    call_sid, 
                    status_mapping[twilio_status], 
                    {"twilio_webhook": webhook_data}
                )
                
            # Log any errors
            if twilio_status == "failed":
                error_message = webhook_data.get("ErrorMessage", "Unknown Twilio error")
                self.log_error(
                    call_sid, 
                    ErrorType.TWILIO_API, 
                    error_message,
                    metadata=webhook_data
                )
                
        except Exception as e:
            logger.error(f"Error handling Twilio webhook: {str(e)}")
            self.log_error(call_sid, ErrorType.TWILIO_API, f"Webhook processing error: {str(e)}")
    
    async def recover_call(self, call_sid: str) -> bool:
        """
        Attempt to recover a failed call.
        
        Args:
            call_sid: Twilio call SID
            
        Returns:
            True if recovery was attempted, False if not possible
        """
        try:
            if call_sid not in self.active_calls:
                return False
                
            call_record = self.active_calls[call_sid]
            
            # Only attempt recovery for certain statuses
            if call_record.status not in [CallStatus.FAILED, CallStatus.STREAMING]:
                return False
                
            # Get current Twilio call status
            twilio_call = self.twilio_client.calls(call_sid).fetch()
            
            if twilio_call.status.lower() == "in-progress":
                # Call is still active, update our status
                self.update_call_status(call_sid, CallStatus.CONNECTED)
                logger.info(f"Recovered call {call_sid} - still in progress")
                return True
            else:
                # Call ended, update status
                final_status = CallStatus.COMPLETED if twilio_call.status.lower() == "completed" else CallStatus.FAILED
                self.update_call_status(call_sid, final_status)
                logger.info(f"Call {call_sid} recovery found status: {twilio_call.status}")
                return True
                
        except TwilioException as e:
            logger.error(f"Twilio error during recovery for call {call_sid}: {str(e)}")
            self.log_error(call_sid, ErrorType.TWILIO_API, f"Recovery failed: {str(e)}")
            return False
            
        except Exception as e:
            logger.error(f"Error during call recovery for {call_sid}: {str(e)}")
            self.log_error(call_sid, ErrorType.NETWORK, f"Recovery error: {str(e)}")
            return False
    
    def get_call_stats(self) -> Dict[str, Any]:
        """Get call statistics."""
        now = datetime.now()
        
        # Calculate stats
        total_calls = len(self.active_calls)
        active_count = len([c for c in self.active_calls.values() 
                           if c.status not in [CallStatus.COMPLETED, CallStatus.FAILED, CallStatus.CANCELED]])
        
        completed_calls = [c for c in self.active_calls.values() if c.status == CallStatus.COMPLETED]
        avg_duration = 0
        if completed_calls:
            durations = [c.duration_seconds for c in completed_calls if c.duration_seconds]
            avg_duration = sum(durations) / len(durations) if durations else 0
            
        error_count = len(self.error_log)
        
        # Recent errors (last hour)
        hour_ago = now - timedelta(hours=1)
        recent_errors = len([e for e in self.error_log.values() if e.timestamp > hour_ago])
        
        return {
            "total_calls": total_calls,
            "active_calls": active_count,
            "completed_calls": len(completed_calls),
            "failed_calls": len([c for c in self.active_calls.values() if c.status == CallStatus.FAILED]),
            "average_duration_seconds": round(avg_duration, 2),
            "total_errors": error_count,
            "recent_errors_1h": recent_errors,
            "uptime_hours": (now - datetime.now().replace(microsecond=0)).total_seconds() / 3600
        }
    
    def get_call_record(self, call_sid: str) -> Optional[CallRecord]:
        """Get call record by SID."""
        return self.active_calls.get(call_sid)
    
    def list_calls(self, status: Optional[CallStatus] = None, limit: int = 100) -> List[CallRecord]:
        """List calls with optional status filter."""
        calls = list(self.active_calls.values())
        
        if status:
            calls = [c for c in calls if c.status == status]
            
        # Sort by created_at descending
        calls.sort(key=lambda x: x.created_at, reverse=True)
        
        return calls[:limit]
    
    def list_errors(self, call_sid: Optional[str] = None, limit: int = 100) -> List[ErrorRecord]:
        """List errors with optional call SID filter."""
        errors = list(self.error_log.values())
        
        if call_sid:
            errors = [e for e in errors if e.call_sid == call_sid]
            
        # Sort by timestamp descending
        errors.sort(key=lambda x: x.timestamp, reverse=True)
        
        return errors[:limit]
    
    async def _cleanup_loop(self):
        """Background cleanup task."""
        while True:
            try:
                await asyncio.sleep(300)  # Run every 5 minutes
                await self._cleanup_old_records()
                
            except asyncio.CancelledError:
                break
                
            except Exception as e:
                logger.error(f"Error in cleanup loop: {str(e)}")
    
    async def _cleanup_old_records(self):
        """Clean up old call records and error logs."""
        now = datetime.now()
        cutoff_time = now - timedelta(hours=24)  # Keep records for 24 hours
        
        # Clean up old calls
        old_calls = [
            call_sid for call_sid, record in self.active_calls.items()
            if record.updated_at < cutoff_time and record.status in [
                CallStatus.COMPLETED, CallStatus.FAILED, CallStatus.CANCELED
            ]
        ]
        
        for call_sid in old_calls:
            del self.active_calls[call_sid]
            
        # Clean up old errors
        old_errors = [
            error_id for error_id, record in self.error_log.items()
            if record.timestamp < cutoff_time
        ]
        
        for error_id in old_errors:
            del self.error_log[error_id]
            
        if old_calls or old_errors:
            logger.info(f"Cleaned up {len(old_calls)} old calls and {len(old_errors)} old errors")
    
    async def shutdown(self):
        """Shutdown call manager."""
        await self.stop_cleanup_task()
        logger.info("Call manager shut down")