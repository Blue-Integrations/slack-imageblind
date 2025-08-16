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
from slack_sdk.socket_mode import SocketModeClient
from slack_sdk.socket_mode.request import SocketModeRequest
from slack_sdk.socket_mode.response import SocketModeResponse
import asyncio
from concurrent.futures import ThreadPoolExecutor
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
    
    async def handle_command(self, event):
        """Handle Slack slash commands"""
        try:
            command = event.get('command', '')
            user_id = event.get('user_id')
            channel_id = event.get('channel_id')
            text = event.get('text', '').strip()
            
            if command == '/status':
                await self.status_command(event)
            elif command == '/history':
                await self.history_command(event)
            elif command == '/guide':
                await self.guide_command(event)
            elif command == '/shutdown':
                await self.shutdown_command(event)
                
        except Exception as e:
            logger.error(f"Error handling command: {e}")
    
    async def status_command(self, event):
        """Check bot status and usage instructions"""
        status_text = """👁️ *BlindBot Status*

I'm here to help blind users understand images!

*How to use*
Type *'tell me context of image'* with an image URL

Or request someone else's image: *'image context of @username'*

*Features*
• Analyzes images using AI
• Sends descriptions privately
• Works with image URLs
• Blind-friendly descriptions
• Tracks user image history

*Status*
✅ Online and ready to help!"""
        
        await self.slack_client.chat_postEphemeral(
            channel=event.get('channel_id'),
            user=event.get('user_id'),
            text=status_text
        )
    
    async def history_command(self, event):
        """View image analysis history for a user"""
        user_id = event.get('user_id')
        channel_id = event.get('channel_id')
        text = event.get('text', '').strip()
        
        # Check if a specific user was mentioned
        target_user_id = user_id  # Default to self
        if text and '<@' in text:
            mentioned_user_match = re.search(r'<@([A-Z0-9]+)>', text)
            if mentioned_user_match:
                target_user_id = mentioned_user_match.group(1)
        
        if target_user_id not in self.user_image_history or not self.user_image_history[target_user_id]:
            await self.slack_client.chat_postEphemeral(
                channel=channel_id,
                user=user_id,
                text="❌ No image analysis history found."
            )
            return
        
        # Get user info
        target_user_info = await self.slack_client.users_info(user=target_user_id)
        target_user_name = target_user_info['user']['real_name'] or target_user_info['user']['name']
        
        # Create history message
        history_text = f"📸 *Image History for {target_user_name}*\n"
        history_text += f"Total images analyzed: {len(self.user_image_history[target_user_id])}\n\n"
        
        # Show last 5 images
        recent_images = self.user_image_history[target_user_id][-5:]
        for i, img_data in enumerate(reversed(recent_images), 1):
            timestamp = time.strftime("%Y-%m-%d %H:M", time.localtime(img_data['timestamp']))
            history_text += f"*Image {i} ({timestamp})*\n"
            history_text += f"Context: {img_data['context'][:100]}...\n\n"
        
        await self.slack_client.chat_postEphemeral(
            channel=channel_id,
            user=user_id,
            text=history_text
        )
    
    async def guide_command(self, event):
        """Show detailed help and usage instructions"""
        guide_text = """🆘 *BlindBot Guide*

Here's how to use the bot for image context analysis:

*📸 Analyze Your Own Images*
*Command*: `tell me context of image`
*Usage*: Type this with an image URL
*Example*: 'tell me context of image https://example.com/image.jpg'

*👥 Get Someone Else's Image Context*
*Command*: `image context of @username`
*Usage*: Get context of the mentioned user's most recent image
*Example*: 'image context of @john'

*📚 View Image History*
*Command*: `/history [@username]`
*Usage*: View your own history or someone else's
*Example*: `/history` or `/history @john`

*ℹ️ Check Bot Status*
*Command*: `/status`
*Usage*: Check if bot is working and see basic info

*💡 Getting Started*
1. **First time**: Post an image URL with 'tell me context of image'
2. **Build history**: The bot will remember your images
3. **Share context**: Others can request your image context
4. **View history**: Use `/history` to see your analyzed images"""
        
        await self.slack_client.chat_postEphemeral(
            channel=event.get('channel_id'),
            user=event.get('user_id'),
            text=guide_text
        )
    
    async def shutdown_command(self, event):
        """Gracefully shutdown the bot (Admin only)"""
        # Check if user is admin (you can implement your own admin check logic)
        user_id = event.get('user_id')
        
        # For now, allow any user to shutdown (you can restrict this)
        await self.slack_client.chat_postEphemeral(
            channel=event.get('channel_id'),
            user=user_id,
            text="🔄 Shutting down bot gracefully..."
        )
        logger.info(f"Shutdown requested by {user_id}")
        # Close the bot gracefully
        sys.exit(0)

class SlackBot:
    def __init__(self):
        self.bot = ImageContextBot()
        self.socket_client = SocketModeClient(
            app_token=SLACK_APP_TOKEN,
            web_client=self.bot.slack_client
        )
        self.executor = ThreadPoolExecutor(max_workers=1)
    
    def handle_socket_mode_request(self, client: SocketModeClient, req: SocketModeRequest):
        """Handle incoming socket mode requests"""
        try:
            if req.type == "events_api":
                # Handle events API
                event = req.payload.get("event", {})
                event_type = req.payload.get("type")
                
                if event_type == "event_callback":
                    if event.get("type") == "message":
                        # Run async handler in event loop
                        asyncio.create_task(self.bot.handle_message(event))
                    elif event.get("type") == "app_mention":
                        # Handle app mentions
                        asyncio.create_task(self.bot.handle_message(event))
                
            elif req.type == "interactive":
                # Handle interactive components
                pass
                
        except Exception as e:
            logger.error(f"Error handling socket mode request: {e}")
        
        # Always respond to socket mode requests
        client.send_socket_mode_response(SocketModeResponse(envelope_id=req.envelope_id))
    
    async def start(self):
        """Start the Slack bot"""
        try:
            # Set up event handlers
            self.socket_client.socket_mode_request_listeners.append(self.handle_socket_mode_request)
            
            # Connect to Slack (run in thread since it's sync)
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(self.executor, self.socket_client.connect)
            logger.info("Slack bot connected successfully!")
            
            # Keep the bot running
            while True:
                await asyncio.sleep(1)
                
        except Exception as e:
            logger.error(f"Error starting Slack bot: {e}")
            # Disconnect in thread
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(self.executor, self.socket_client.disconnect)
        finally:
            # Disconnect in thread
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(self.executor, self.socket_client.disconnect)

async def main():
    """Main function to run the bot"""
    if not SLACK_BOT_TOKEN or not SLACK_APP_TOKEN:
        logger.error("SLACK_BOT_TOKEN and SLACK_APP_TOKEN environment variables must be set!")
        return
    
    try:
        bot = SlackBot()
        await bot.start()
            
    except KeyboardInterrupt:
        logger.info("Keyboard interrupt received, shutting down gracefully...")
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        raise

if __name__ == "__main__":
    asyncio.run(main())
