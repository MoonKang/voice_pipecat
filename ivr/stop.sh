#!/bin/bash

# IVR Automation Server Stop Script
# Graceful shutdown with cleanup

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
PID_FILE="ivr_server.pid"
LOG_DIR="logs"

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

# Banner
echo -e "${BLUE}"
echo "================================================================"
echo "🛑 IVR Automation Server Shutdown"
echo "================================================================"
echo -e "${NC}"

# Stop server function
stop_server() {
    if [ ! -f "$PID_FILE" ]; then
        warn "PID file not found - server may not be running"
        return 1
    fi
    
    PID=$(cat "$PID_FILE")
    
    if ! ps -p $PID > /dev/null 2>&1; then
        warn "Server not running (stale PID file)"
        rm -f "$PID_FILE"
        return 1
    fi
    
    log "Stopping IVR Automation Server (PID: $PID)..."
    
    # Try graceful shutdown first
    kill -TERM $PID
    
    # Wait for graceful shutdown
    for i in {1..10}; do
        if ! ps -p $PID > /dev/null 2>&1; then
            log "Server stopped gracefully ✅"
            rm -f "$PID_FILE"
            return 0
        fi
        sleep 1
        echo -n "."
    done
    echo
    
    warn "Graceful shutdown failed, forcing termination..."
    kill -KILL $PID
    
    # Wait for force kill
    for i in {1..5}; do
        if ! ps -p $PID > /dev/null 2>&1; then
            log "Server terminated ✅"
            rm -f "$PID_FILE"
            return 0
        fi
        sleep 1
    done
    
    error "Failed to stop server"
    return 1
}

# Cleanup function
cleanup_resources() {
    log "Cleaning up resources..."
    
    # Clean up any remaining processes
    pkill -f "python.*main.py" 2>/dev/null || true
    
    # Clean up temporary files
    rm -f "$PID_FILE" 2>/dev/null || true
    
    log "Cleanup completed ✅"
}

# Show status
show_status() {
    HOST=${HOST:-localhost}
    PORT=${PORT:-8000}
    
    log "Server Status:"
    
    if [ -f "$PID_FILE" ]; then
        PID=$(cat "$PID_FILE")
        if ps -p $PID > /dev/null 2>&1; then
            echo "  Status: Running (PID: $PID)"
        else
            echo "  Status: Not running (stale PID file)"
        fi
    else
        echo "  Status: Stopped"
    fi
    
    # Check port usage
    if command -v lsof &> /dev/null; then
        if lsof -Pi :$PORT -sTCP:LISTEN -t >/dev/null 2>&1; then
            echo "  Port $PORT: In use"
        else
            echo "  Port $PORT: Available"
        fi
        
        WS_PORT=$((PORT + 1))
        if lsof -Pi :$WS_PORT -sTCP:LISTEN -t >/dev/null 2>&1; then
            echo "  Port $WS_PORT: In use"
        else
            echo "  Port $WS_PORT: Available"
        fi
    fi
}

# Main function
main() {
    case "${1:-stop}" in
        stop)
            if stop_server; then
                cleanup_resources
                log "IVR Automation Server stopped successfully! 🛑"
            else
                error "Failed to stop server"
                exit 1
            fi
            ;;
        status)
            show_status
            ;;
        force)
            log "Force stopping all IVR processes..."
            pkill -9 -f "python.*main.py" 2>/dev/null || true
            cleanup_resources
            log "Force stop completed ✅"
            ;;
        --help)
            echo "Usage: $0 [COMMAND]"
            echo "Commands:"
            echo "  stop     Stop the server gracefully (default)"
            echo "  status   Show server status"
            echo "  force    Force stop all processes"
            echo "  --help   Show this help message"
            exit 0
            ;;
        *)
            error "Unknown command: $1"
            echo "Use --help for available commands"
            exit 1
            ;;
    esac
}

# Run main function
main "$@"