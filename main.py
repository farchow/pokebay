import asyncio
import logging
import os
import uuid
import json
import aiohttp
import base64
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from typing import Dict, List, Optional, Any
import sqlite3

from thefuzz import process

import interactions
from interactions import (
    Client,
    listen,
    slash_command,
    slash_option,
    SlashContext,
    OptionType,
    Embed,
    BrandColors,
    SlashCommandChoice,
    Button,
    ButtonStyle,
    ActionRow,
    ComponentContext,
    Modal,
    ShortText,
    ParagraphText,
    Intents,
    AutocompleteContext,
    global_autocomplete
)
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("NEW_DISCORD_BOT_TOKEN")
EBAY_APP_ID = os.getenv("EBAY_APP_ID")  # You'll need to get this from eBay Developer account
EBAY_CERT_ID = os.getenv("EBAY_CERT_ID") or os.getenv("EBAY_CLIENT_SECRET")  # eBay calls it "Client Secret" in dev portal

bot = Client(token=TOKEN, intents=Intents.ALL)

# Global task storage and management
active_tasks = {}
task_storage = []

# Database setup for persistent task storage
def init_db():
    conn = sqlite3.connect('ebay_tasks.db')
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS tasks
                 (id TEXT PRIMARY KEY,
                  name TEXT NOT NULL,
                  channel_id INTEGER NOT NULL,
                  search_query TEXT,
                  category_id TEXT,
                  aspect_filters TEXT,
                  field_filters TEXT,
                  seller_username TEXT,
                  interval_minutes INTEGER DEFAULT 5,
                  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                  active INTEGER DEFAULT 1)''')
    conn.commit()
    conn.close()

# eBay API wrapper class
class EbayAPI:
    def __init__(self, app_id: str, cert_id: str = None):
        self.app_id = app_id
        self.cert_id = cert_id
        self.base_url = "https://api.ebay.com/buy/browse/v1"
        self.auth_url = "https://api.ebay.com/identity/v1/oauth2/token"
        self.access_token = None
        
    async def get_access_token(self):
        """Get OAuth 2.0 access token for eBay API"""
        if not self.cert_id:
            logging.error("EBAY_CERT_ID/EBAY_CLIENT_SECRET is required for OAuth")
            return None
            
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Authorization": f"Basic {base64.b64encode(f'{self.app_id}:{self.cert_id}'.encode()).decode()}"
        }
        
        data = {
            "grant_type": "client_credentials",
            "scope": "https://api.ebay.com/oauth/api_scope"
        }
        
        async with aiohttp.ClientSession() as session:
            try:
                async with session.post(self.auth_url, headers=headers, data=data) as response:
                    if response.status == 200:
                        token_data = await response.json()
                        return token_data.get("access_token")
                    else:
                        error = await response.text()
                        logging.error(f"OAuth error: {error}")
                        return None
            except Exception as e:
                logging.error(f"OAuth request error: {e}")
                return None
        
    async def search_items(self, query: str = None, category_id: str = None, 
                          aspect_filters: Dict = None, field_filters: Dict = None,
                          seller_username: str = None, limit: int = 10) -> Dict:
        """
        Search eBay items with various filters
        
        Args:
            query: Search query string
            category_id: eBay category ID (e.g., "183454" for Trading Card Games)
            aspect_filters: Dict of aspect filters like {"Grade": "10", "Year Manufactured": "1998"}
            field_filters: Dict of field filters like {"price": "[..100]", "conditionIds": "3000"}
            seller_username: Filter by specific seller username
            limit: Number of results to return
        """
        # Get access token
        if not self.access_token:
            self.access_token = await self.get_access_token()
            if not self.access_token:
                return {"error": "Failed to get access token"}
        
        url = f"{self.base_url}/item_summary/search"
        
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "X-EBAY-C-MARKETPLACE-ID": "EBAY_US",
            "X-EBAY-C-ENDUSERCTX": "contextualLocation=country%3DUS%2Czip%3D19406",
        }
        
        params = {
            "limit": str(limit)
        }
        
        # Add search query
        if query:
            params["q"] = query
            
        # Add category
        if category_id:
            params["category_ids"] = category_id
            
        # Build aspect filter string
        if aspect_filters:
            aspect_filter_parts = []
            for key, value in aspect_filters.items():
                aspect_filter_parts.append(f"{key}:{value}")
            if aspect_filter_parts:
                params["aspect_filter"] = "categoryId:" + (category_id or "183454") + "," + ",".join(aspect_filter_parts)
        
        # Build field filter string
        filter_parts = []
        
        # Add seller filter if specified
        if seller_username:
            filter_parts.append(f"sellers:{{{seller_username}}}")
        
        # Add custom field filters
        if field_filters:
            for key, value in field_filters.items():
                filter_parts.append(f"{key}:{value}")
        
        # Always include newly listed filter for monitoring
        filter_parts.append("listingTypes:NEW")
        
        if filter_parts:
            params["filter"] = ",".join(filter_parts)
            
        async with aiohttp.ClientSession() as session:
            try:
                async with session.get(url, headers=headers, params=params) as response:
                    if response.status == 200:
                        return await response.json()
                    elif response.status == 401:
                        # Token might be expired, clear it
                        self.access_token = None
                        error_text = await response.text()
                        logging.error(f"eBay API 401 error: {error_text}")
                        return {"error": f"Authentication failed. Please check your eBay credentials."}
                    else:
                        error_text = await response.text()
                        logging.error(f"eBay API error {response.status}: {error_text}")
                        return {"error": f"API Error {response.status}: {error_text}"}
            except Exception as e:
                logging.error(f"Request error: {e}")
                return {"error": f"Request failed: {str(e)}"}

# VERIFIED Pokemon card aspect filters based on research
POKEMON_ASPECTS = {
    # High Priority - Start with these
    "Professional Grader": ["PSA", "BGS", "CGC", "SGC", "GMA", "HGA"],
    "Grade": ["10", "9.5", "9", "8.5", "8", "7.5", "7", "6.5", "6", "5.5", "5"],
    "Set": ["Base Set", "Jungle", "Fossil", "Neo Genesis", "Team Rocket", "Base Set 2"],
    "Character": ["Charizard", "Pikachu", "Blastoise", "Mewtwo", "Mew", "Lugia"],
    "Language": ["English", "Japanese", "Korean", "Chinese"],
    "Condition": ["Near Mint or better", "Lightly Played", "Moderately Played"],
    
    # Medium Priority
    "Rarity": ["Rare Holo", "Ultra Rare", "Secret Rare", "Rainbow Rare", "Full Art"],
    "Features": ["1st Edition", "Shadowless", "Holographic", "Reverse Holo"],
    "Year Manufactured": ["1998", "1999", "2000", "2001", "2023", "2024"]
}

# Common field filters
FIELD_FILTERS = {
    "price": "Price range (e.g., [..100] for under $100, [100..500] for $100-$500)",
    "conditionIds": "Condition ID (e.g., 1000=New, 3000=Used)",
    "itemLocationCountry": "Country (e.g., US, CA)",
    "deliveryCountry": "Delivery country",
    "buyingOptions": "FIXED_PRICE, AUCTION, BEST_OFFER",
    "maxDeliveryCost": "Maximum shipping cost",
    "minPrice": "Minimum price",
    "maxPrice": "Maximum price"
}

ebay_api = EbayAPI(EBAY_APP_ID, EBAY_CERT_ID) if EBAY_APP_ID else None

@listen()
async def on_ready():
    print(f"Logged in as {bot.user}")
    init_db()
    # Load existing tasks from database and restart them
    await load_tasks_from_db()

async def load_tasks_from_db():
    """Load tasks from database and restart active ones"""
    conn = sqlite3.connect('ebay_tasks.db')
    c = conn.cursor()
    c.execute("SELECT * FROM tasks WHERE active = 1")
    tasks = c.fetchall()
    conn.close()
    
    for task in tasks:
        task_id, name, channel_id, search_query, category_id, aspect_filters, field_filters, seller_username, interval_minutes, created_at, active = task
        
        # Parse JSON fields
        aspect_filters = json.loads(aspect_filters) if aspect_filters else {}
        field_filters = json.loads(field_filters) if field_filters else {}
        
        # Start the monitoring task
        asyncio.create_task(monitor_ebay_task(
            task_id, name, channel_id, search_query, category_id,
            aspect_filters, field_filters, seller_username, interval_minutes
        ))

async def monitor_ebay_task(task_id: str, name: str, channel_id: int, 
                           search_query: str, category_id: str,
                           aspect_filters: Dict, field_filters: Dict, 
                           seller_username: str, interval_minutes: int):
    """Background task to monitor eBay for new listings"""
    if not ebay_api:
        return
        
    channel = bot.get_channel(channel_id)
    if not channel:
        logging.error(f"Could not find channel {channel_id} for task {task_id}")
        return
    
    seen_items = set()
    
    while task_id in active_tasks:
        try:
            # Search eBay
            results = await ebay_api.search_items(
                query=search_query,
                category_id=category_id,
                aspect_filters=aspect_filters,
                field_filters=field_filters,
                seller_username=seller_username,
                limit=20
            )
            
            if "error" in results:
                await channel.send(f"❌ **Task {name}** encountered an error: {results['error']}")
                await asyncio.sleep(interval_minutes * 60)
                continue
            
            # Process new items
            if "itemSummaries" in results:
                new_items = []
                for item in results["itemSummaries"]:
                    item_id = item.get("itemId")
                    if item_id and item_id not in seen_items:
                        seen_items.add(item_id)
                        new_items.append(item)
                
                # Send notifications for new items
                for item in new_items[:5]:  # Limit to 5 new items per check
                    embed = create_item_embed(item, name)
                    await channel.send(embed=embed)
            
            # Wait before next check
            await asyncio.sleep(interval_minutes * 60)
            
        except Exception as e:
            logging.error(f"Error in monitoring task {task_id}: {e}")
            await asyncio.sleep(interval_minutes * 60)

def create_item_embed(item: Dict, task_name: str) -> Embed:
    """Create a Discord embed for an eBay item"""
    title = item.get("title", "No title")
    price = item.get("price", {})
    price_text = f"${price.get('value', 'N/A')} {price.get('currency', '')}" if price else "Price not available"
    
    embed = Embed(
        title=f"🆕 New Listing - {task_name}",
        description=title[:100] + "..." if len(title) > 100 else title,
        color=BrandColors.GREEN,
        url=item.get("itemWebUrl", "")
    )
    
    embed.add_field(name="💰 Price", value=price_text, inline=True)
    embed.add_field(name="📍 Condition", value=item.get("condition", "N/A"), inline=True)
    embed.add_field(name="🏪 Seller", value=item.get("seller", {}).get("username", "N/A"), inline=True)
    
    if item.get("image", {}).get("imageUrl"):
        embed.set_thumbnail(url=item["image"]["imageUrl"])
    
    embed.set_footer(text=f"Item ID: {item.get('itemId', 'N/A')}")
    embed.timestamp = datetime.now(timezone.utc)
    
    return embed

@slash_command(
    name="create_task",
    description="Create a new eBay monitoring task for Pokemon cards",
)
@slash_option(
    name="name",
    description="Name for this monitoring task",
    opt_type=OptionType.STRING,
    required=True
)
@slash_option(
    name="search_query",
    description="Search query (e.g., 'pokemon charizard psa 10')",
    opt_type=OptionType.STRING,
    required=True
)
@slash_option(
    name="seller_username",
    description="Filter by specific seller username (optional)",
    opt_type=OptionType.STRING,
    required=False
)
@slash_option(
    name="interval_minutes",
    description="Check interval in minutes (default: 5)",
    opt_type=OptionType.INTEGER,
    required=False
)
async def create_task(ctx: SlashContext, name: str, search_query: str, seller_username: str = None, interval_minutes: int = 5):
    """Create a new eBay monitoring task"""
    
    if not ebay_api:
        await ctx.send("❌ eBay API is not configured. Please set EBAY_APP_ID environment variable.", ephemeral=True)
        return
    
    # Create modal for advanced filters
    modal = Modal(
        ShortText(
            label="Category ID (optional)",
            placeholder="183454 for Trading Card Games",
            custom_id="category_id",
            required=False,
            max_length=20
        ),
        ParagraphText(
            label="Aspect Filters (JSON format, optional)",
            placeholder='{"Grade": "10", "Grading Company": "PSA"}',
            custom_id="aspect_filters",
            required=False,
            max_length=1000
        ),
        ParagraphText(
            label="Field Filters (JSON format, optional)",
            placeholder='{"price": "[..1000]", "conditionIds": "1000"}',
            custom_id="field_filters",
            required=False,
            max_length=1000
        ),
        title="Advanced Filter Setup",
        custom_id=f"task_setup_{name}_{search_query}_{seller_username or 'none'}_{interval_minutes}"
    )
    
    await ctx.send_modal(modal)

@listen()
async def on_modal_response(event):
    ctx = event.ctx
    if not ctx.custom_id.startswith("task_setup_"):
        return
    
    # Parse the custom_id to get task parameters
    parts = ctx.custom_id.split("_", 2)
    if len(parts) < 3:
        return
    
    task_parts = parts[2].split("_")
    name = task_parts[0]
    search_query = "_".join(task_parts[1:-2])
    seller_username = task_parts[-2] if task_parts[-2] != 'none' else None
    interval_minutes = int(task_parts[-1])
    
    # Get values from modal
    category_id = ctx.responses.get("category_id", "").strip() or None
    aspect_filters_str = ctx.responses.get("aspect_filters", "").strip()
    field_filters_str = ctx.responses.get("field_filters", "").strip()
    
    # Parse JSON filters
    aspect_filters = {}
    field_filters = {}
    
    try:
        if aspect_filters_str:
            aspect_filters = json.loads(aspect_filters_str)
    except json.JSONDecodeError:
        await ctx.send("❌ Invalid JSON format for aspect filters", ephemeral=True)
        return
    
    try:
        if field_filters_str:
            field_filters = json.loads(field_filters_str)
    except json.JSONDecodeError:
        await ctx.send("❌ Invalid JSON format for field filters", ephemeral=True)
        return
    
    # Create task
    task_id = str(uuid.uuid4())
    
    # Save to database
    conn = sqlite3.connect('ebay_tasks.db')
    c = conn.cursor()
    c.execute("""INSERT INTO tasks 
                 (id, name, channel_id, search_query, category_id, aspect_filters, field_filters, seller_username, interval_minutes)
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
              (task_id, name, ctx.channel_id, search_query, category_id,
               json.dumps(aspect_filters), json.dumps(field_filters), seller_username, interval_minutes))
    conn.commit()
    conn.close()
    
    # Start monitoring task
    active_tasks[task_id] = {
        "name": name,
        "channel_id": ctx.channel_id,
        "search_query": search_query,
        "category_id": category_id,
        "aspect_filters": aspect_filters,
        "field_filters": field_filters,
        "seller_username": seller_username,
        "interval_minutes": interval_minutes
    }
    
    asyncio.create_task(monitor_ebay_task(
        task_id, name, ctx.channel_id, search_query, category_id,
        aspect_filters, field_filters, seller_username, interval_minutes
    ))
    
    embed = Embed(
        title="✅ Task Created Successfully",
        description=f"**{name}** is now monitoring eBay for new listings",
        color=BrandColors.GREEN
    )
    embed.add_field(name="Search Query", value=search_query, inline=False)
    embed.add_field(name="Check Interval", value=f"{interval_minutes} minutes", inline=True)
    embed.add_field(name="Task ID", value=task_id, inline=True)
    
    if seller_username:
        embed.add_field(name="Seller Filter", value=seller_username, inline=True)
    if category_id:
        embed.add_field(name="Category ID", value=category_id, inline=True)
    if aspect_filters:
        embed.add_field(name="Aspect Filters", value=json.dumps(aspect_filters, indent=2), inline=False)
    if field_filters:
        embed.add_field(name="Field Filters", value=json.dumps(field_filters, indent=2), inline=False)
    
    await ctx.send(embed=embed)

@slash_command(
    name="list_tasks",
    description="List all active monitoring tasks",
)
async def list_tasks(ctx: SlashContext):
    """List all active tasks"""
    if not active_tasks:
        await ctx.send("📭 No active monitoring tasks found.")
        return
    
    embed = Embed(
        title="📋 Active Monitoring Tasks",
        color=BrandColors.BLUE
    )
    
    for task_id, task_info in active_tasks.items():
        embed.add_field(
            name=f"**{task_info['name']}**",
            value=f"Query: {task_info['search_query']}\n"
                  f"Interval: {task_info['interval_minutes']} min\n"
                  f"ID: `{task_id[:8]}...`",
            inline=True
        )
    
    await ctx.send(embed=embed)

@slash_command(
    name="remove_task",
    description="Remove a monitoring task",
)
@slash_option(
    name="task_id",
    description="Task ID to remove (use /list_tasks to see IDs)",
    opt_type=OptionType.STRING,
    required=True,
    autocomplete=True
)
async def remove_task(ctx: SlashContext, task_id: str):
    """Remove a monitoring task"""
    # Find task by partial ID match
    matching_task = None
    for tid in active_tasks:
        if tid.startswith(task_id) or task_id in tid:
            matching_task = tid
            break
    
    if not matching_task:
        await ctx.send("❌ Task not found. Use `/list_tasks` to see active tasks.", ephemeral=True)
        return
    
    # Remove from active tasks
    task_info = active_tasks.pop(matching_task)
    
    # Mark as inactive in database
    conn = sqlite3.connect('ebay_tasks.db')
    c = conn.cursor()
    c.execute("UPDATE tasks SET active = 0 WHERE id = ?", (matching_task,))
    conn.commit()
    conn.close()
    
    embed = Embed(
        title="🗑️ Task Removed",
        description=f"Monitoring task **{task_info['name']}** has been stopped and removed.",
        color=BrandColors.RED
    )
    
    await ctx.send(embed=embed)

@remove_task.autocomplete("task_id")
async def task_autocomplete(ctx: AutocompleteContext):
    """Provide autocomplete for task IDs"""
    choices = []
    for task_id, task_info in active_tasks.items():
        choices.append({
            "name": f"{task_info['name']} ({task_id[:8]}...)",
            "value": task_id
        })
    
    if ctx.input_text:
        # Filter based on input
        filtered = [choice for choice in choices if ctx.input_text.lower() in choice["name"].lower()]
        await ctx.send(filtered[:25])
    else:
        await ctx.send(choices[:25])

@slash_command(
    name="test_search",
    description="Test an eBay search to see results",
)
@slash_option(
    name="query",
    description="Search query to test",
    opt_type=OptionType.STRING,
    required=True
)
async def test_search(ctx: SlashContext, query: str):
    """Test an eBay search"""
    if not ebay_api:
        await ctx.send("❌ eBay API is not configured.", ephemeral=True)
        return
    
    await ctx.defer()
    
    results = await ebay_api.search_items(query=query, limit=5)
    
    if "error" in results:
        await ctx.send(f"❌ Error: {results['error']}")
        return
    
    if "itemSummaries" not in results or not results["itemSummaries"]:
        await ctx.send(f"🔍 No results found for: **{query}**")
        return
    
    embeds = []
    for item in results["itemSummaries"][:3]:  # Show first 3 results
        embed = create_item_embed(item, "Test Search")
        embeds.append(embed)
    
    await ctx.send(f"🔍 **Test Search Results for:** {query}", embeds=embeds)

@slash_command(
    name="pokemon_help",
    description="Get help with Pokemon card aspect filters and field filters",
)
async def pokemon_help(ctx: SlashContext):
    """Provide help with Pokemon card filters"""
    embed = Embed(
        title="🎴 Pokemon Card Filter Guide",
        description="Guide to using aspect filters and field filters for Pokemon cards",
        color=BrandColors.YELLOW
    )
    
    # Aspect Filters section
    aspect_examples = []
    for aspect, values in list(POKEMON_ASPECTS.items())[:3]:
        aspect_examples.append(f"**{aspect}**: {', '.join(values[:3])}...")
    
    embed.add_field(
        name="🎯 Aspect Filters (Item-specific attributes)",
        value="```json\n" + json.dumps({
            "Grade": "10",
            "Grading Company": "PSA",
            "Set": "Base Set"
        }, indent=2) + "```\n" + "\n".join(aspect_examples),
        inline=False
    )
    
    # Field Filters section
    field_examples = [
        "**price**: `[..1000]` (under $1000)",
        "**conditionIds**: `1000` (New items)",
        "**buyingOptions**: `FIXED_PRICE`"
    ]
    
    embed.add_field(
        name="⚙️ Field Filters (General search filters)",
        value="```json\n" + json.dumps({
            "price": "[100..500]",
            "conditionIds": "1000",
            "buyingOptions": "FIXED_PRICE"
        }, indent=2) + "```\n" + "\n".join(field_examples),
        inline=False
    )
    
    embed.add_field(
        name="📋 Common Category IDs",
        value="• **183454**: Trading Card Games\n• **2536**: CCG Individual Cards\n• **19113**: Pokemon",
        inline=False
    )
    
    embed.set_footer(text="Use /create_task to start monitoring with these filters!")
    
    await ctx.send(embed=embed)

@slash_command(
    name="test",
    description="Test command",
)
async def test(ctx: SlashContext):
    await ctx.send("Hello! Bot is working. Use `/pokemon_help` to get started with eBay monitoring!")

if __name__ == "__main__":  
    bot.start()