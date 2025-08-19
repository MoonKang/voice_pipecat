# IVR Automation Server

AI-powered IVR navigation system using Flask, Pipecat, and advanced decision engine for automated phone menu selection with DTMF output.

## 🚀 Features

- **Automated IVR Navigation**: AI-powered analysis of phone menu options
- **Real-time Audio Processing**: Pipecat pipeline for speech-to-text and audio handling
- **Intelligent Option Selection**: Advanced AI decision engine with rule-based fallbacks
- **DTMF Output**: `OutputDTMFUrgentFrame` for immediate tone generation
- **Flask REST API**: HTTP endpoints for call management and monitoring
- **WebSocket Integration**: Real-time communication with telephony providers
- **Comprehensive Logging**: Detailed logging for debugging and monitoring
- **Session Management**: Track and manage multiple concurrent IVR sessions

## 🏗️ Architecture

```
Phone Call → Telephony Provider (Twilio) → Flask Webhooks → WebSocket
                                                              ↓
Audio Stream ← DTMF Output ← AI Decision ← Voice Analysis ← Pipecat Pipeline
```

### Core Components

1. **Flask Server** (`app.py`): HTTP API and webhook endpoints
2. **Pipecat Pipeline** (`pipecat_pipeline.py`): Real-time audio processing
3. **AI Decision Engine** (`ai_decision_engine.py`): Intelligent option selection
4. **WebSocket Handler** (`websocket_handler.py`): Real-time communication
5. **Main Server** (`main.py`): Orchestrates all components

## 📋 Prerequisites

- Python 3.10+
- Twilio account with phone number
- OpenAI API key
- Deepgram API key

## 🛠️ Installation

1. **Clone the repository**:
   ```bash
   git clone <repository-url>
   cd ivr-automation-server
   ```

2. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment variables**:
   ```bash
   cp .env.example .env
   # Edit .env with your API keys and configuration
   ```

4. **Required Environment Variables**:
   ```env
   # Twilio Configuration
   TWILIO_ACCOUNT_SID=your_twilio_account_sid
   TWILIO_AUTH_TOKEN=your_twilio_auth_token
   TWILIO_PHONE_NUMBER=+1234567890

   # AI Services
   OPENAI_API_KEY=your_openai_api_key
   DEEPGRAM_API_KEY=your_deepgram_api_key
   OPENAI_MODEL=gpt-4

   # Server Configuration
   HOST=0.0.0.0
   PORT=8000
   DEBUG=false

   # IVR Configuration
   TARGET_PHONE_NUMBER=+1234567890
   IVR_NAVIGATION_GOAL=Speak to customer service
   ```

## 🚀 Usage

### Start the Server

```bash
python main.py
```

The server will start:
- **HTTP API**: `http://localhost:8000`
- **WebSocket**: `ws://localhost:8001`

### Make an Automated Call

```bash
curl -X POST http://localhost:8000/make-call \
  -H "Content-Type: application/json" \
  -d '{
    "phone_number": "+1234567890",
    "goal": "Speak to customer service"
  }'
```

### Monitor Sessions

```bash
# List all sessions
curl http://localhost:8000/sessions

# Get specific session details
curl http://localhost:8000/sessions/{session_id}

# Get WebSocket connection info
curl http://localhost:8000/websocket/info
```

### Manual DTMF Testing

```bash
# Send DTMF tone via HTTP
curl -X POST http://localhost:8000/sessions/{session_id}/dtmf \
  -H "Content-Type: application/json" \
  -d '{"digit": "1"}'

# Send DTMF tone via WebSocket
curl -X POST http://localhost:8000/websocket/{session_id}/dtmf \
  -H "Content-Type: application/json" \
  -d '{"digit": "2"}'
```

## 📡 API Endpoints

### Core Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/` | Health check |
| `POST` | `/make-call` | Initiate automated call |
| `POST` | `/voice` | Twilio voice webhook |
| `GET` | `/sessions` | List all sessions |
| `GET` | `/sessions/{id}` | Get session details |

### WebSocket Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/websocket/info` | WebSocket connection info |
| `POST` | `/websocket/{id}/dtmf` | Send DTMF via WebSocket |

### Webhook Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/voice` | Twilio voice webhook |
| `POST` | `/stream/{id}` | Audio stream setup |

## 🔧 Configuration

### IVR Navigation Goals

The system supports various navigation goals:

```python
goals = [
    "Speak to customer service",
    "Technical support",
    "Billing inquiries", 
    "Account information",
    "Sales department",
    "Human agent"
]
```

### AI Decision Engine

The decision engine uses multiple strategies:

1. **Rule-based matching**: Keyword scoring based on goal type
2. **AI analysis**: OpenAI GPT-4 for complex option evaluation
3. **Fallback logic**: Graceful degradation when AI fails
4. **Confidence scoring**: Reliability metrics for selections

### Pipecat Pipeline

Components in the pipeline:

```python
Pipeline([
    transport.input(),           # WebSocket input
    stt_service,                # Speech-to-text (Deepgram)
    dtmf_aggregator,           # DTMF processing
    user_response_aggregator,   # Message aggregation
    ivr_processor,              # IVR navigation logic
    llm_service,               # AI processing (OpenAI)
    tts_service,               # Text-to-speech (Deepgram)
    llm_response_aggregator,   # Response aggregation
    transport.output()          # WebSocket output
])
```

## 🧪 Testing

Run the test suite:

```bash
python test_ivr.py
```

Tests include:
- AI decision engine validation
- API endpoint functionality
- WebSocket connection testing
- DTMF output verification

### Test Cases

The test suite validates:

1. **IVR Menu Parsing**:
   - Extract options from audio transcriptions
   - Handle various menu formats
   - Parse number words to digits

2. **Decision Logic**:
   - Goal classification accuracy
   - Option selection optimization
   - Fallback mechanism validation

3. **DTMF Integration**:
   - `OutputDTMFUrgentFrame` functionality
   - WebSocket DTMF transmission
   - API endpoint testing

## 📊 Monitoring

### Logging

Logs are written to:
- **Console**: Formatted output with colors
- **File**: `logs/ivr_automation.log` (rotated daily)

Log levels:
- `INFO`: General operation information
- `DEBUG`: Detailed debugging information
- `ERROR`: Error conditions and failures
- `WARNING`: Warning conditions

### Session Tracking

Each session includes:
- Call metadata (SID, phone numbers, timestamps)
- IVR navigation history (menus detected, options selected)
- DTMF actions (sent tones, success/failure)
- AI analysis results (confidence scores, reasoning)
- Pipeline status (connection state, errors)

## 🔒 Security

### Best Practices

1. **Environment Variables**: Store sensitive data in `.env` file
2. **API Key Management**: Rotate keys regularly
3. **Webhook Security**: Validate Twilio webhook signatures
4. **Rate Limiting**: Implement rate limiting for API endpoints
5. **Logging Security**: Never log sensitive information

### Production Deployment

- Use HTTPS for all HTTP endpoints
- Use WSS for WebSocket connections
- Implement authentication for sensitive endpoints
- Monitor for unusual calling patterns
- Set up alerting for failures

## 🚨 Troubleshooting

### Common Issues

1. **Environment Variables Not Set**:
   ```bash
   Missing required environment variables: ['TWILIO_ACCOUNT_SID', ...]
   ```
   Solution: Check `.env` file configuration

2. **WebSocket Connection Failed**:
   ```bash
   WebSocket connection failed: Connection refused
   ```
   Solution: Ensure server is running and ports are available

3. **DTMF Not Sending**:
   ```bash
   Error sending DTMF urgent frame: Transport not ready
   ```
   Solution: Verify WebSocket connection and pipecat pipeline status

4. **AI Decision Failures**:
   ```bash
   AI analysis failed: OpenAI API error
   ```
   Solution: Check OpenAI API key and rate limits

### Debug Mode

Enable debug logging:

```bash
export DEBUG=true
python main.py
```

### Health Checks

Monitor server health:

```bash
# Server status
curl http://localhost:8000/

# WebSocket connections
curl http://localhost:8000/websocket/info

# Active sessions
curl http://localhost:8000/sessions
```

## 🛣️ Roadmap

Future enhancements:

- [ ] Redis/Database session persistence
- [ ] Multiple telephony provider support
- [ ] Advanced retry logic for failed calls
- [ ] Real-time dashboard for monitoring
- [ ] Webhook signature validation
- [ ] Rate limiting and throttling
- [ ] Metrics and analytics
- [ ] Docker containerization
- [ ] Kubernetes deployment manifests

## 🤝 Contributing

1. Fork the repository
2. Create feature branch (`git checkout -b feature/amazing-feature`)
3. Commit changes (`git commit -m 'Add amazing feature'`)
4. Push to branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

## 📄 License

This project is licensed under the MIT License - see the LICENSE file for details.

## 🙏 Acknowledgments

- [Pipecat](https://github.com/pipecat-ai/pipecat) - Real-time conversational AI framework
- [Twilio](https://www.twilio.com/) - Telephony platform
- [OpenAI](https://openai.com/) - AI language models
- [Deepgram](https://deepgram.com/) - Speech recognition and synthesis