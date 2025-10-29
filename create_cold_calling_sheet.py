#!/usr/bin/env python3
"""
Create Cold Calling Spreadsheet
Formats business data for outreach campaigns
"""

import pandas as pd
import requests
import time


# ============================================================================
# CONFIGURATION
# ============================================================================

OPENROUTER_API_KEY = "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"
OPENROUTER_MODEL = "openai/gpt-oss-20b:free"
GOOGLE_PLACES = "/home/astex/projects/voice_agency/dataset_crawler-google-places_2025-10-25_09-55-30-577_full.xlsx"
REVIEWS_FILE = "/home/astex/projects/voice_agency/dataset_Google-Maps-Reviews-Scraper_2025-10-25_10-57-09-863_full.xlsx"
OUTPUT_FILE = "cold_calling_list.xlsx"


# ============================================================================
# EXTRACT NAMES FROM REVIEWS
# ============================================================================

def extract_names_from_reviews(reviews_list, business_name):
    """Extract owner/employee names from reviews using LLM"""
    if not reviews_list or len(reviews_list) == 0:
        return ""

    # Combine first 10 reviews
    reviews_text = "\n\n".join([
        f"Review {i+1}: {review[:300]}"
        for i, review in enumerate(reviews_list[:10])
        if review and str(review).strip()
    ])

    if not reviews_text.strip():
        return ""

    prompt = f"""Extract all names or full names of mentioned in these reviews for "{business_name}".

Reviews:
{reviews_text}

Rules:
- Only return actual person names (not company names)
- Format: name1, name2, name3
- If no names found, return: NONE

Your response (names only):"""

    print(prompt)

    response = requests.post(
        url="https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {OPENROUTER_API_KEY}",
            "Content-Type": "application/json"
        },
        json={
            "model": OPENROUTER_MODEL,
            "messages": [{"role": "system", "content": prompt}],
            "max_tokens": 100,
            "temperature": 0.1
        },
        timeout=30
    )
    print(requests)

    if response.status_code == 200:
        result = response.json()
        text = result['choices'][0]['message']['content'].strip()
        print(text)

        # Clean up response
        if "NONE" in text.upper() or "IMPOSSIBLE" in text.upper() or "NO NAMES" in text.upper():
            return ""

        # Remove common prefixes
        text = text.replace("Names found:", "").replace("Names:", "").strip()
        return text if text else ""
    else:
        return ""


def extract_positive_highlights(reviews_list):
    """Extract key positive points from reviews"""
    if not reviews_list or len(reviews_list) == 0:
        return ""

    # Get first few positive reviews (4-5 stars)
    positive_snippets = []
    for review in reviews_list[:5]:
        if review and len(str(review)) > 20:
            # Take first sentence or first 150 chars
            snippet = str(review).split('.')[0][:150]
            if snippet:
                positive_snippets.append(snippet.strip())

    return " | ".join(positive_snippets[:3]) if positive_snippets else ""


# ============================================================================
# MAIN FUNCTION
# ============================================================================

def create_cold_calling_spreadsheet():
    """Create formatted spreadsheet for cold calling"""

    print("=" * 70)
    print("COLD CALLING SPREADSHEET GENERATOR")
    print("=" * 70)

    # Load data
    print("\n[1/4] Loading data...")
    places_df = pd.read_excel(GOOGLE_PLACES)
    reviews_df = pd.read_excel(REVIEWS_FILE)

    print(f"✅ Loaded {len(places_df)} businesses")
    print(f"✅ Loaded {len(reviews_df)} reviews")

    # Group reviews by placeId
    print("\n[2/4] Grouping reviews by business...")
    reviews_by_place = {}
    for _, row in reviews_df.iterrows():
        place_id = row['placeId']
        text = row['text']

        if pd.notna(place_id) and pd.notna(text) and str(text).strip():
            if place_id not in reviews_by_place:
                reviews_by_place[place_id] = []
            reviews_by_place[place_id].append(str(text))

    print(f"✅ Grouped into {len(reviews_by_place)} businesses with reviews")

    # Create cold calling list
    print("\n[3/4] Extracting names and creating outreach data...")

    cold_calling_data = []

    for idx, row in places_df.iterrows():
        print(f"  [{idx+1}/{len(places_df)}] Processing: {row['title']}")

        place_id = row['placeId']
        reviews = reviews_by_place.get(place_id, [])

        # Extract owner name
        owner_name = ""
        if reviews:
            print(f"    Extracting names from {len(reviews)} reviews...")
            owner_name = extract_names_from_reviews(reviews, row['title'])
            print(f"    ✅ Found: {owner_name}")    
            

        # Extract highlights from reviews
        review_highlights = extract_positive_highlights(reviews) if reviews else ""

        # Build the record
        record = {
            'Business Name': row['title'],
            'Owner/Contact Name': owner_name if owner_name else "[TO FIND]",
            'Phone': row.get('phone', ''),
            'WhatsApp': row.get('phone', ''),  # Same as phone, can be marked for WhatsApp
            'City': row.get('city', ''),
            'Address': row.get('address', ''),
            'Website': row.get('website', ''),
            'Google Maps URL': row.get('url', ''),
            'Rating': row.get('totalScore', ''),
            'Review Count': row.get('reviewsCount', 0),
            'Review Highlights': review_highlights[:500] if review_highlights else '',
            'Outreach Status': '',  # Empty for you to fill
            'Call Outcome': '',  # Empty for you to fill
            'Notes': ''  # Empty for you to fill
        }

        cold_calling_data.append(record)

        # Save progress every 10
        temp_df = pd.DataFrame(cold_calling_data)
        temp_df.to_excel(OUTPUT_FILE, index=False)
        print(f"\n💾 Progress saved ({idx+1}/{len(places_df)})\n")
        time.sleep(1)

    # Create final DataFrame
    print("\n[4/4] Creating final spreadsheet...")
    final_df = pd.DataFrame(cold_calling_data)

    # Sort by review count (higher = more established business)
    final_df = final_df.sort_values('Review Count', ascending=False)

    # Save to Excel
    final_df.to_excel(OUTPUT_FILE, index=False)

    print("\n✅ DONE!")
    print(f"\n📊 Summary:")
    print(f"   Total businesses: {len(final_df)}")
    print(f"   Businesses with phone numbers: {final_df['Phone'].notna().sum()}")
    print(f"   Names extracted: {(final_df['Owner/Contact Name'] != '[TO FIND]').sum()}")
    print(f"   Businesses with reviews: {(final_df['Review Count'] > 0).sum()}")
    print(f"\n📁 Output saved to: {OUTPUT_FILE}")
    print(f"\n💡 Tip: Businesses are sorted by review count (most reviewed first)")
    print(f"   Focus on businesses with names extracted for warmer outreach!")


if __name__ == "__main__":
    create_cold_calling_spreadsheet()
