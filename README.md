# Twilio + Pipecat Voice AI Integration

A complete real-time voice calling system that initiates outbound Twilio calls and connects them to Pipecat AI pipelines for intelligent voice conversations.

## Features

- **Outbound Calling**: Programmatically initiate calls to any phone number
- **Real-time AI Conversation**: AI-powered voice interactions using state-of-the-art models
- **Voice Processing Pipeline**: STT → LLM → TTS with Pipecat framework
- **WebSocket Streaming**: Real-time bidirectional audio via Twilio Media Streams
- **Call Management**: Comprehensive call state tracking and error handling
- **Multiple AI Services**: Support for OpenAI, Deepgram, Cartesia, ElevenLabs
- **Monitoring & Analytics**: Call metrics, error logging, and recovery mechanisms

## Architecture

```
Phone Call → Twilio API → TwiML → WebSocket → Pipecat Pipeline → AI Services
                                     ↓
                              [STT] → [LLM] → [TTS] → Audio Response
```

## Prerequisites

- Python 3.10+ (recommended 3.11-3.12)
- Twilio account with phone number
- API keys for AI services (OpenAI, Deepgram, Cartesia/ElevenLabs)
- Public URL for webhooks (ngrok, domain, etc.)

## Installation

1. **Clone and navigate to the project directory:**
   ```bash
   cd voice
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Set up environment variables:**
   ```bash
   cp .env.template .env
   # Edit .env with your API keys and configuration
   ```

## Configuration

### Required Environment Variables

```env
# Twilio Configuration
TWILIO_ACCOUNT_SID=your_twilio_account_sid_here
TWILIO_AUTH_TOKEN=your_twilio_auth_token_here
TWILIO_PHONE_NUMBER=+1234567890

# OpenAI Configuration
OPENAI_API_KEY=your_openai_api_key_here

# Deepgram Configuration (Speech-to-Text)
DEEPGRAM_API_KEY=your_deepgram_api_key_here

# Text-to-Speech (choose one)
CARTESIA_API_KEY=your_cartesia_api_key_here
# OR
ELEVENLABS_API_KEY=your_elevenlabs_api_key_here

# Server Configuration
WEBSOCKET_URL=wss://your-domain.com/media-stream
```

### Service Setup

1. **Twilio Setup:**
   - Get account SID and auth token from [Twilio Console](https://console.twilio.com)
   - Purchase a phone number
   - Set up webhooks pointing to your server

2. **AI Services:**
   - **OpenAI**: Get API key from [OpenAI Platform](https://platform.openai.com)
   - **Deepgram**: Get API key from [Deepgram Console](https://console.deepgram.com)
   - **Cartesia**: Get API key from [Cartesia](https://cartesia.ai) (recommended)
   - **ElevenLabs**: Alternative TTS from [ElevenLabs](https://elevenlabs.io)

3. **Public URL:**
   - Use ngrok for development: `ngrok http 8000`
   - Set `WEBSOCKET_URL` to your public WebSocket endpoint

### Turn Detection & Conversation Tuning

Control how long the AI waits before responding using Voice Activity Detection (VAD) timing parameters:

```env
# Voice Activity Detection (VAD) Configuration - SileroVADAnalyzer with VADParams
VAD_CONFIDENCE=0.7       # Voice detection confidence threshold (0.1-1.0)
VAD_START_SECS=0.2       # Delay before starting voice detection (0.0-2.0 seconds)
VAD_STOP_SECS=1.5        # How long to wait in silence before responding (KEY PARAMETER!)  
VAD_MIN_VOLUME=0.6       # Minimum volume threshold for voice detection (0.0-1.0)
```

**Key Parameter: `VAD_STOP_SECS`** (replaces VAD_SILENCE_TIMEOUT_SECONDS)
- **0.5-0.8s**: Quick responses (may interrupt natural pauses)
- **1.5s** (default): Natural conversation flow - **IMPROVED from 0.8s default**
- **2.0-2.5s**: Thoughtful responses (formal conversations)
- **3.0s+**: Interview-style with longer thinking time

**Conversation Style Presets:**
```env
# Quick Response Style
VAD_STOP_SECS=0.5

# Natural Conversation (Default - IMPROVED!)
VAD_STOP_SECS=1.5

# Formal/Interview Style  
VAD_STOP_SECS=2.5

# Deep Thinking Style
VAD_STOP_SECS=3.0
```

**Other Parameters:**
- `VAD_CONFIDENCE`: Voice detection sensitivity (0.7 = balanced, 0.8+ = more sensitive)
- `VAD_START_SECS`: Prevents false starts from noise (0.2s recommended)  
- `VAD_MIN_VOLUME`: Filters out quiet background sounds (0.6 recommended)

**Tip**: Start with defaults, then adjust `VAD_STOP_SECS` based on your conversation style preference.

## Usage

### Start the Server

```bash
python main.py
```

The server will start on `http://localhost:8000` with automatic API documentation at `/docs`.

### Make a Call

**Via API:**
```bash
curl -X POST "http://localhost:8000/make_call" \
     -H "Content-Type: application/json" \
     -d '{
       "phone_number": "+1234567890",
       "message": "Hello, this is an AI assistant calling"
     }'
```

**Response:**
```json
{
  "call_sid": "CA1234567890abcdef",
  "status": "initiated",
  "message": "Call initiated to +1234567890"
}
```

### Monitor Calls

**List all calls:**
```bash
curl "http://localhost:8000/calls"
```

**Get call details:**
```bash
curl "http://localhost:8000/calls/CA1234567890abcdef"
```

**View system stats:**
```bash
curl "http://localhost:8000/"
```

## API Endpoints

### Core Operations

- `POST /make_call` - Initiate outbound call
- `GET /calls` - List calls (with optional status filter)
- `GET /calls/{call_sid}` - Get specific call details
- `DELETE /calls/{call_sid}` - End active call
- `POST /calls/{call_sid}/recover` - Attempt call recovery

### Monitoring & Management

- `GET /` - Health check and system stats
- `GET /errors` - List recent errors
- `POST /webhook/status` - Twilio status webhooks (internal)
- `WebSocket /media-stream` - Media stream handler (internal)

### Error Handling

The system includes comprehensive error handling:

- **Call State Management**: Tracks call lifecycle with detailed status
- **Error Logging**: Categorized error tracking with metadata
- **Recovery Mechanisms**: Automatic and manual call recovery
- **Monitoring**: Real-time metrics and alerting capabilities

## Development

### Project Structure

```
voice/
├── main.py              # FastAPI application & call handling
├── voice_pipeline.py    # Pipecat integration & AI services
├── call_manager.py      # Call state management & error handling
├── config.py           # Configuration management
├── requirements.txt    # Python dependencies
├── .env.template      # Environment template
└── README.md          # Documentation
```

### Key Components

1. **Call Initiation** (`main.py`): Handles outbound call creation via Twilio API
2. **Voice Pipeline** (`voice_pipeline.py`): Manages Pipecat AI processing chain
3. **Call Manager** (`call_manager.py`): Comprehensive state tracking and error handling
4. **Configuration** (`config.py`): Environment variable management with validation

### Testing

1. **Start the server:**
   ```bash
   python main.py
   ```

2. **Test with ngrok:**
   ```bash
   ngrok http 8000
   # Update WEBSOCKET_URL in .env with ngrok URL
   ```

3. **Make test call:**
   ```bash
   curl -X POST "http://localhost:8000/make_call" \
        -H "Content-Type: application/json" \
        -d '{"phone_number": "+1234567890"}'
   ```

## Troubleshooting

### Common Issues

1. **WebSocket Connection Failed:**
   - Verify `WEBSOCKET_URL` is publicly accessible
   - Check ngrok or server firewall settings
   - Ensure TwiML endpoint returns correct WebSocket URL

2. **AI Service Errors:**
   - Verify API keys are correct and have sufficient credits
   - Check service status pages (OpenAI, Deepgram, etc.)
   - Review error logs at `/errors` endpoint

3. **Call Drops Immediately:**
   - Check Twilio phone number configuration
   - Verify webhook URLs are accessible
   - Review call logs in Twilio Console

4. **Audio Quality Issues:**
   - Ensure stable internet connection
   - Check audio format compatibility (g711_ulaw)
   - Verify TTS service configuration

### Logs and Monitoring

**View server logs:**
```bash
tail -f /var/log/voice-ai.log  # or wherever logs are configured
```

**Check call metrics:**
```bash
curl "http://localhost:8000/" | jq '.stats'
```

**Review recent errors:**
```bash
curl "http://localhost:8000/errors?limit=10"
```

## Production Deployment

### Security Considerations

- Use HTTPS/WSS for all endpoints
- Implement authentication for API endpoints
- Set up proper logging and monitoring
- Use environment-specific configuration
- Implement rate limiting
- Secure API keys in production key management

### Scaling Considerations

- Use Redis for call state persistence
- Implement database for call history
- Set up load balancing for multiple instances
- Monitor resource usage and costs
- Implement circuit breakers for AI services
- Add call queueing for high volume

## License

MIT License - see LICENSE file for details.

## Support

For issues and questions:
1. Check the troubleshooting section above
2. Review error logs at `/errors` endpoint
3. Check Twilio Console for call logs
4. Verify all API keys and configuration