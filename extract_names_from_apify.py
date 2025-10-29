#!/usr/bin/env python3
"""
Extract Owner Names from Apify-Scraped Reviews
Merges results back into original Google Places spreadsheet
"""

import pandas as pd
import requests
import time
from urllib.parse import urlparse, parse_qs
import re


# ============================================================================
# CONFIGURATION
# ============================================================================

OPENROUTER_API_KEY = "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"
OPENROUTER_MODEL = "z-ai/glm-4.5-air:free"
GOOGLE_PLACES = "/home/astex/projects/voice_agency/dataset_crawler-google-places_2025-10-25_09-55-30-577_full.xlsx"
REVIEWS_FILE = "/home/astex/projects/voice_agency/dataset_Google-Maps-Reviews-Scraper_2025-10-25_10-57-09-863_full.xlsx"
OUTPUT_FILE = "final-spreadsheet-2025-10-25_09-55-30-577.xlsx"


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def extract_owner_names_with_llm(reviews_list, business_name):
    """
    Use OpenRouter free model to extract owner/worker names from reviews
    """
    if not reviews_list or len(reviews_list) == 0:
        return "No reviews available", ""

    # Combine reviews (limit to first 15 to avoid token limits)
    reviews_text = "\n\n".join([
        f"Review {i+1}: {review}"
        for i, review in enumerate(reviews_list[:15])
        if review and str(review).strip()
    ])

    if not reviews_text.strip():
        return "No reviews available", ""

    # Create prompt for LLM
    prompt = f"""You are analyzing customer reviews for a business called "{business_name}".

Your task: Extract the names of owners, managers, technicians, or employees mentioned in these reviews.

Rules:
1. Only extract FIRST NAMES or FULL NAMES of actual people (not company names)
2. Look for patterns like "John was great", "Thanks to Mike", "Dave fixed it", "spoke with Sarah", etc.
3. List each unique name only once
4. If NO names are found, respond with: "IMPOSSIBLE"

Reviews:
{reviews_text}

Response format (choose one):
Names found: [list names separated by commas]
OR
IMPOSSIBLE

Your response:"""

    try:
        response = requests.post(
            url="https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json"
            },
            json={
                "model": OPENROUTER_MODEL,
                "messages": [
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                "max_tokens": 200,
                "temperature": 0.3
            },
            timeout=30
        )

        if response.status_code == 200:
            result = response.json()
            extracted_text = result['choices'][0]['message']['content'].strip()

            # Clean up the response
            if "IMPOSSIBLE" in extracted_text.upper():
                return "No names found", ""

            # Extract names from response
            if "Names found:" in extracted_text:
                names = extracted_text.split("Names found:")[1].strip()
                # Get first name as "most probable owner"
                first_name = names.split(',')[0].strip() if names else ""
                return names, first_name

            # Handle case where model just returns names directly
            return extracted_text, extracted_text.split(',')[0].strip()

        else:
            return f"API Error: {response.status_code}", ""

    except Exception as e:
        return f"Error: {str(e)}", ""


# ============================================================================
# MAIN PROCESSING
# ============================================================================

def process_reviews_and_merge():
    """
    Main function to process reviews and create final spreadsheet
    """
    print("=" * 70)
    print("APIFY REVIEWS PROCESSOR + NAME EXTRACTOR")
    print("=" * 70)

    # Read both files
    print("\n[1/5] Reading Google Places file...")
    places_df = pd.read_excel(GOOGLE_PLACES)
    print(f"✅ Loaded {len(places_df)} businesses")
    print(f"   Columns: {list(places_df.columns)}")

    print("\n[2/5] Reading Apify Reviews file...")
    reviews_df = pd.read_excel(REVIEWS_FILE)
    print(f"✅ Loaded {len(reviews_df)} reviews")
    print(f"   Columns: {list(reviews_df.columns)}")

    # Group reviews by placeId
    print("\n[3/5] Grouping reviews by business placeId...")

    # Check for required columns
    if 'placeId' not in reviews_df.columns:
        print("❌ ERROR: 'placeId' column not found in reviews file")
        print(f"   Available columns: {list(reviews_df.columns)}")
        return

    if 'placeId' not in places_df.columns:
        print("❌ ERROR: 'placeId' column not found in places file")
        print(f"   Available columns: {list(places_df.columns)}")
        return

    if 'text' not in reviews_df.columns:
        print("❌ ERROR: 'text' column not found in reviews file")
        print(f"   Available columns: {list(reviews_df.columns)}")
        return

    print(f"   ✅ Found placeId in both files")
    print(f"   ✅ Found text column in reviews file")

    # Group reviews by placeId
    reviews_by_place = {}
    for _, row in reviews_df.iterrows():
        place_id = row['placeId']
        text = row['text']

        if pd.notna(place_id) and pd.notna(text) and str(text).strip():
            if place_id not in reviews_by_place:
                reviews_by_place[place_id] = []
            reviews_by_place[place_id].append(str(text))

    print(f"✅ Grouped reviews into {len(reviews_by_place)} unique businesses")

    # Process each business
    print(f"\n[4/5] Extracting owner names from reviews...")
    print(f"   Processing {len(places_df)} businesses...\n")

    places_df['extracted_names'] = None
    places_df['probable_owner_name'] = None
    places_df['review_sample'] = None
    places_df['review_count'] = 0

    for idx, row in places_df.iterrows():
        business_name = row['title']
        place_id = row['placeId']

        print(f"[{idx+1}/{len(places_df)}] {business_name}")

        # Find matching reviews by placeId
        reviews = reviews_by_place.get(place_id, [])
        places_df.at[idx, 'review_count'] = len(reviews)

        if not reviews:
            print(f"  ⚠️  No reviews found for this business")
            places_df.at[idx, 'extracted_names'] = "No reviews available"
            places_df.at[idx, 'probable_owner_name'] = ""
            places_df.at[idx, 'review_sample'] = ""
            continue

        print(f"  📝 Found {len(reviews)} reviews")

        # Store sample review
        places_df.at[idx, 'review_sample'] = reviews[0][:200] + "..." if len(reviews[0]) > 200 else reviews[0]

        # Extract names using LLM
        print(f"  🤖 Analyzing with AI...")
        all_names, probable_owner = extract_owner_names_with_llm(reviews, business_name)

        places_df.at[idx, 'extracted_names'] = all_names
        places_df.at[idx, 'probable_owner_name'] = probable_owner

        print(f"  ✅ Result: {all_names}")
        if probable_owner:
            print(f"  👤 Most probable owner: {probable_owner}")

        # Rate limiting
        time.sleep(2)

        # Save progress every 10 businesses
        if (idx + 1) % 10 == 0:
            places_df.to_excel(OUTPUT_FILE, index=False)
            print(f"\n💾 Progress saved ({idx+1}/{len(places_df)} completed)\n")

    # Final save
    print(f"\n[5/5] Saving final spreadsheet...")

    # Reorder columns for better readability
    final_columns = [
        'title',
        'probable_owner_name',
        'extracted_names',
        'phone',
        'website',
        'review_count',
        'review_sample'
    ]

    # Add remaining columns
    remaining_cols = [col for col in places_df.columns if col not in final_columns and col != 'normalized_url']
    final_columns.extend(remaining_cols)

    # Only keep columns that exist
    final_columns = [col for col in final_columns if col in places_df.columns]

    output_df = places_df[final_columns]
    output_df.to_excel(OUTPUT_FILE, index=False)

    print("✅ DONE!")
    print(f"\n📊 Summary:")
    print(f"   Total businesses: {len(places_df)}")
    print(f"   Businesses with reviews: {(places_df['review_count'] > 0).sum()}")
    print(f"   Names extracted: {(~places_df['extracted_names'].str.contains('No|Error|API', na=True)).sum()}")
    print(f"   Probable owners identified: {places_df['probable_owner_name'].notna().sum()}")
    print(f"\n📁 Output saved to: {OUTPUT_FILE}")


# ============================================================================
# RUN THE SCRIPT
# ============================================================================

if __name__ == "__main__":
    process_reviews_and_merge()
