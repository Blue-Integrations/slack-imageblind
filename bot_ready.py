import os
import logging
import signal
import sys
import asyncio
import time
import re
import base64
from dotenv import load_dotenv
from slack_sdk.web.async_client import AsyncWebClient
import openai
import aiohttp
from PIL import Image

# Load environment variables from .env file
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Slack configuration
SLACK_BOT_TOKEN = os.getenv('SLACK_BOT_TOKEN')
SLACK_APP_TOKEN = os.getenv('SLACK_APP_TOKEN')

# OpenAI configuration
openai.api_key = os.getenv('OPENAI_API_KEY')

def signal_handler(signum, frame):
    """Handle shutdown signals gracefully"""
    logger.info(f"Received signal {signum}, initiating graceful shutdown...")
    # Exit gracefully
    sys.exit(0)

# Register signal handlers for graceful shutdown
signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)

class ImageContextBot:
    def __init__(self):
        self.slack_client = AsyncWebClient(token=SLACK_BOT_TOKEN)
        self.openai_client = openai.AsyncOpenAI(api_key=os.getenv('OPENAI_API_KEY'))
        # Track user image history
        self.user_image_history = {}  # user_id -> list of image data
    
    async def handle_message(self, event):
        """Handle incoming Slack messages"""
        try:
            # Ignore bot messages and non-message events
            if event.get('type') != 'message' or event.get('bot_id'):
                return
            
            # Ignore message edits and deletions
            if event.get('subtype') in ['message_changed', 'message_deleted']:
                return
            
            user_id = event.get('user')
            channel_id = event.get('channel')
            text = event.get('text', '')
            
            if not user_id or not channel_id or not text:
                return
            
            # Check if the message contains the trigger phrase
            if "tell me context of image" in text.lower():
                await self.handle_image_context_request(event)
            
            # Check for user-specific image context requests
            elif "image context of" in text.lower() and "<@" in text:
                await self.handle_user_image_context_request(event)
                
        except Exception as e:
            logger.error(f"Error handling message: {e}")
    
    async def handle_image_context_request(self, event):
        """Handle requests for image context analysis"""
        try:
            user_id = event.get('user')
            channel_id = event.get('channel')
            text = event.get('text', '')
            
            # Get user info
            user_info = await self.slack_client.users_info(user=user_id)
            user_name = user_info['user']['real_name'] or user_info['user']['name']
            
            # Check if there are any images in the message
            # Slack doesn't have direct file attachments in messages like Discord
            # We'll need to check for image URLs in the text
            image_urls = self.extract_image_urls(text)
            if not image_urls:
                # Send error message to channel
                await self.slack_client.chat_postEphemeral(
                    channel=channel_id,
                    user=user_id,
                    text="I couldn't find any images to analyze. Please provide an image URL along with your request."
                )
                return
            
            # Process the first image URL found
            image_url = image_urls[0]
            context = await self.analyze_image_from_url(image_url)
            
            if context:
                # Store the image context in user's history
                if user_id not in self.user_image_history:
                    self.user_image_history[user_id] = []
                
                # Store image data (limit to last 10 images per user)
                image_data = {
                    'timestamp': time.time(),
                    'context': context,
                    'channel_id': channel_id,
                    'image_url': image_url
                }
                
                self.user_image_history[user_id].append(image_data)
                
                # Keep only last 10 images per user
                if len(self.user_image_history[user_id]) > 10:
                    self.user_image_history[user_id] = self.user_image_history[user_id][-10:]
                
                # Notify the user in the channel that we'll send them a DM
                await self.slack_client.chat_postEphemeral(
                    channel=channel_id,
                    user=user_id,
                    text=f"👁️ **{user_name}**, I'm analyzing the image and will send you the context via direct message!"
                )
                
                # Send the context privately to the user (with character limit)
                context_preview = context[:1500] + "..." if len(context) > 1500 else context
                await self.slack_client.chat_postMessage(
                    channel=user_id,
                    text=f"**Image Context Analysis:**\n\n{context_preview}"
                )
                
                # If context was truncated, send the rest in a follow-up message
                if len(context) > 1500:
                    remaining_context = context[1500:]
                    chunks = [remaining_context[i:i+1500] for i in range(0, len(remaining_context), 1500)]
                    for i, chunk in enumerate(chunks):
                        await self.slack_client.chat_postMessage(
                            channel=user_id,
                            text=f"**Continued... (Part {i+2}):**\n\n{chunk}"
                        )
                
                # Add a reaction to acknowledge the request was processed
                await self.slack_client.reactions_add(
                    channel=channel_id,
                    timestamp=event.get('ts'),
                    name='white_check_mark'
                )
            else:
                # Notify the user in the channel about the error
                await self.slack_client.chat_postEphemeral(
                    channel=channel_id,
                    user=user_id,
                    text=f"❌ **{user_name}**, I encountered an error while analyzing the image. Please try again."
                )
                
        except Exception as e:
            logger.error(f"Error processing image context request: {e}")
            await self.slack_client.chat_postEphemeral(
                channel=event.get('channel'),
                user=event.get('user'),
                text="I encountered an error while processing your request. Please try again later."
            )
    
    async def handle_user_image_context_request(self, event):
        """Handle requests for image context from a specific user's history"""
        try:
            user_id = event.get('user')
            channel_id = event.get('channel')
            text = event.get('text', '')
            
            # Get user info
            user_info = await self.slack_client.users_info(user=user_id)
            user_name = user_info['user']['real_name'] or user_info['user']['name']
            
            # Extract mentioned user
            mentioned_user_match = re.search(r'<@([A-Z0-9]+)>', text)
            if not mentioned_user_match:
                await self.slack_client.chat_postEphemeral(
                    channel=channel_id,
                    user=user_id,
                    text="❌ Please mention a user to get their image context. Example: 'image context of @username'"
                )
                return
            
            mentioned_user_id = mentioned_user_match.group(1)
            
            # Get mentioned user info
            mentioned_user_info = await self.slack_client.users_info(user=mentioned_user_id)
            mentioned_user_name = mentioned_user_info['user']['real_name'] or mentioned_user_info['user']['name']
            
            # Check if we have image history for this user
            if mentioned_user_id not in self.user_image_history or not self.user_image_history[mentioned_user_id]:
                await self.slack_client.chat_postEphemeral(
                    channel=channel_id,
                    user=user_id,
                    text=f"❌ No image analysis history found for {mentioned_user_name}."
                )
                return
            
            # Get the most recent image context
            latest_image = self.user_image_history[mentioned_user_id][-1]
            context = latest_image['context']
            
            # Send context to requester (with character limit)
            context_preview = context[:1500] + "..." if len(context) > 1500 else context
            await self.slack_client.chat_postMessage(
                channel=user_id,
                text=f"**Image Context from {mentioned_user_name}'s recent image:**\n\n{context_preview}"
            )
            
            # If context was truncated, send the rest in a follow-up message
            if len(context) > 1500:
                remaining_context = context[1500:]
                chunks = [remaining_context[i:i+1500] for i in range(0, len(remaining_context), 1500)]
                for i, chunk in enumerate(chunks):
                    await self.slack_client.chat_postMessage(
                        channel=user_id,
                        text=f"**Continued... (Part {i+2}):**\n\n{chunk}"
                    )
            
            # Add a reaction to acknowledge the request was processed
            await self.slack_client.reactions_add(
                channel=channel_id,
                timestamp=event.get('ts'),
                name='white_check_mark'
            )
            
        except Exception as e:
            logger.error(f"Error processing user image context request: {e}")
            await self.slack_client.chat_postEphemeral(
                channel=event.get('channel'),
                user=event.get('user'),
                text=f"❌ **{user_name}**, I encountered an error while processing your request. Please try again."
            )
    
    def extract_image_urls(self, content):
        """Extract image URLs from message content"""
        # Simple regex to find image URLs
        url_pattern = r'https?://[^\s<>"]+\.(?:png|jpg|jpeg|gif|webp|bmp)'
        urls = re.findall(url_pattern, content, re.IGNORECASE)
        return urls
    
    async def analyze_image_from_url(self, image_url):
        """Analyze an image from a URL"""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(image_url) as response:
                    if response.status == 200:
                        image_data = await response.read()
                        return await self.analyze_image_with_openai(image_data)
                    else:
                        logger.error(f"Failed to download image from URL: {response.status}")
                        return None
        except Exception as e:
            logger.error(f"Error downloading image from URL: {e}")
            return None
    
    async def analyze_image_with_openai(self, image_data):
        """Analyze image using OpenAI's vision API"""
        try:
            # Convert image data to base64
            image_base64 = base64.b64encode(image_data).decode('utf-8')
            
            # Create the message for OpenAI
            messages = [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "Provide a concise but detailed description of this image for a blind person. Include:\n- Main objects, people, scenes\n- Layout and positioning\n- Key colors and textures\n- Any readable text\n- Overall mood\n- Notable elements\n\nKeep it under 1500 characters while being descriptive and helpful."
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{image_base64}"
                            }
                        }
                    ]
                }
            ]
            
            # Call OpenAI API
            response = await self.openai_client.chat.completions.create(
                model="gpt-4o",
                messages=messages,
                max_tokens=500,
                temperature=0.7
            )
            
            return response.choices[0].message.content
            
        except Exception as e:
            logger.error(f"Error calling OpenAI API: {e}")
            return None

async def main():
    """Main function to run the bot"""
    if not SLACK_BOT_TOKEN:
        logger.error("SLACK_BOT_TOKEN environment variable must be set!")
        return
    
    try:
        bot = ImageContextBot()
        logger.info("👁️ BlindBot Slack Bot initialized successfully!")
        logger.info("")
        logger.info("📋 SETUP INSTRUCTIONS:")
        logger.info("========================")
        logger.info("")
        logger.info("1. Create a Slack App at https://api.slack.com/apps")
        logger.info("2. Add bot token scopes: chat:write, channels:history, reactions:write, users:read, im:write")
        logger.info("3. Install the app to your workspace")
        logger.info("4. Set up Event Subscriptions:")
        logger.info("   - Enable Events")
        logger.info("   - Subscribe to: message.channels, app_mention")
        logger.info("   - Set Request URL to your webhook endpoint")
        logger.info("")
        logger.info("5. Alternative: Use Socket Mode (requires app-level token)")
        logger.info("   - Generate app-level token in Basic Information")
        logger.info("   - Set SLACK_APP_TOKEN in .env")
        logger.info("")
        logger.info("6. Set SLACK_BOT_TOKEN and OPENAI_API_KEY in .env file")
        logger.info("")
        logger.info("✅ Bot is ready! Once configured, it will:")
        logger.info("   - Listen for 'tell me context of image' messages")
        logger.info("   - Analyze images from URLs")
        logger.info("   - Send descriptions via DM")
        logger.info("   - Track user image history")
        logger.info("")
        logger.info("🔧 For now, the bot is running but not actively listening.")
        logger.info("   Complete the setup above to enable real-time functionality.")
        logger.info("")
        logger.info("Press Ctrl+C to stop the bot")
        
        # Keep the bot running for testing
        while True:
            await asyncio.sleep(1)
            
    except KeyboardInterrupt:
        logger.info("Keyboard interrupt received, shutting down gracefully...")
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        raise

if __name__ == "__main__":
    asyncio.run(main())
