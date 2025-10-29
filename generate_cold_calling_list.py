#!/usr/bin/env python3
"""
Generate Cold Calling List
Matches reviews with business data and extracts owner names and cold calling notes using AI
"""

import pandas as pd
import requests
import json
import time
from tqdm import tqdm

# Configuration
OPENROUTER_API_KEY = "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"
OPENROUTER_MODEL = "google/gemma-3-27b-it:free"
GOOGLE_PLACES = "dataset_crawler-google-places_2025-10-25_09-55-30-577_full.xlsx"
REVIEWS_FILE = "dataset_Google-Maps-Reviews-Scraper_2025-10-25_10-57-09-863_full.xlsx"
OUTPUT_FILE = "cold_calling_list.csv"

def extract_json_from_response(text):
    """Extract JSON from AI response, handling markdown code blocks"""
    text = text.strip()
    
    # Remove markdown code blocks if present
    if text.startswith("```json"):
        text = text[7:]
    elif text.startswith("```"):
        text = text[3:]
    
    if text.endswith("```"):
        text = text[:-3]
    
    text = text.strip()
    
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Try to find JSON object in the text
        start = text.find('{')
        end = text.rfind('}')
        if start != -1 and end != -1:
            return json.loads(text[start:end+1])
        raise

def call_ai_api(prompt, max_retries=3):
    """Call OpenRouter API with retry logic"""
    for attempt in range(max_retries):
        try:
            response = requests.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": OPENROUTER_MODEL,
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": 500,
                    "temperature": 0.2
                },
                timeout=60
            )
            
            if response.status_code == 200:
                return response.json()
            elif response.status_code == 429:  # Rate limit
                wait_time = 2 ** attempt
                print(f"Rate limited. Waiting {wait_time}s...")
                time.sleep(wait_time)
            else:
                print(f"API Error {response.status_code}: {response.text}")
                return None
                
        except requests.exceptions.RequestException as e:
            print(f"Request error (attempt {attempt + 1}): {e}")
            if attempt < max_retries - 1:
                time.sleep(2)
    
    return None

def main():
    print("Loading data files...")
    reviews_data = pd.read_excel(REVIEWS_FILE)
    places_data = pd.read_excel(GOOGLE_PLACES)
    
    print(f"Loaded {len(places_data)} businesses and {len(reviews_data)} reviews")
    
    cold_call_data = []
    
    for idx, place in tqdm(places_data.iterrows(), total=len(places_data), desc="Processing businesses"):
        place_id = place.get('placeId', '')
        
        # Get reviews for this place
        place_reviews = reviews_data[reviews_data['placeId'] == place_id]
        reviews_list = [str(r) for r in place_reviews['text'] if pd.notna(r) and str(r).strip()]
        reviews_concat = "\n---\n".join([f"Review {i+1}: {review}" for i, review in enumerate(reviews_list[:10])])
        
        # Create prompt with strict JSON output instructions
        prompt = f"""Analyze this business and its reviews, then respond with ONLY a valid JSON object (no other text).

Business Information:
- Name: {place.get('title', 'N/A')}
- Address: {place.get('address', 'N/A')}
- City: {place.get('city', 'N/A')}
- Phone: {place.get('phone', 'N/A')}
- Website: {place.get('website', 'N/A')}
- Rating: {place.get('totalScore', 'N/A')} ({place.get('reviewsCount', 0)} reviews)

Customer Reviews:
{reviews_concat if reviews_concat else 'No reviews available'}

Extract the following and respond with ONLY this JSON structure:
{{
    "owner_name": "Extract owner/manager name from reviews if mentioned, otherwise empty string",
    "phone": "{place.get('phone', '')}",
    "address": "{place.get('address', '')}",
    "city": "{place.get('city', '')}",
    "website": "{place.get('website', '')}",
    "call_notes": "2-3 bullet points about positive aspects or customer sentiment for cold calling (e.g., • Customers praise fast service • Known for reliability)",
    "review_highlight": "Single most persuasive positive review quote (1-2 sentences max)"
}}

Respond with ONLY the JSON object, no other text."""

        # Call AI API
        response_json = call_ai_api(prompt)
        
        if response_json:
            try:
                ai_content = response_json['choices'][0]['message']['content']
                
                # Parse the JSON response
                parsed_data = extract_json_from_response(ai_content)
                
                # Create structured record
                record = {
                    "Business Name": place.get('title', ''),
                    "Owner/Contact Name": parsed_data.get('owner_name', ''),
                    "Phone": parsed_data.get('phone', ''),
                    "Address": parsed_data.get('address', ''),
                    "City": parsed_data.get('city', ''),
                    "Website": parsed_data.get('website', ''),
                    "Google Maps URL": place.get('url', ''),
                    "Rating": place.get('totalScore', ''),
                    "Review Count": place.get('reviewsCount', ''),
                    "Cold Calling Notes": parsed_data.get('call_notes', ''),
                    "Review Highlight": parsed_data.get('review_highlight', '')
                }
                
                cold_call_data.append(record)
                
                # Save progress every 10 records
                if len(cold_call_data) % 10 == 0:
                    df_temp = pd.DataFrame(cold_call_data)
                    df_temp.to_csv(OUTPUT_FILE, index=False)
                    print(f"\nProgress saved: {len(cold_call_data)} records")
                
            except (json.JSONDecodeError, KeyError, IndexError) as e:
                print(f"\nError parsing AI response for {place.get('title', 'unknown')}: {e}")
                print(f"Raw response: {ai_content[:200]}...")
                
                # Add record with basic info only
                record = {
                    "Business Name": place.get('title', ''),
                    "Owner/Contact Name": '',
                    "Phone": place.get('phone', ''),
                    "Address": place.get('address', ''),
                    "City": place.get('city', ''),
                    "Website": place.get('website', ''),
                    "Google Maps URL": place.get('url', ''),
                    "Rating": place.get('totalScore', ''),
                    "Review Count": place.get('reviewsCount', ''),
                    "Cold Calling Notes": 'AI parsing failed',
                    "Review Highlight": ''
                }
                cold_call_data.append(record)
        else:
            print(f"\nAPI call failed for {place.get('title', 'unknown')}")
        
        # Small delay to avoid rate limits
        time.sleep(0.5)
    
    # Final save
    print("\n\nSaving final results...")
    df_final = pd.DataFrame(cold_call_data)
    df_final.to_csv(OUTPUT_FILE, index=False)
    
    print(f"\n✓ Complete! Generated cold calling list with {len(cold_call_data)} businesses")
    print(f"✓ Output saved to: {OUTPUT_FILE}")
    
    # Print summary statistics
    print("\n=== Summary ===")
    print(f"Total businesses: {len(cold_call_data)}")
    print(f"With owner names: {df_final['Owner/Contact Name'].notna().sum()}")
    print(f"With phone numbers: {df_final['Phone'].notna().sum()}")
    print(f"Average rating: {df_final['Rating'].mean():.2f}")

if __name__ == "__main__":
    main()