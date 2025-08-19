#!/usr/bin/env python3
"""
Main IVR Automation Server
Complete integration of Flask, WebSocket, Pipecat, and AI decision engine
"""

import asyncio
import os
import signal
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Thread
import websockets
from flask import Flask
from dotenv import load_dotenv
from loguru import logger

# Import our modules
from app import app, Config, active_sessions
from websocket_handler import IVRWebSocketHandler
from pipecat_pipeline import IVRPipelineManager
from ai_decision_engine import IVRDecisionEngine

# Load environment variables
load_dotenv()

class IVRAutomationServer:
    """
    Main server orchestrating Flask HTTP API and WebSocket connections
    for real-time IVR automation with pipecat and AI decision engine
    """
    
    def __init__(self):
        self.config = Config()
        
        # Initialize WebSocket handler
        self.websocket_handler = IVRWebSocketHandler(
            openai_api_key=self.config.OPENAI_API_KEY,
            deepgram_api_key=self.config.DEEPGRAM_API_KEY,
            openai_model=self.config.OPENAI_MODEL
        )
        
        # Initialize decision engine
        self.decision_engine = IVRDecisionEngine(
            openai_api_key=self.config.OPENAI_API_KEY,
            model=self.config.OPENAI_MODEL
        )
        
        # Server components
        self.websocket_server = None
        self.flask_thread = None
        self.running = False
        
        # Setup logging
        self._setup_logging()
        
    def _setup_logging(self):
        """Configure logging for the server"""
        
        # Remove default logger
        logger.remove()
        
        # Add console logger
        logger.add(
            sys.stdout,
            format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
            level="INFO"
        )
        
        # Add file logger
        os.makedirs("logs", exist_ok=True)
        logger.add(
            "logs/ivr_automation.log",
            rotation="100 MB",
            retention="30 days",
            format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
            level="DEBUG"
        )
        
        logger.info("Logging configured")
    
    def _validate_configuration(self):
        """Validate required environment variables"""
        
        required_vars = [
            "TWILIO_ACCOUNT_SID",
            "TWILIO_AUTH_TOKEN", 
            "TWILIO_PHONE_NUMBER",
            "OPENAI_API_KEY",
            "DEEPGRAM_API_KEY"
        ]
        
        missing_vars = []
        for var in required_vars:
            if not getattr(self.config, var, None):
                missing_vars.append(var)
                
        if missing_vars:
            logger.error(f"Missing required environment variables: {missing_vars}")
            logger.info("Please check your .env file and ensure all required variables are set")
            return False
            
        logger.info("Configuration validated successfully")
        return True
    
    async def start_websocket_server(self):
        """Start WebSocket server for real-time communication"""
        
        logger.info(f"Starting WebSocket server on ws://{self.config.HOST}:{self.config.PORT + 1}")
        
        try:
            self.websocket_server = await websockets.serve(
                self.websocket_handler.handle_connection,
                self.config.HOST,
                self.config.PORT + 1,  # Use PORT + 1 for WebSocket
                ping_interval=30,
                ping_timeout=10,
                close_timeout=10
            )
            
            logger.info("WebSocket server started successfully")
            
        except Exception as e:
            logger.error(f"Failed to start WebSocket server: {e}")
            raise
    
    def start_flask_server(self):
        """Start Flask HTTP server in a separate thread"""
        
        logger.info(f"Starting Flask server on http://{self.config.HOST}:{self.config.PORT}")
        
        def run_flask():
            try:
                # Integrate WebSocket handler with Flask app
                app.websocket_handler = self.websocket_handler
                app.decision_engine = self.decision_engine
                
                # Add WebSocket info endpoint
                @app.route('/websocket/info', methods=['GET'])
                def websocket_info():
                    return app.websocket_handler.list_active_connections()
                
                # Add DTMF endpoint for manual testing
                @app.route('/websocket/<session_id>/dtmf', methods=['POST'])
                def websocket_dtmf(session_id):
                    from flask import request, jsonify
                    
                    try:
                        data = request.get_json()
                        digit = data.get('digit')
                        
                        if not digit:
                            return jsonify({"error": "digit required"}), 400
                            
                        # Send DTMF via WebSocket
                        loop = asyncio.new_event_loop()
                        asyncio.set_event_loop(loop)
                        success = loop.run_until_complete(
                            app.websocket_handler.send_dtmf_urgent(session_id, digit)
                        )
                        loop.close()
                        
                        if success:
                            return jsonify({
                                "status": "sent",
                                "digit": digit,
                                "session_id": session_id,
                                "method": "websocket"
                            })
                        else:
                            return jsonify({
                                "error": "Failed to send DTMF",
                                "session_id": session_id
                            }), 500
                            
                    except Exception as e:
                        logger.error(f"Error in websocket DTMF endpoint: {e}")
                        return jsonify({"error": str(e)}), 500
                
                # Run Flask app
                app.run(
                    host=self.config.HOST,
                    port=self.config.PORT,
                    debug=False,  # Don't use debug mode in production
                    threaded=True,
                    use_reloader=False
                )
                
            except Exception as e:
                logger.error(f"Flask server error: {e}")
                
        self.flask_thread = Thread(target=run_flask, daemon=True)
        self.flask_thread.start()
        
        logger.info("Flask server started in background thread")
    
    async def run_server(self):
        """Run the complete server (Flask + WebSocket)"""
        
        self.running = True
        
        try:
            # Start Flask server in background thread
            self.start_flask_server()
            
            # Start WebSocket server
            await self.start_websocket_server()
            
            logger.info("🚀 IVR Automation Server started successfully!")
            logger.info(f"📞 HTTP API: http://{self.config.HOST}:{self.config.PORT}")
            logger.info(f"🔌 WebSocket: ws://{self.config.HOST}:{self.config.PORT + 1}")
            logger.info("🤖 AI-powered IVR navigation ready")
            logger.info("\n" + "="*60)
            logger.info("ENDPOINTS:")
            logger.info(f"POST   http://{self.config.HOST}:{self.config.PORT}/make-call")
            logger.info(f"GET    http://{self.config.HOST}:{self.config.PORT}/sessions")
            logger.info(f"GET    http://{self.config.HOST}:{self.config.PORT}/websocket/info")
            logger.info("="*60)
            
            # Keep server running
            await asyncio.Future()  # Run forever
            
        except KeyboardInterrupt:
            logger.info("Received interrupt signal, shutting down...")
        except Exception as e:
            logger.error(f"Server error: {e}")
            raise
        finally:
            await self.cleanup()
    
    async def cleanup(self):
        """Cleanup server resources"""
        
        logger.info("Shutting down server...")
        
        self.running = False
        
        # Close WebSocket server
        if self.websocket_server:
            self.websocket_server.close()
            await self.websocket_server.wait_closed()
            logger.info("WebSocket server closed")
        
        # Flask server will stop when main thread exits
        logger.info("Server shutdown complete")
    
    def setup_signal_handlers(self):
        """Setup signal handlers for graceful shutdown"""
        
        def signal_handler(signum, frame):
            logger.info(f"Received signal {signum}")
            # Create new event loop for cleanup if needed
            try:
                loop = asyncio.get_event_loop()
            except RuntimeError:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
            
            if loop.is_running():
                # Schedule cleanup
                asyncio.create_task(self.cleanup())
            else:
                # Run cleanup
                loop.run_until_complete(self.cleanup())
            
            sys.exit(0)
        
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)

async def main():
    """Main entry point"""
    
    # Create server instance
    server = IVRAutomationServer()
    
    # Validate configuration
    if not server._validate_configuration():
        sys.exit(1)
    
    # Setup signal handlers
    server.setup_signal_handlers()
    
    # Start server
    try:
        await server.run_server()
    except Exception as e:
        logger.error(f"Failed to start server: {e}")
        sys.exit(1)

if __name__ == "__main__":
    try:
        # Run the server
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Server stopped by user")
    except Exception as e:
        logger.error(f"Server crashed: {e}")
        sys.exit(1)