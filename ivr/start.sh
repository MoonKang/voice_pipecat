#!/bin/bash

# IVR Automation Server Startup Script
# Comprehensive startup with validation and monitoring

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
PYTHON_CMD=${PYTHON_CMD:-python3}
ENV_FILE=${ENV_FILE:-.env}
LOG_DIR="logs"
PID_FILE="ivr_server.pid"

# Banner
echo -e "${BLUE}"
echo "================================================================"
echo "🤖 IVR Automation Server Startup"
echo "================================================================"
echo -e "${NC}"

# Function to log messages
log() {
    echo -e "${GREEN}[$(date +'%Y-%m-%d %H:%M:%S')] $1${NC}"
}

warn() {
    echo -e "${YELLOW}[$(date +'%Y-%m-%d %H:%M:%S')] WARNING: $1${NC}"
}

error() {
    echo -e "${RED}[$(date +'%Y-%m-%d %H:%M:%S')] ERROR: $1${NC}"
}

# Check if already running
check_running() {
    if [ -f "$PID_FILE" ]; then
        PID=$(cat "$PID_FILE")
        if ps -p $PID > /dev/null 2>&1; then
            error "Server is already running with PID $PID"
            echo "Use './stop.sh' to stop the server first"
            exit 1
        else
            warn "Stale PID file found, removing..."
            rm -f "$PID_FILE"
        fi
    fi
}

# Validate Python version
validate_python() {
    log "Checking Python version..."
    
    if ! command -v $PYTHON_CMD &> /dev/null; then
        error "Python not found. Please install Python 3.10+ or set PYTHON_CMD"
        exit 1
    fi
    
    PYTHON_VERSION=$($PYTHON_CMD --version 2>&1 | cut -d' ' -f2)
    MAJOR_VERSION=$(echo $PYTHON_VERSION | cut -d'.' -f1)
    MINOR_VERSION=$(echo $PYTHON_VERSION | cut -d'.' -f2)
    
    if [ "$MAJOR_VERSION" -lt 3 ] || ([ "$MAJOR_VERSION" -eq 3 ] && [ "$MINOR_VERSION" -lt 10 ]); then
        error "Python 3.10+ required. Found: $PYTHON_VERSION"
        exit 1
    fi
    
    log "Python $PYTHON_VERSION detected ✅"
}

# Check dependencies
check_dependencies() {
    log "Checking Python dependencies..."
    
    if [ ! -f "requirements.txt" ]; then
        error "requirements.txt not found"
        exit 1
    fi
    
    # Check if pipecat is installed
    if ! $PYTHON_CMD -c "import pipecat" 2>/dev/null; then
        warn "Installing dependencies..."
        $PYTHON_CMD -m pip install -r requirements.txt
    fi
    
    log "Dependencies verified ✅"
}

# Validate environment configuration
validate_env() {
    log "Validating environment configuration..."
    
    if [ ! -f "$ENV_FILE" ]; then
        error "Environment file '$ENV_FILE' not found"
        echo "Please copy .env.example to .env and configure it"
        exit 1
    fi
    
    # Source environment file
    export $(cat "$ENV_FILE" | grep -v '^#' | xargs)
    
    # Required variables
    REQUIRED_VARS=(
        "TWILIO_ACCOUNT_SID"
        "TWILIO_AUTH_TOKEN"
        "TWILIO_PHONE_NUMBER"
        "OPENAI_API_KEY"
        "DEEPGRAM_API_KEY"
    )
    
    MISSING_VARS=()
    for var in "${REQUIRED_VARS[@]}"; do
        if [ -z "${!var}" ]; then
            MISSING_VARS+=("$var")
        fi
    done
    
    if [ ${#MISSING_VARS[@]} -ne 0 ]; then
        error "Missing required environment variables:"
        printf '%s\n' "${MISSING_VARS[@]}"
        echo "Please configure your $ENV_FILE file"
        exit 1
    fi
    
    log "Environment configuration validated ✅"
}

# Setup directories
setup_directories() {
    log "Setting up directories..."
    
    mkdir -p "$LOG_DIR"
    
    log "Directories ready ✅"
}

# Pre-flight checks
preflight_checks() {
    log "Running pre-flight checks..."
    
    # Check port availability
    HOST=${HOST:-localhost}
    PORT=${PORT:-8000}
    WS_PORT=$((PORT + 1))
    
    if lsof -Pi :$PORT -sTCP:LISTEN -t >/dev/null 2>&1; then
        error "Port $PORT is already in use"
        exit 1
    fi
    
    if lsof -Pi :$WS_PORT -sTCP:LISTEN -t >/dev/null 2>&1; then
        error "WebSocket port $WS_PORT is already in use"
        exit 1
    fi
    
    # Test API connectivity (basic check)
    if command -v curl &> /dev/null; then
        log "Testing external API connectivity..."
        
        if ! curl -s --max-time 5 https://api.openai.com/v1/models >/dev/null 2>&1; then
            warn "Cannot reach OpenAI API (network may be restricted)"
        fi
        
        if ! curl -s --max-time 5 https://api.deepgram.com >/dev/null 2>&1; then
            warn "Cannot reach Deepgram API (network may be restricted)"
        fi
    fi
    
    log "Pre-flight checks completed ✅"
}

# Start server
start_server() {
    log "Starting IVR Automation Server..."
    
    # Start server in background and capture PID
    nohup $PYTHON_CMD main.py > "$LOG_DIR/server.out" 2> "$LOG_DIR/server.err" &
    SERVER_PID=$!
    
    # Save PID
    echo $SERVER_PID > "$PID_FILE"
    
    log "Server started with PID: $SERVER_PID"
    
    # Wait for server to start
    log "Waiting for server initialization..."
    sleep 5
    
    # Check if server is still running
    if ! ps -p $SERVER_PID > /dev/null 2>&1; then
        error "Server failed to start. Check logs:"
        echo "  tail -f $LOG_DIR/server.err"
        rm -f "$PID_FILE"
        exit 1
    fi
    
    HOST=${HOST:-localhost}
    PORT=${PORT:-8000}
    WS_PORT=$((PORT + 1))
    
    log "Server is running successfully! 🚀"
    echo
    echo -e "${BLUE}📞 HTTP API:    http://$HOST:$PORT${NC}"
    echo -e "${BLUE}🔌 WebSocket:   ws://$HOST:$WS_PORT${NC}"
    echo -e "${BLUE}📊 Health:      http://$HOST:$PORT/${NC}"
    echo -e "${BLUE}📋 Sessions:    http://$HOST:$PORT/sessions${NC}"
    echo
    echo "To stop the server: ./stop.sh"
    echo "To view logs: tail -f $LOG_DIR/ivr_automation.log"
    echo "To test: python test_ivr.py"
}

# Health check
health_check() {
    log "Performing health check..."
    
    HOST=${HOST:-localhost}
    PORT=${PORT:-8000}
    
    # Wait a moment for full startup
    sleep 2
    
    if command -v curl &> /dev/null; then
        if curl -s --max-time 10 "http://$HOST:$PORT/" >/dev/null 2>&1; then
            log "Health check passed ✅"
        else
            warn "Health check failed - server may still be starting up"
        fi
    else
        warn "curl not available, skipping health check"
    fi
}

# Cleanup function
cleanup() {
    if [ -f "$PID_FILE" ]; then
        PID=$(cat "$PID_FILE")
        if ps -p $PID > /dev/null 2>&1; then
            log "Stopping server (PID: $PID)..."
            kill $PID
            sleep 2
            if ps -p $PID > /dev/null 2>&1; then
                kill -9 $PID
            fi
        fi
        rm -f "$PID_FILE"
    fi
}

# Trap cleanup on exit
trap cleanup EXIT INT TERM

# Main execution
main() {
    check_running
    validate_python
    check_dependencies
    validate_env
    setup_directories
    preflight_checks
    start_server
    health_check
}

# Parse command line options
while [[ $# -gt 0 ]]; do
    case $1 in
        --env-file)
            ENV_FILE="$2"
            shift 2
            ;;
        --python)
            PYTHON_CMD="$2"
            shift 2
            ;;
        --no-health-check)
            SKIP_HEALTH_CHECK=1
            shift
            ;;
        --help)
            echo "Usage: $0 [OPTIONS]"
            echo "Options:"
            echo "  --env-file FILE     Use specific environment file (default: .env)"
            echo "  --python CMD        Use specific Python command (default: python3)"
            echo "  --no-health-check   Skip health check after startup"
            echo "  --help              Show this help message"
            exit 0
            ;;
        *)
            error "Unknown option: $1"
            exit 1
            ;;
    esac
done

# Run main function
main