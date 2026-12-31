#!/usr/bin/env python3
"""
Smart Pokemon Card Aspect Discovery

Uses a SINGLE API call with fieldgroups=ASPECT_REFINEMENTS 
to discover all available aspect filters for Pokemon cards.
"""

import asyncio
import json
import os
import aiohttp
import base64
from dotenv import load_dotenv

load_dotenv()

EBAY_APP_ID = os.getenv("EBAY_APP_ID")
EBAY_CLIENT_SECRET = os.getenv("EBAY_CERT_ID") or os.getenv("EBAY_CLIENT_SECRET")

async def get_access_token():
    """Get OAuth token"""
    use_sandbox = "SBX" in EBAY_APP_ID
    auth_url = "https://api.sandbox.ebay.com/identity/v1/oauth2/token" if use_sandbox else "https://api.ebay.com/identity/v1/oauth2/token"
    
    credentials = f"{EBAY_APP_ID}:{EBAY_CLIENT_SECRET}"
    encoded_credentials = base64.b64encode(credentials.encode()).decode()
    
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Authorization": f"Basic {encoded_credentials}"
    }
    
    data = {
        "grant_type": "client_credentials",
        "scope": "https://api.ebay.com/oauth/api_scope"
    }
    
    async with aiohttp.ClientSession() as session:
        try:
            async with session.post(auth_url, headers=headers, data=data) as response:
                if response.status == 200:
                    token_data = await response.json()
                    return token_data.get("access_token")
                else:
                    error_text = await response.text()
                    print(f"❌ OAuth Error: {error_text}")
                    return None
        except Exception as e:
            print(f"❌ OAuth Exception: {e}")
            return None

async def discover_pokemon_aspects():
    """Discover Pokemon card aspects with a single API call"""
    if not EBAY_APP_ID or not EBAY_CLIENT_SECRET:
        print("❌ Missing eBay credentials!")
        return
    
    # Get access token
    print("🔑 Getting access token...")
    access_token = await get_access_token()
    if not access_token:
        print("❌ Failed to get access token")
        return
    
    env_type = "Sandbox" if "SBX" in EBAY_APP_ID else "Production"
    print(f"✅ Token obtained for {env_type} environment")
    
    # Single API call to discover aspects
    use_sandbox = "SBX" in EBAY_APP_ID
    search_url = "https://api.sandbox.ebay.com/buy/browse/v1/item_summary/search" if use_sandbox else "https://api.ebay.com/buy/browse/v1/item_summary/search"
    
    headers = {
        "Authorization": f"Bearer {access_token}",
        "X-EBAY-C-MARKETPLACE-ID": "EBAY_US",
    }
    
    params = {
        "q": "pokemon cards",
        "category_ids": "183454",  # Trading Card Games
        "fieldgroups": "ASPECT_REFINEMENTS",  # This gives us the aspect data!
        "limit": "1"  # We only need 1 item, we want the refinement data
    }
    
    print(f"🔍 Discovering Pokemon card aspects...")
    
    async with aiohttp.ClientSession() as session:
        try:
            async with session.get(search_url, headers=headers, params=params) as response:
                if response.status == 200:
                    result = await response.json()
                    
                    # Extract aspect refinements
                    refinement = result.get("refinement", {})
                    aspect_distributions = refinement.get("aspectDistributions", [])
                    
                    if not aspect_distributions:
                        print("❌ No aspect distributions found")
                        return
                    
                    print(f"✅ Found {len(aspect_distributions)} aspect categories!")
                    print("\n" + "="*60)
                    print("🎴 DISCOVERED POKEMON CARD ASPECT FILTERS")
                    print("="*60)
                    
                    working_aspects = {}
                    
                    for aspect in aspect_distributions:
                        aspect_name = aspect.get("localizedAspectName")
                        aspect_values = []
                        
                        # Get the top values for each aspect
                        for value_dist in aspect.get("aspectValueDistributions", [])[:10]:  # Top 10 values
                            value_name = value_dist.get("localizedAspectValue")
                            count = value_dist.get("matchCount", 0)
                            if value_name and count > 0:
                                aspect_values.append(value_name)
                        
                        if aspect_values:
                            working_aspects[aspect_name] = aspect_values
                            print(f"\n🎯 {aspect_name}:")
                            for i, value in enumerate(aspect_values[:5], 1):  # Show top 5
                                print(f"   {i}. {value}")
                            if len(aspect_values) > 5:
                                print(f"   ... and {len(aspect_values) - 5} more")
                    
                    # Save to JSON file
                    with open("discovered_pokemon_aspects.json", "w") as f:
                        json.dump(working_aspects, f, indent=2)
                    
                    print(f"\n💾 Saved all {len(working_aspects)} aspects to 'discovered_pokemon_aspects.json'")
                    
                    # Generate code for Discord bot
                    print("\n📋 COPY THIS INTO YOUR DISCORD BOT:")
                    print("```python")
                    print("POKEMON_ASPECTS = {")
                    for aspect_name, values in working_aspects.items():
                        # Only include aspects with reasonable number of values
                        if len(values) <= 50:  # Avoid massive lists
                            values_str = ", ".join([f'"{v}"' for v in values[:20]])  # Max 20 values
                            print(f'    "{aspect_name}": [{values_str}],')
                    print("}")
                    print("```")
                    
                    # Test one aspect filter to verify it works
                    if working_aspects:
                        test_aspect = list(working_aspects.keys())[0]
                        test_value = working_aspects[test_aspect][0]
                        
                        print(f"\n🧪 Testing aspect filter: {test_aspect}:{test_value}")
                        
                        test_params = {
                            "q": "pokemon",
                            "category_ids": "183454",
                            "aspect_filter": f"categoryId:183454,{test_aspect}:{test_value}",
                            "limit": "3"
                        }
                        
                        await asyncio.sleep(2)  # Brief delay
                        
                        async with session.get(search_url, headers=headers, params=test_params) as test_response:
                            if test_response.status == 200:
                                test_result = await test_response.json()
                                items = test_result.get("itemSummaries", [])
                                print(f"✅ Aspect filter works! Found {len(items)} items")
                                
                                if items:
                                    sample_item = items[0]
                                    title = sample_item.get("title", "No title")[:50]
                                    price = sample_item.get("price", {})
                                    price_str = f"${price.get('value', 'N/A')}" if price else "No price"
                                    print(f"   Sample: {title}... - {price_str}")
                            else:
                                print(f"❌ Aspect filter test failed: {test_response.status}")
                    
                elif response.status == 429:
                    print("⚠️  Rate limited - try again in a few minutes")
                else:
                    error_text = await response.text()
                    print(f"❌ API Error {response.status}: {error_text}")
                    
        except Exception as e:
            print(f"❌ Request error: {e}")

if __name__ == "__main__":
    print("🎴 Smart Pokemon Card Aspect Discovery")
    print("This will use ONE API call to discover all available aspects.\n")
    
    asyncio.run(discover_pokemon_aspects()) 