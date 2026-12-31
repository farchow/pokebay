#!/usr/bin/env python3
"""
Simple eBay API Connection Test

This script tests your eBay API credentials and does a basic search
to verify everything is working before running the full discovery tool.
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

async def test_ebay_connection():
    """Test basic eBay API connection"""
    
    if not EBAY_APP_ID or not EBAY_CLIENT_SECRET:
        print("❌ Missing eBay credentials!")
        print("Required: EBAY_APP_ID and EBAY_CLIENT_SECRET")
        return
    
    # Auto-detect environment
    use_sandbox = "SBX" in EBAY_APP_ID or "sandbox" in EBAY_APP_ID.lower()
    env_name = "Sandbox" if use_sandbox else "Production"
    
    if use_sandbox:
        auth_url = "https://api.sandbox.ebay.com/identity/v1/oauth2/token"
        search_url = "https://api.sandbox.ebay.com/buy/browse/v1/item_summary/search"
    else:
        auth_url = "https://api.ebay.com/identity/v1/oauth2/token"
        search_url = "https://api.ebay.com/buy/browse/v1/item_summary/search"
    
    print(f"🔍 Testing eBay API Connection ({env_name})")
    print(f"App ID: {EBAY_APP_ID}")
    print(f"Environment: {env_name}")
    print("="*50)
    
    # Step 1: Get OAuth token
    print("\n1️⃣ Getting OAuth token...")
    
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
                    access_token = token_data.get("access_token")
                    print(f"✅ OAuth token obtained successfully")
                    print(f"   Token expires in: {token_data.get('expires_in', 'unknown')} seconds")
                else:
                    error_text = await response.text()
                    print(f"❌ OAuth failed ({response.status}): {error_text}")
                    return
        except Exception as e:
            print(f"❌ OAuth request failed: {e}")
            return
    
    # Step 2: Test basic search
    print("\n2️⃣ Testing basic search...")
    
    search_headers = {
        "Authorization": f"Bearer {access_token}",
        "X-EBAY-C-MARKETPLACE-ID": "EBAY_US",
    }
    
    search_params = {
        "q": "pokemon charizard",
        "category_ids": "183454",  # Trading Card Games
        "limit": "5"
    }
    
    async with aiohttp.ClientSession() as session:
        try:
            async with session.get(search_url, headers=search_headers, params=search_params) as response:
                if response.status == 200:
                    result = await response.json()
                    items = result.get("itemSummaries", [])
                    print(f"✅ Search successful - found {len(items)} items")
                    
                    if items:
                        print("\n📋 Sample results:")
                        for i, item in enumerate(items[:3], 1):
                            title = item.get("title", "No title")[:60]
                            price = item.get("price", {})
                            price_str = f"${price.get('value', 'N/A')}" if price else "No price"
                            print(f"   {i}. {title}... - {price_str}")
                    
                elif response.status == 429:
                    print("⚠️  Rate limited - your credentials work but you're making too many requests")
                else:
                    error_text = await response.text()
                    print(f"❌ Search failed ({response.status}): {error_text}")
                    return
        except Exception as e:
            print(f"❌ Search request failed: {e}")
            return
    
    # Step 3: Test with fieldgroups for aspect discovery
    print("\n3️⃣ Testing aspect refinements...")
    
    refinement_params = {
        "q": "pokemon",
        "category_ids": "183454",
        "fieldgroups": "ASPECT_REFINEMENTS",
        "limit": "5"
    }
    
    async with aiohttp.ClientSession() as session:
        try:
            async with session.get(search_url, headers=search_headers, params=refinement_params) as response:
                if response.status == 200:
                    result = await response.json()
                    
                    if "refinement" in result and "aspectDistributions" in result["refinement"]:
                        aspects = result["refinement"]["aspectDistributions"]
                        print(f"✅ Found {len(aspects)} aspect filters available:")
                        
                        for aspect in aspects[:10]:  # Show first 10
                            name = aspect.get("localizedAspectName", "Unknown")
                            values = aspect.get("aspectValueDistributions", [])
                            value_count = len(values)
                            sample_values = [v.get("localizedAspectValue", "") for v in values[:3]]
                            print(f"   🎯 {name} ({value_count} values): {', '.join(sample_values)}...")
                            
                        # Save discovered aspects to file
                        with open("discovered_aspects.json", "w") as f:
                            json.dump(aspects, f, indent=2)
                        print(f"\n💾 Full aspect data saved to 'discovered_aspects.json'")
                        
                    else:
                        print("⚠️  No aspect refinements found")
                        
                elif response.status == 429:
                    print("⚠️  Rate limited on refinements request")
                else:
                    error_text = await response.text()
                    print(f"❌ Refinements failed ({response.status}): {error_text}")
        except Exception as e:
            print(f"❌ Refinements request failed: {e}")
    
    print("\n🎉 Connection test complete!")
    print("\n💡 Tips:")
    if not use_sandbox:
        print("   • You're using Production API - rate limits are stricter")
        print("   • Consider getting Sandbox credentials for testing")
    print("   • Wait 30+ seconds between discovery runs to avoid rate limiting")
    print("   • Check 'discovered_aspects.json' for available aspect filters")

if __name__ == "__main__":
    asyncio.run(test_ebay_connection()) 