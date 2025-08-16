#!/bin/bash

# BlindBot Slack Webhook Server Startup Script

echo "🚀 Starting BlindBot Slack Webhook Server..."

# Check if .env file exists
if [ ! -f ".env" ]; then
    echo "❌ Error: .env file not found!"
    echo "Please copy config.env.example to .env and configure your tokens:"
    echo "cp config.env.example .env"
    echo "nano .env"
    exit 1
fi

# Check if Python is installed
if ! command -v python3 &> /dev/null; then
    echo "❌ Error: Python 3 is not installed!"
    exit 1
fi

# Check if virtual environment exists
if [ ! -d "venv" ]; then
    echo "📦 Creating virtual environment..."
    python3 -m venv venv
fi

# Activate virtual environment
echo "🔧 Activating virtual environment..."
source venv/bin/activate

# Install/update requirements
echo "📚 Installing/updating requirements..."
pip install -r requirements.txt

# Start the webhook server
echo "🌐 Starting webhook server on port 3000..."
echo "📖 Setup info: http://localhost:3000/"
echo "🔗 Webhook URL: http://localhost:3000/slack/events"
echo "💚 Health check: http://localhost:3000/health"
echo ""
echo "Press Ctrl+C to stop the server"

python3 bot_webhook.py
