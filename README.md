# BlindBot - Slack Bot for Image Context

A Slack bot that uses OpenAI's vision capabilities to provide detailed image descriptions for blind users. The bot listens for the phrase "tell me context of image" and analyzes any image URLs, sending the detailed context privately to the user.

## Features

- **Privacy-First**: All image context is sent via direct message, not shared in public channels
- **Multiple Input Methods**: Works with image URLs shared in messages
- **Comprehensive Analysis**: Uses OpenAI's GPT-4 Vision to provide detailed, blind-friendly descriptions
- **Easy to Use**: Simply type "tell me context of image" with an image URL
- **Accessibility Focused**: Descriptions are tailored specifically for blind users
- **Slack Integration**: Built for Slack workspaces with modern Socket Mode

## How It Works

1. User types "tell me context of image" with an image URL in any Slack channel
2. Bot detects the phrase and extracts the image URL from the message
3. The image is downloaded and sent to OpenAI's vision API for analysis
4. The bot generates a comprehensive, blind-friendly description
5. The description is sent privately to the user via direct message
6. A ✅ reaction is added to acknowledge the request was processed

## Setup Instructions

### Prerequisites

- Python 3.8 or higher
- Slack App with Bot Token
- Slack App with Socket Mode enabled
- OpenAI API Key with access to GPT-4o (includes vision capabilities)

### 1. Clone and Install Dependencies

```bash
git clone <your-repo>
cd blindbot-slack
pip install -r requirements.txt
```

### 2. Create Slack App

1. Go to [Slack API Apps](https://api.slack.com/apps)
2. Click "Create New App" → "From scratch"
3. Give your app a name (e.g., "BlindBot") and select your workspace
4. Go to "OAuth & Permissions" in the left sidebar
5. Add the following bot token scopes:
   - `chat:write` - Send messages
   - `channels:history` - Read message history
   - `reactions:write` - Add reactions
   - `users:read` - Read user information
   - `im:write` - Send direct messages
6. Install the app to your workspace
7. Copy the "Bot User OAuth Token" (starts with `xoxb-`)

### 3. Enable Events and Set Up Webhook

1. In your Slack app, go to "Event Subscriptions"
2. Toggle "Enable Events" to On
3. Set the Request URL to your webhook endpoint:
   - **Local development**: `http://localhost:3000/slack/events`
   - **Production**: `https://your-domain.com/slack/events`
4. Subscribe to these bot events:
   - `message.channels` - Listen to messages in public channels
   - `app_mention` - Listen when someone mentions your bot
5. Save changes

### 4. Get Your Signing Secret

1. In your Slack app, go to "Basic Information"
2. Scroll down to "App Credentials"
3. Copy the "Signing Secret"

### 5. Configure Environment Variables

Copy the example config file and fill in your tokens:

```bash
cp config.env.example .env
```

Edit `.env` with your actual tokens:

```env
SLACK_BOT_TOKEN=xoxb-your_actual_bot_token
SLACK_SIGNING_SECRET=your_actual_signing_secret
OPENAI_API_KEY=your_actual_openai_api_key
```

### 6. Invite Bot to Channels

In Slack, invite your bot to channels where you want it to work:
```
/invite @YourBotName
```

### 7. Run the Bot

```bash
# Option 1: Use the webhook server (recommended)
./start_webhook.sh

# Option 2: Run directly
source venv/bin/activate
python bot_webhook.py
```

## Usage

### Basic Usage

1. **With Image URL**: 
   - Type "tell me context of image" followed by an image URL
   - Example: "tell me context of image https://example.com/image.jpg"
   - The bot will download and analyze the image

2. **Request Someone Else's Image Context**:
   - Type "image context of @username" to get context of their last analyzed image
   - Example: "image context of @john"
   - The bot will send you the context via direct message

### Example Commands

```
tell me context of image https://example.com/photo.jpg
Tell me context of image https://example.com/screenshot.png
TELL ME CONTEXT OF IMAGE https://example.com/image.gif
```

The bot is case-insensitive and will respond to any message containing the phrase.

### Bot Commands

- **`/guide`** - Get detailed help and usage instructions
- **`/status`** - Check bot status and get usage instructions
- **`/history [@user]** - View image analysis history for yourself or a specific user

## What the Bot Describes

The bot provides comprehensive descriptions including:

- Objects, people, and scenes visible
- Layout and positioning of elements
- Colors, textures, and visual details
- Any readable text or signs
- Overall mood and atmosphere
- Notable or unusual elements

## Privacy Features

- **Private Responses**: All image context is sent via direct message
- **No Public Sharing**: Context is never posted in public channels
- **User-Only Access**: Only the requesting user receives the description
- **Minimal Logging**: Bot only logs errors, not user content

## Troubleshooting

### Common Issues

1. **Bot not responding**: Check that the bot has proper permissions and is online
2. **No image found**: Ensure you've provided a valid image URL
3. **API errors**: Verify your OpenAI API key is valid and has sufficient credits
4. **Permission denied**: Make sure the bot has permission to send DMs and add reactions

### Logs

The bot logs important events to help with debugging. Check the console output for:
- Connection status
- Error messages
- API call results

## Security Considerations

- Never share your bot token or API keys
- The bot only processes images when explicitly requested
- All API calls are logged for monitoring
- No user data is stored permanently

## Graceful Shutdown

The bot supports graceful shutdown in multiple ways:
- **Signal handling**: Responds to SIGINT (Ctrl+C) and SIGTERM
- **Admin command**: Use `/shutdown` for manual shutdown
- **Clean disconnection**: Properly closes Slack connections
- **Logging**: Records all shutdown events for monitoring

## Webhook Server Details

### What the Webhook Server Provides

- **`/slack/events`** - Main webhook endpoint for Slack events
- **`/`** - Setup instructions and status page
- **`/health`** - Health check endpoint
- **Port 3000** - Default webhook server port (configurable)

### Required Bot Token Scopes

- `chat:write` - Send messages to channels and DMs
- `channels:history` - Read message history in public channels
- `reactions:write` - Add reactions to messages
- `users:read` - Read user information for mentions
- `im:write` - Send direct messages to users

### Event Subscriptions

The bot uses webhooks to receive real-time events from Slack. You need to:

1. **Enable Events** in your Slack app
2. **Set Request URL** to your webhook endpoint
3. **Subscribe to events**: `message.channels`, `app_mention`

### Webhook Benefits

- **Real-time event processing**
- **Standard HTTP webhook protocol**
- **Easy to deploy and scale**
- **Built-in health monitoring**
- **Setup instructions included**

## Contributing

Feel free to submit issues and enhancement requests!

## License

This project is open source and available under the MIT License.
